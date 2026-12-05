"""Exercise category-neutral requests through the same API used by the app."""

import json

from fastapi.testclient import TestClient
import pymupdf
import pytest

from artworkiq.api import create_app


DESIGN_PASSWORD = "design-account-for-api-tests"
DETERGENT_REQUEST = "Change the net contents from 500 mL to 750 mL."
DEVICE_CHANGE = (
    'Replace the warning "Disconnect power before opening" with "Switch off power before opening".\n'
    'Replace the line "For indoor use only" with "For indoor installation".'
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("ARTWORKIQ_LLM_BASE_URL", "")
    monkeypatch.setenv("ARTWORKIQ_VISION_BASE_URL", "")
    app = create_app(tmp_path, team_passwords={"design": DESIGN_PASSWORD})
    with TestClient(app) as session:
        response = session.post("/api/auth/design/login", json={"username": "design", "password": DESIGN_PASSWORD})
        assert response.status_code == 200
        yield session


def _label(*lines, line_gap=48):
    with pymupdf.open() as document:
        page = document.new_page(width=620, height=380)
        for index, line in enumerate(lines):
            if line:
                page.insert_text((48, 48 + line_gap * index), line, fontsize=16)
        return document.tobytes()


def _detergent(amount, warning="Keep out of reach of children. Avoid contact with eyes."):
    return _label("Harbor laundry detergent", f"NET CONTENTS {amount}", warning, "Batch LD-2749")


def _device(warning, location, extra=""):
    return _label("Reflector power controller", "Model RP-100", warning, location, "Batch RP-7391", extra)


def _create(client, name, request, original):
    response = client.post(
        "/api/projects",
        data={"name": name, "country": "US", "email": request},
        files={"artwork": ("original-label.pdf", original, "application/pdf")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _freeze(client, project):
    path = f"/api/projects/{project['id']}"
    accepted = client.post(path + "/rows/accept-ready")
    assert accepted.status_code == 200, accepted.text
    response = client.post(path + "/approve")
    assert response.status_code == 200, response.text
    return path, response.json()["contracts"][-1]


def _verify(client, path, proof, rulebook=None):
    files = {"proof": ("revised-label.pdf", proof, "application/pdf")}
    if rulebook is not None:
        files["rulebook"] = ("company-rules.json", json.dumps(rulebook).encode(), "application/json")
    response = client.post(path + "/verify", data={"release": "final"}, files=files)
    assert response.status_code == 200, response.text
    return response.json()["proofs"][-1]


def _requested_findings(proof):
    return {item["expected"]: item for item in proof["findings"] if item["category"] == "contract"}


def test_detergent_volume_uses_only_the_requested_check(client):
    project = _create(client, "Laundry detergent label", DETERGENT_REQUEST, _detergent("500 mL"))
    row, = project["revision"]["rows"]
    assert row["field"] == "net_weight"
    assert row["target"] == "750 mL"
    assert row["status"] == "ready"
    assert row["evidence"] and "500" in row["current"]
    assert project["revision"]["questions"] == []
    path, contract = _freeze(client, project)
    assert contract["status"] == "approved"

    for printed, status in (("750 mL", "PASS"), ("500 mL", "FAIL"), ("750 g", "FAIL")):
        proof = _verify(client, path, _detergent(printed))
        assert proof["review_scope"] == "requested"
        assert {item["category"] for item in proof["findings"]} == {"contract"}
        finding, = _requested_findings(proof).values()
        assert finding["state"] == status, finding
        assert finding["evidence"] and finding["original_evidence"]
        assert proof["readiness"] == ("READY_FOR_SIGN_OFF" if status == "PASS" else "BLOCKED")
        if status == "PASS":
            assert proof["final_print_hold"] is False

    warning_proof = _verify(
        client, path, _detergent("750 mL", "Do not mix with other products. Read the full usage directions.")
    )
    assert _requested_findings(warning_proof)["750 mL"]["state"] == "PASS"
    assert any(
        item["category"] == "visual" and item["state"] == "NEEDS_REVIEW"
        for item in warning_proof["findings"]
    )
    assert warning_proof["readiness"] == "REVIEW_REQUIRED"


def test_independent_electronics_copy_edits_check_their_own_regions(client):
    previous_warning = "Disconnect power before opening"
    previous_location = "For indoor use only"
    target_warning = "Switch off power before opening"
    target_location = "For indoor installation"
    project = _create(client, "Power controller label", DEVICE_CHANGE, _device(previous_warning, previous_location))
    rows = project["revision"]["rows"]
    assert len(rows) == 2
    assert {row["field"] for row in rows} == {"copy"}
    assert {row["target"] for row in rows} == {target_warning, target_location}
    assert project["revision"]["questions"] == []
    path, contract = _freeze(client, project)
    assert contract["status"] == "approved"

    correct = _verify(client, path, _device(target_warning, target_location))
    assert correct["review_scope"] == "requested"
    assert {item["category"] for item in correct["findings"]} == {"contract"}
    assert {key: item["state"] for key, item in _requested_findings(correct).items()} == {
        target_warning: "PASS",
        target_location: "PASS",
    }

    wrong_region = _verify(client, path, _device(previous_warning, target_location, target_warning))
    findings = _requested_findings(wrong_region)
    assert findings[target_warning]["state"] == "FAIL"
    assert findings[target_location]["state"] == "PASS"
    assert wrong_region["readiness"] == "BLOCKED"


def test_copy_addition_checks_the_literal_anchor_and_placement(client):
    anchor = "Model RP-100"
    added = "Installation instructions enclosed"
    title = "Reflector power controller"
    batch = "Batch RP-7391"
    request = f'Add "{added}" below "{anchor}".'
    original = _label(title, anchor, "", batch, line_gap=40)
    project = _create(client, "Power controller label", request, original)
    row, = project["revision"]["rows"]
    assert row["field"] == "copy"
    assert row["action"] == "add"
    assert row["status"] == "ready"
    assert row["anchor"] == anchor and row["placement"] == "below"
    assert row["target"] == added
    path, contract = _freeze(client, project)
    assert contract["status"] == "approved"

    proof = _verify(client, path, _label(title, anchor, added, batch, line_gap=40))
    assert {item["category"] for item in proof["findings"]} == {"contract"}
    assert _requested_findings(proof)[added]["state"] == "PASS"
    assert proof["readiness"] == "READY_FOR_SIGN_OFF"

    moved = _verify(client, path, _label(title, anchor, "", batch, added, line_gap=40))
    assert _requested_findings(moved)[added]["state"] == "NEEDS_REVIEW"
    assert moved["readiness"] != "READY_FOR_SIGN_OFF"


def test_copy_removal_checks_the_registered_region(client):
    previous = "Pilot sample only"
    original = _device(previous, "For indoor use only")
    project = _create(client, "Power controller label", f'Remove "{previous}".', original)
    row, = project["revision"]["rows"]
    assert row["field"] == "copy"
    assert row["action"] == "remove"
    assert row["status"] == "ready"
    assert row["old_text"] == previous
    assert row["target"] == ""
    path, contract = _freeze(client, project)
    assert contract["status"] == "approved"

    proof = _verify(client, path, _device("", "For indoor use only"))
    finding, = _requested_findings(proof).values()
    assert finding["state"] == "PASS"
    assert finding["evidence"] and finding["original_evidence"]
    assert proof["readiness"] == "READY_FOR_SIGN_OFF"

    retained = _verify(client, path, original)
    finding, = _requested_findings(retained).values()
    assert finding["state"] == "FAIL"
    assert retained["readiness"] == "BLOCKED"


def test_negated_change_cannot_be_approved_as_a_replacement(client):
    previous = "Disconnect power before opening"
    target = "Switch off power before opening"
    request = f'Do not replace the warning "{previous}" with "{target}".'
    project = _create(client, "Power controller label", request, _device(previous, "For indoor use only"))
    assert not any(row["status"] == "ready" for row in project["revision"]["rows"])
    path = f"/api/projects/{project['id']}"
    assert client.post(path + "/rows/accept-ready").status_code == 409
    assert client.post(path + "/approve").status_code == 409


def test_unsupported_explicit_change_keeps_a_mixed_request_open(client):
    unknown = "Move the warning to the right panel and make it more prominent."
    project = _create(client, "Laundry detergent label", f"{DETERGENT_REQUEST}\n{unknown}", _detergent("500 mL"))
    rows = project["revision"]["rows"]
    assert [row["field"] for row in rows if row["status"] == "ready"] == ["net_weight"]
    assert any(question["required"] and question["answer"] is None for question in project["revision"]["questions"])
    path, contract = _freeze(client, project)
    assert contract["status"] == "interim"
    proof = _verify(client, path, _detergent("750 mL"))
    assert _requested_findings(proof)["750 mL"]["state"] == "PASS"
    assert proof["readiness"] == "BLOCKED"


def test_requested_review_honors_only_the_supplied_rulebook(client):
    project = _create(client, "Laundry detergent label", DETERGENT_REQUEST, _detergent("500 mL"))
    path, _ = _freeze(client, project)
    rule = {
        "requirement": "Apply the approved net-contents change",
        "scope": "Label review",
        "validation": "contract",
        "field": "net_weight",
        "severity": "major",
        "product": "*",
        "source": "Test rule supplied by the reviewer",
        "status": "approved",
        "effective_version": 1,
        "human_review": False,
    }
    rulebook = {
        "name": "Label review test rulebook",
        "version": 1,
        "active_version": 1,
        "kind": "company rules",
        "rules": [
            dict(rule, id="CHECK-QTY-US", country="US"),
            dict(rule, id="CHECK-QTY-CA", country="CA"),
        ],
    }
    proof = _verify(client, path, _detergent("750 mL"), rulebook)
    assert proof["review_scope"] == "requested"
    company = {item["id"]: item["state"] for item in proof["findings"] if item["category"] == "company"}
    assert company.pop("CHECK-QTY-US") == "PASS"
    assert company in ({}, {"CHECK-QTY-CA": "NOT_ASSESSED"})
    assert not any(item["category"] == "regulatory" for item in proof["findings"])
