"""Snapshots and approval state for the Design-to-Product handoff."""

from copy import deepcopy
from hashlib import sha256
import json
from uuid import uuid4

from fastapi import HTTPException

from .store import now


def latest_review(project):
    reviews = project.get("product_reviews", [])
    return reviews[-1] if reviews else None


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def review_checklist(project):
    revision = project["revision"]
    rows = deepcopy(revision["rows"])
    if not any(row["status"] == "ready" and row.get("decision") in {"accept", "edit"} and row["target"] is not None
               for row in rows):
        raise HTTPException(409, "Accept at least one supported change before submitting the checklist")
    for row in rows:
        if row["status"] == "ready" and not row.get("decision"):
            row["status"] = "needs_review"
            row["freeze_reason"] = "No reviewer decision was recorded before this checklist was frozen."
    open_questions = any(question["required"] and not question["answer"]
                         and (not question["row_ids"] or any(
                             row["id"] in question["row_ids"] and row.get("decision") != "reject"
                             and (row["status"] != "ready" or question.get("apply_to_target") is False)
                             for row in rows))
                         for question in revision["questions"])
    interim = open_questions or any(row["status"] != "ready" and row.get("decision") != "reject" for row in rows)
    return {
        "rows": rows, "protected": deepcopy(revision["protected"]), "questions": deepcopy(revision["questions"]),
        "conflicts": deepcopy(revision["conflicts"]), "original_sha256": project["original"]["sha256"],
        "email_sha256": project["email_sha256"], "status": "interim" if interim else "approved",
        **({"scope": revision["scope"]} if "scope" in revision else {}),
    }


def freeze_checklist(project, checklist, product_review=None):
    contract = dict(deepcopy(checklist), version=len(project["contracts"]) + 1, approved_at=now())
    if product_review:
        contract["product_review_id"] = product_review["id"]
        contract["design_reviewed_by"] = product_review["sent_by"]
        contract["product_approved_by"] = product_review["decided_by"]
    contract["sha256"] = _digest(contract)
    project["contracts"].append(contract)
    return contract


def send_for_review(project, username):
    review = latest_review(project)
    if review and review["state"] == "pending":
        return None
    if review and review["state"] == "accepted":
        raise HTTPException(409, "Product Team has accepted this brief. Update the draft to send a new review.")
    checklist = review_checklist(project)
    reviews = project.setdefault("product_reviews", [])
    review = {
        "id": uuid4().hex, "number": len(reviews) + 1, "state": "pending", "sent_at": now(),
        "sent_by": username, "draft_sha256": _digest(project["revision"]), "checklist": checklist,
    }
    reviews.append(review)
    return review


def mark_review_superseded(project):
    review = latest_review(project)
    if (review and review["state"] in {"pending", "accepted"}
            and review["draft_sha256"] != _digest(project["revision"])):
        review["state"] = "superseded"
        review["superseded_at"] = now()


def decide_review(project, review_id, decision, username):
    review = latest_review(project)
    if not review or review["id"] != review_id:
        raise HTTPException(409, "This brief has been replaced. Open the latest Product review.")
    state = "accepted" if decision == "accept" else "changes_requested"
    if review["state"] == state:
        return None
    if review["state"] != "pending" or review["draft_sha256"] != _digest(project["revision"]):
        raise HTTPException(409, "This brief is no longer awaiting Product approval. Refresh the request.")
    review.update(state=state, decided_at=now(), decided_by=username)
    if state == "accepted":
        contract = freeze_checklist(project, review["checklist"], product_review=review)
        review["contract_version"] = contract["version"]
    return review


def require_approved_brief(project, version=None):
    if project.get("submitted_by") != "product":
        return
    review = latest_review(project)
    if not review or review["state"] != "accepted" or review["draft_sha256"] != _digest(project["revision"]):
        raise HTTPException(409, "Product Team must accept the current change brief before proof verification")
    if version is not None and version != review["contract_version"]:
        raise HTTPException(409, "Select the current checklist accepted by Product Team")
