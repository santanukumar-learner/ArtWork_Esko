from pathlib import Path
import csv
import io

from fastapi.testclient import TestClient
import pymupdf
import pytest

from artworkiq.api import create_app


DEMO = Path(__file__).resolve().parents[1] / "demo"
DESIGN_PASSWORD = "design-account-for-api-tests"


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path, team_passwords={"design": DESIGN_PASSWORD})) as session:
        response = session.post("/api/auth/design/login", json={"username": "design", "password": DESIGN_PASSWORD})
        assert response.status_code == 200
        yield session


def test_upload_and_freeze(client):
    response = client.post(
        "/api/projects",
        data={"email": (DEMO / "email.txt").read_text(encoding="utf-8-sig"), "country": "us", "name": "Independent upload"},
        files={
            "artwork": ("uploaded.pdf", (DEMO / "berry-crunch.original.pdf").read_bytes(), "application/pdf"),
            "workbook": ("draft.xlsx", (DEMO / "berry-crunch.draft.xlsx").read_bytes()),
        },
    )
    assert response.status_code == 201, response.text
    project = response.json()
    assert not project["demo"]
    assert project["country"] == "US"
    assert len(project["revision"]["instructions"]) == 5
    assert project["workbook"]["status"] == "Draft / In Review"
    path = "/api/projects/" + project["id"]
    assert client.get(path + "/original.pdf").content.startswith(b"%PDF")
    assert client.post(path + "/demo-proof/a").status_code == 409
    assert client.post(path + "/approve").status_code == 409
    assert client.post(path + "/rows/accept-ready").status_code == 200
    version = client.post(path + "/approve").json()["contracts"][0]
    assert version["status"] == "interim"
    assert version["rows"][0]["decision"] == "accept"


def test_reviewer_changes_and_frozen_versions(client):
    project = client.post("/api/demo").json()
    path = "/api/projects/" + project["id"]
    sweetener = next(row for row in project["revision"]["rows"] if row["field"] == "sweetener")
    assert client.patch(path + "/rows/" + sweetener["id"], json={"decision": "accept"}).status_code == 409
    assert client.post(path + "/rows/accept-ready").status_code == 200
    initial = client.post(path + "/approve").json()["contracts"][0]
    question = next(item for item in project["revision"]["questions"] if sweetener["id"] in item["row_ids"])
    answer = client.patch(path + "/questions/" + question["id"], json={"answer": "Date Syrup (2%)"})
    assert answer.status_code == 200, answer.text
    changed = next(row for row in answer.json()["revision"]["rows"] if row["id"] == sweetener["id"])
    assert changed["target"] == "Date Syrup (2%)"
    assert changed["status"] == "ready"
    assert question["id"] in changed["source"]
    slogan = next(row for row in project["revision"]["rows"] if row["field"] == "slogan")
    assert client.patch(path + "/rows/" + slogan["id"], json={"decision": "reject", "note": "Separate marketing sign-off"}).status_code == 200
    snapshots = client.post(path + "/approve").json()["contracts"]
    assert snapshots[0] == initial
    assert snapshots[1]["version"] == 2
    assert snapshots[0]["sha256"] != snapshots[1]["sha256"]
    assert next(row for row in snapshots[1]["rows"] if row["id"] == slogan["id"])["decision"] == "reject"


def test_end_to_end_exports_and_review_record(client):
    project = client.post("/api/demo").json()
    path = "/api/projects/" + project["id"]
    assert client.post(path + "/demo-proof/a").status_code == 409
    assert client.post(path + "/rows/accept-ready").status_code == 200
    assert client.post(path + "/approve").status_code == 200
    response = client.post(
        path + "/verify",
        data={"contract_version": "1", "release": "interim"},
        files={"proof": ("different-name.pdf", (DEMO / "proof-b.synthetic.pdf").read_bytes(), "application/pdf")},
    )
    assert response.status_code == 200, response.text
    proof = response.json()["proofs"][-1]
    assert proof["readiness"] == "BLOCKED"
    assert proof["final_print_hold"]
    assert proof["synthetic"]  # The PDF subject retains fixture provenance after a rename.
    mismatch = next(item for item in proof["findings"] if item["state"] == "FAIL" and item["field"] == "slogan")
    assert mismatch["evidence"] and mismatch["original_evidence"]
    updated = client.patch(path + f"/proofs/{proof['id']}/findings/{mismatch['id']}",
                           json={"decision": "accept", "note": "Confirmed visible copy error"})
    assert updated.status_code == 200
    audit = client.get(path + "/exports/audit.json").json()
    assert audit["history"][-1]["case"]["detail"] == "Confirmed visible copy error"
    assert client.get("/api/cases", params={"q": "marketing slogan"}).json()["cases"]
    for filename, title in (("brief.pdf", "Revision brief"), ("compliance.pdf", "Proof verification report"), ("casebook.pdf", "Review casebook")):
        report = client.get(path + "/exports/" + filename)
        assert report.status_code == 200, report.text
        assert "attachment" in report.headers["content-disposition"]
        with pymupdf.open(stream=report.content, filetype="pdf") as doc:
            assert title in doc[0].get_text()
    csv_bytes = client.get(path + "/exports/brief.csv").content
    rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8-sig"))))
    assert len(rows) > 5 and all(len(row) == 6 for row in rows)


def test_invalid_upload_and_absent_project(client):
    output = client.post("/api/projects", data={"email": "Changes"}, files={"artwork": ("bad.pdf", b"garbage")})
    assert output.status_code == 422
    assert client.get("/api/projects/missing").status_code == 404


def test_untouched_ready_rows_remain_open_in_the_frozen_contract(client):
    project = client.post("/api/demo").json()
    path = "/api/projects/" + project["id"]
    ready = [row for row in project["revision"]["rows"] if row["status"] == "ready"]
    assert len(ready) == 4
    assert client.patch(path + "/rows/" + ready[0]["id"], json={"decision": "accept"}).status_code == 200
    frozen_project = client.post(path + "/approve").json()
    frozen = {row["id"]: row for row in frozen_project["contracts"][0]["rows"]}
    assert frozen[ready[0]["id"]]["decision"] == "accept"
    for row in ready[1:]:
        assert not frozen[row["id"]].get("decision")
        assert frozen[row["id"]]["status"] == "needs_review"
        assert "No reviewer decision" in frozen[row["id"]]["freeze_reason"]
    assert client.get(path + "/exports/contract.json").json()["sha256"] == frozen_project["contracts"][0]["sha256"]
    assert next(row for row in frozen_project["revision"]["rows"] if row["id"] == ready[-1]["id"])["status"] == "ready"


def test_invalid_reviewer_values_and_answers_leave_draft_state_intact(client):
    project = client.post("/api/demo").json()
    path = "/api/projects/" + project["id"]
    rows = {row["field"]: row for row in project["revision"]["rows"]}
    for field, invalid in (("net_weight", "600"), ("sweetener", "TBD."), ("barcode", "120000000035"), ("serving_size", "85")):
        response = client.patch(path + "/rows/" + rows[field]["id"], json={"decision": "edit", "target": invalid})
        assert response.status_code == 422, response.text
    question = next(item for item in project["revision"]["questions"] if rows["sweetener"]["id"] in item["row_ids"])
    response = client.patch(path + "/questions/" + question["id"], json={"answer": "Unknown"})
    assert response.status_code == 422, response.text
    after = client.get(path).json()["revision"]
    assert after["rows"] == project["revision"]["rows"]
    assert after["questions"] == project["revision"]["questions"]


def test_answer_does_not_reactivate_a_rejected_row(client):
    project = client.post("/api/demo").json()
    path = "/api/projects/" + project["id"]
    row = next(row for row in project["revision"]["rows"] if row["field"] == "sweetener")
    question = next(item for item in project["revision"]["questions"] if row["id"] in item["row_ids"])
    assert client.patch(path + "/rows/" + row["id"], json={"decision": "reject", "note": "Awaiting formula approval"}).status_code == 200
    answered = client.patch(path + "/questions/" + question["id"], json={"answer": "Date Syrup (2%)"}).json()
    assert next(item for item in answered["revision"]["rows"] if item["id"] == row["id"])["decision"] == "reject"
    assert next(item for item in answered["revision"]["questions"] if item["id"] == question["id"])["answer"] == "Date Syrup (2%)"


def test_partial_proof_cannot_pass_on_correct_text_without_location(client):
    project = client.post("/api/demo").json()
    path = "/api/projects/" + project["id"]
    assert client.post(path + "/rows/accept-ready").status_code == 200
    assert client.post(path + "/approve").status_code == 200
    with pymupdf.open(DEMO / "proof-a.synthetic.pdf") as carton, pymupdf.open() as partial:
        page = partial.new_page(width=300, height=300)
        page.show_pdf_page(pymupdf.Rect(0, 0, 300, 255), carton, 0, clip=pymupdf.Rect(735, 392, 1055, 650))
        page.insert_text((16, 283), "NET WEIGHT 600 g", fontsize=13)
        proof_bytes = partial.tobytes()
    response = client.post(path + "/verify", files={"proof": ("partial-carton.pdf", proof_bytes, "application/pdf")})
    assert response.status_code == 200, response.text
    proof = response.json()["proofs"][-1]
    weight = next(finding for finding in proof["findings"] if finding["category"] == "contract" and finding["field"] == "net_weight")
    assert weight["observed"] == "NET WEIGHT 600 g"
    assert all(0 <= region["bbox"][0] < region["bbox"][2] <= 300
               and 0 <= region["bbox"][1] < region["bbox"][3] <= 300 for region in weight["evidence"])
    assert weight["state"] != "PASS"
    assert any(finding["id"].startswith("ALIGN-") for finding in proof["findings"])
    assert proof["readiness"] != "READY_FOR_SIGN_OFF"


def test_final_stage_flags_superseded_contract_and_renamed_fixture(client):
    project = client.post("/api/demo").json()
    path = "/api/projects/" + project["id"]
    assert client.post(path + "/rows/accept-ready").status_code == 200
    assert client.post(path + "/approve").status_code == 200
    row = next(row for row in project["revision"]["rows"] if row["field"] == "net_weight")
    assert client.patch(path + "/rows/" + row["id"], json={"decision": "edit", "target": "610 g"}).status_code == 200
    assert client.post(path + "/approve").status_code == 200
    response = client.post(path + "/verify", data={"release": "final", "contract_version": "1"},
                           files={"proof": ("production-proof.pdf", (DEMO / "proof-a.synthetic.pdf").read_bytes(), "application/pdf")})
    assert response.status_code == 200, response.text
    proof = response.json()["proofs"][-1]
    assert proof["contract_version"] == 1
    assert proof["synthetic"]
    assert proof["readiness"] == "BLOCKED"
    by_id = {item["id"]: item for item in proof["findings"]}
    assert by_id["RELEASE-CHECKLIST"]["state"] == by_id["RELEASE-FIXTURE"]["state"] == "FAIL"
    assert "PDF subject" in by_id["RELEASE-FIXTURE"]["source"]
