from hashlib import sha256
from uuid import uuid4

from fastapi.testclient import TestClient
import pymupdf

from artworkiq.api import create_app


def test_product_handoff_and_review_permissions(tmp_path, monkeypatch):
    monkeypatch.setenv("ARTWORKIQ_LLM_BASE_URL", "")
    credentials = {"product": "product-account-for-api-tests", "design": "design-account-for-api-tests"}
    app = create_app(tmp_path, team_passwords=credentials)
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((40, 50), "Berry Crunch Granola. NET WEIGHT 480 g")
        original = document.tobytes()
    upload = ("carton.pdf", original, "application/pdf")
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((40, 50), "Berry Crunch Granola. NET WEIGHT 600 g")
        revised = document.tobytes()
    proof_upload = ("revised-carton.pdf", revised, "application/pdf")
    email = "Please change the net weight from 480 g to 600 g."

    with TestClient(app) as product, TestClient(app) as design:
        assert product.get("/api/product/requests").status_code == 401
        assert design.get("/api/projects").status_code == 401
        assert product.post("/api/auth/product/login", json={"username": "product", "password": credentials["design"]}).status_code == 401
        signed_in = product.post("/api/auth/product/login", json={"username": "product", "password": credentials["product"]})
        assert "httponly" in signed_in.headers["set-cookie"].lower()
        assert "samesite=lax" in signed_in.headers["set-cookie"].lower()

        response = product.post("/api/product/requests", data={"email": email, "name": "Berry carton request"},
                                files={"artwork": upload})
        assert response.status_code == 201, response.text
        submitted = response.json()
        identifier = submitted["id"]
        path = f"/api/projects/{identifier}"
        assert submitted["submitted_by"] == "product" and submitted["status"] == "submitted"
        assert "revision" not in submitted and "email" not in submitted
        assert submitted["latest_proof"] is None
        assert product.get(path).status_code == 401
        assert product.get(path + "/original.pdf").status_code == 401
        assert product.get(path + "/exports/audit.json").status_code == 401
        assert product.post(path + "/approve").status_code == 401
        assert product.post(path + "/verify", files={"proof": upload}).status_code == 401

        assert design.post("/api/auth/design/login", json={"username": "design", "password": credentials["design"]}).status_code == 200
        assert design.get("/api/product/requests").status_code == 401
        assert design.get("/api/projects").json()["projects"] == [submitted]
        review = design.get(path).json()
        assert review["email"] == email and review["original"]["sha256"] == sha256(original).hexdigest()
        assert design.get(path + "/original.pdf").content == original
        assert design.post(path + "/approve", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403

        row = next(item for item in review["revision"]["rows"] if item["field"] == "net_weight")
        assert design.patch(path + "/rows/" + row["id"], json={"decision": "edit", "target": "600 g"}).status_code == 200
        assert product.get("/api/product/requests").json()["projects"][0]["status"] == "in_review"
        details = f"/api/product/requests/{identifier}"
        assert product.get(details).json()["review"] is None
        assert product.get(details + "/original.pdf").content == original
        assert design.post(path + "/approve").status_code == 409
        sent = design.post(path + "/product-review")
        assert sent.status_code == 200 and sent.json()["contracts"] == []
        sent_review = product.get(details).json()["review"]
        assert sent_review["state"] == "pending" and sent_review["sent_by"] == "design"
        assert next(item for item in sent_review["rows"] if item["id"] == row["id"])["target"] == "600 g"
        assert design.post(path + "/verify", files={"proof": proof_upload}).status_code == 409
        assert product.post(path + "/messages", json={"text": "Please confirm."}).status_code == 401

        question = design.post(path + "/messages", json={"id": str(uuid4()), "text": "Please review the proposed net weight."})
        assert question.status_code == 201 and question.json()["team"] == "design"
        assert product.get(details + "/messages").json()["messages"] == [question.json()]
        assert product.get("/api/chats").status_code == 401
        message = {"id": str(uuid4()), "text": "Please confirm the amount before starting."}
        reply = product.post(details + "/messages", json=message)
        assert reply.status_code == 201 and reply.json()["username"] == "product"
        assert product.post(details + "/messages", json=message).json() == reply.json()
        assert design.get(path + "/messages", params={"after": question.json()["sequence"]}).json()["messages"] == [reply.json()]

        first_decision = details + f"/reviews/{sent_review['id']}/decision"
        assert product.post(first_decision, json={"decision": "request_changes"}).json()["status"] == "changes_requested"
        assert design.patch(path + "/rows/" + row["id"], json={"decision": "edit", "target": "610 g"}).status_code == 200
        second = design.post(path + "/product-review").json()["product_reviews"][-1]
        assert second["state"] == "pending"
        assert design.patch(path + "/rows/" + row["id"], json={"decision": "edit", "target": "600 g"}).status_code == 200
        assert product.post(details + f"/reviews/{second['id']}/decision", json={"decision": "accept"}).status_code == 409
        assert design.post(path + "/verify", files={"proof": proof_upload}).status_code == 409

        current_review = design.post(path + "/product-review").json()["product_reviews"][-1]
        decision = details + f"/reviews/{current_review['id']}/decision"
        accepted = product.post(decision, json={"decision": "accept"})
        assert accepted.status_code == 200 and accepted.json()["status"] == "ready_for_design"
        assert accepted.json()["review"]["decided_by"] == "product"
        assert product.post(decision, json={"decision": "accept"}).status_code == 200
        frozen = design.get(path).json()["contracts"]
        assert len(frozen) == 1 and frozen[0]["product_review_id"] == current_review["id"]
        assert frozen[0]["design_reviewed_by"] == "design" and frozen[0]["product_approved_by"] == "product"
        manual = design.post("/api/projects", data={"email": email}, files={"artwork": upload})
        assert manual.status_code == 201
        visible = product.get("/api/product/requests")
        assert visible.headers["cache-control"] == "no-store"
        assert [(item["id"], item["status"]) for item in visible.json()["projects"]] == [(identifier, "ready_for_design")]

        failed_upload = design.post(path + "/verify", files={"proof": ("invalid.pdf", b"not a PDF")})
        assert failed_upload.status_code == 422
        assert product.get("/api/product/requests").json()["projects"][0]["latest_proof"] is None

        checked = design.post(path + "/verify", files={"proof": proof_upload})
        assert checked.status_code == 200, checked.text
        proof = checked.json()["proofs"][-1]
        shared = product.get("/api/product/requests").json()["projects"][0]["latest_proof"]
        assert shared["id"] == proof["id"] and shared["filename"] == proof["filename"]
        files = f"/api/product/requests/{identifier}/proofs/{proof['id']}"
        assert design.get(files + "/carton.pdf").status_code == 401
        carton = product.get(files + "/carton.pdf")
        assert carton.content == revised and carton.headers["content-disposition"].startswith("inline")
        report = product.get(files + "/compliance.pdf")
        assert report.status_code == 200 and report.headers["content-disposition"].startswith("attachment")
        with pymupdf.open(stream=report.content, filetype="pdf") as document:
            text = document[0].get_text()
        assert "revised-carton.pdf" in text and sha256(revised).hexdigest() in text
        assert "JSON audit export" not in text

        other = manual.json()
        other_path = f"/api/projects/{other['id']}"
        other_product_chat = f"/api/product/requests/{other['id']}/messages"
        assert product.get(other_product_chat).status_code == 404
        assert product.post(other_product_chat, json={"text": "Other team"}).status_code == 404
        threads = {item["id"]: item for item in design.get("/api/chats").json()["conversations"]}
        assert threads[other["id"]]["audience"] == "design" and threads[other["id"]]["latest_message"] is None
        assert threads[identifier]["audience"] == "product" and threads[identifier]["latest_message"]["text"] == message["text"]
        private = design.post(other_path + "/messages", json={"text": "Internal only"})
        assert private.status_code == 201
        threads = design.get("/api/chats").json()["conversations"]
        assert threads[0]["id"] == other["id"] and threads[0]["latest_message"]["text"] == "Internal only"
        assert design.get(other_path + "/messages").json()["messages"] == [private.json()]
        assert product.get(details + "/messages").json()["messages"] == [question.json(), reply.json()]
        other_row = next(item for item in other["revision"]["rows"] if item["field"] == "net_weight")
        assert design.patch(other_path + "/rows/" + other_row["id"], json={"decision": "edit", "target": "600 g"}).status_code == 200
        assert design.post(other_path + "/approve").status_code == 200
        other_checked = design.post(other_path + "/verify", files={"proof": proof_upload})
        assert other_checked.status_code == 200
        other_proof_id = other_checked.json()["proofs"][-1]["id"]
        for artifact in ("carton.pdf", "compliance.pdf"):
            assert product.get(f"/api/product/requests/{other['id']}/proofs/{other_proof_id}/{artifact}").status_code == 404
            assert product.get(f"/api/product/requests/{identifier}/proofs/{other_proof_id}/{artifact}").status_code == 404

        assert product.post("/api/auth/design/login", json={"username": "design", "password": credentials["design"]}).status_code == 200
        assert product.get(path).status_code == 200
        assert product.post("/api/auth/design/logout").status_code == 200
        assert product.get(path).status_code == 401
        assert product.get("/api/product/requests").status_code == 200
