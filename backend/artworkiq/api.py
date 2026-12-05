import json
import os
from pathlib import Path
import re
from typing import Annotated, Literal
from uuid import uuid4
from zipfile import BadZipFile

from dotenv import load_dotenv
from fastapi import APIRouter, Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import BaseModel, Field, UUID4, ValidationError
import pymupdf
from starlette.concurrency import run_in_threadpool

from .access import Team, TeamSessions, auth_routes
from .artwork import REVIEWED_ORIGINAL, get_artwork
from .handoff import (decide_review, freeze_checklist, latest_review, mark_review_superseded,
                      require_approved_brief, review_checklist, send_for_review)
from .reports import brief_csv, brief_pdf, casebook_pdf, compliance_pdf
from .quantity import quantity_tokens
from .revision import analyze_revision
from .rulebook import default_book, read_book, specification, valid_gtin
from .store import ProjectNotFound, Store, now, review_cases
from .verification import verify_proof


ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
DEMO = Path(os.getenv("ARTWORKIQ_DEMO_DIR") or ROOT / "demo")
FILE_LIMIT = 25 * 1024 * 1024
Release = Literal["interim", "final"]


class Review(BaseModel):
    decision: Literal["accept", "edit", "reject", "clarify"]
    target: str | None = Field(default=None, max_length=12000)
    note: str = Field(default="", max_length=4000)


class Answer(BaseModel):
    answer: str = Field(min_length=1, max_length=12000)


class DemoProof(BaseModel):
    contract_version: int | None = None
    release: Release = "interim"


class ProductDecision(BaseModel):
    decision: Literal["accept", "request_changes"]


class ChatMessage(BaseModel):
    id: UUID4 = Field(default_factory=uuid4)
    text: str = Field(min_length=1, max_length=4000)


def summary(project):
    proof = project["proofs"][-1] if project["proofs"] else None
    latest_proof = None
    if proof:
        status = "proof_checked" if proof["readiness"] == "READY_FOR_SIGN_OFF" else "proof_needs_review"
        latest_proof = {key: proof[key] for key in ("id", "filename", "contract_version", "release", "created_at")}
        latest_proof["final_print_hold"] = proof.get("final_print_hold", False)
    elif project["contracts"]:
        status = "checklist_frozen"
    elif any(event["action"] in {"Reviewed revision row", "Answered review question"} for event in project["history"]):
        status = "in_review"
    else:
        status = "submitted"
    review = latest_review(project)
    if review:
        if review["state"] == "pending":
            status = "awaiting_product"
        elif review["state"] == "changes_requested":
            status = "changes_requested"
        elif review["state"] == "superseded":
            status = "in_review"
        elif not proof or proof["contract_version"] != review.get("contract_version"):
            status = "ready_for_design"
    return {
        "id": project["id"], "name": project["name"], "country": project["country"],
        "demo": project["demo"], "created_at": project["created_at"],
        "original": {"filename": project["original"]["filename"]},
        "row_count": len(project["revision"]["rows"]), "contract_count": len(project["contracts"]),
        "proof_count": len(project["proofs"]), "status": status,
        "submitted_by": project.get("submitted_by"), "latest_proof": latest_proof,
    }


def _event(project, action, detail, **additional):
    project["history"].append({"at": now(), "action": action, "detail": detail, **additional})


def _lookup(collection, value, key="id"):
    item = next((item for item in collection if item[key] == value), None)
    if item is None:
        raise HTTPException(404, "Requested item was not found")
    return item


def _select(items, key, value):
    if value is None:
        if not items:
            raise HTTPException(409, "Complete the preceding workflow step first")
        return items[-1]
    return _lookup(items, value, key)


def _name(filename):
    return Path((filename or "upload").replace("\\", "/")).name[:220]


async def _read(file: UploadFile | None, suffix):
    if file is None:
        return None, None
    filename = _name(file.filename)
    if not filename.lower().endswith(suffix):
        raise HTTPException(422, f"Expected a {suffix} file")
    data = await file.read(FILE_LIMIT + 1)
    if not data or len(data) > FILE_LIMIT:
        raise HTTPException(413, "The file is empty or exceeds the 25 MiB upload limit")
    return data, filename


def _artwork(data, filename):
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass or not 1 <= len(doc) <= 30:
                raise HTTPException(422, "Use an unlocked artwork PDF with 1 to 30 pages")
            subject = doc.metadata.get("subject") or ""
            declared = subject.casefold()
            fixture_subject = subject if "synthetic" in declared and ("fixture" in declared or "not for production" in declared) else None
        return dict(get_artwork(data, filename), fixture_subject=fixture_subject)
    except (pymupdf.FileDataError, RuntimeError, ValueError) as error:
        raise HTTPException(422, "The PDF could not be read as artwork") from error


def _public_artwork(analysis, digest, keep_elements=True):
    artifact = {"filename": analysis["source"], "sha256": digest, "pages": analysis["pages"]}
    if keep_elements:
        artifact["elements"] = analysis["elements"]
    return artifact


def _create_project(store, original, filename, email, workbook, workbook_name, name, country, demo=False, submitted_by=None):
    if not email.strip() or len(email) > 24000:
        raise HTTPException(422, "Enter a change email of 1 to 24,000 characters")
    country = country.strip().upper()
    if len(country) != 2 or not country.isascii() or not country.isalpha():
        raise HTTPException(422, "Use a two-letter market code")
    analysis = _artwork(original, filename)
    requested_only = not demo and analysis["hash"] != REVIEWED_ORIGINAL
    revision = analyze_revision(email, analysis, workbook, workbook_name or "reference.xlsx",
                                country=country, requested_only=requested_only)
    digest = store.save_file(original)
    workbook_ref = None
    if workbook:
        workbook_ref = {"filename": workbook_name, "sha256": store.save_file(workbook),
                        "status": revision["reference"]["status"]}
    title = (name or Path(filename).stem).strip()[:120] or "Artwork review"
    project = {
        "id": uuid4().hex, "name": title, "country": country, "demo": demo, "created_at": now(),
        "original": _public_artwork(analysis, digest), "workbook": workbook_ref,
        "email": email, "email_sha256": store.save_file(email.encode()),
        "submitted_by": submitted_by,
        "revision": revision, "contracts": [], "proofs": [], "history": [],
        "reviewed_cases": review_cases(store, title + " " + " ".join(row["element"] for row in revision["rows"])),
    }
    action = "Submitted by Product Team" if submitted_by == "product" else "Created project"
    _event(project, action, f"Imported {filename} and extracted {len(revision['instructions'])} email instructions.")
    store.create(project)
    return project


def _resolve_row(row, target, source):
    target = target.strip()
    field = row["field"]
    if not target and field != "barcode" and not (field == "copy" and row["action"] == "remove"):
        raise HTTPException(422, "Enter the exact approved value")
    if re.sub(r"[.!?]+$", "", target.casefold()) in {"tbd", "pending", "unknown", "not sure", "to be confirmed", "to be determined", "n/a"}:
        raise HTTPException(422, "Leave the row open until an exact approved value is available")
    if field == "barcode" and target and not valid_gtin(target):
        raise HTTPException(422, "Enter the assigned GTIN with its valid check digit")
    mass = r"(?<![-\d.])(\d+(?:[.,]\d+)?)\s*(?:g|kg|oz|lbs?|grams?|kilograms?|ounces?|pounds?)\b"
    if field == "net_weight" and not any(amount > 0 for amount, _ in quantity_tokens(target)):
        raise HTTPException(422, "Enter an approved net quantity with units, such as 600 g or 750 mL")
    if field == "serving_count" and not re.fullmatch(r"(?:about\s+)?[1-9]\d*(?:\.\d+)?(?:\s+servings?(?:\s+per\s+container)?)?", target, re.I):
        raise HTTPException(422, "Enter the approved serving count")
    if field == "serving_size" and not (re.search(mass, target, re.I) or re.search(r"\d\s*(?:cups?|tbsp|tsp|tablespoons?|teaspoons?|pieces?)\b", target, re.I)):
        raise HTTPException(422, "Include the units and approved serving-size declaration")
    if field in {"sweetener", "oil"} and not any(character.isalpha() for character in target):
        raise HTTPException(422, "Enter the exact approved ingredient wording")
    if "proposal_source" not in row:
        row["proposal_source"] = row["source"]
    row["target"] = target
    row["source"] = source
    row["status"] = "ready"
    if field == "barcode":
        row["action"] = "replace" if target else "remove"
    elif row["action"] == "remove" and target:
        row["action"] = "replace"


def _verify(store, project_id, data, filename, version, release, rulebook_data=None,
            specs_data=None, specs_filename=None, regulatory_data=None, regulatory_filename=None, synthetic=False):
    project = store.get(project_id)
    require_approved_brief(project, version)
    if version is None and not project["contracts"]:
        raise HTTPException(409, "Freeze a revision contract before verifying a proof")
    contract = _select(project["contracts"], "version", version)
    analysis = _artwork(data, filename)
    synthetic = synthetic or bool(analysis["fixture_subject"])
    original_data = store.path(project["original"]["sha256"]).read_bytes()
    original = dict(project["original"], source=project["original"]["filename"])
    requested_only = contract.get("scope") == "requested"
    book = read_book(rulebook_data) if rulebook_data is not None or not requested_only else None
    spec = specification(specs_data, specs_filename) if specs_data else None
    references = {}
    if regulatory_data:
        doc = _artwork(regulatory_data, regulatory_filename)
        references = {"filename": regulatory_filename, "sha256": store.save_file(regulatory_data),
                      "pages": len(doc["pages"])}
    actual_product = next((element["text"] for element in original["elements"] if element["field"] == "product_name"), "")
    assessment = verify_proof(original_data, data, original, analysis, contract, book, project["country"],
                              actual_product or project["name"], release, spec, references, requested_only=requested_only)
    proof = {
        "id": uuid4().hex, "created_at": now(), "contract_version": contract["version"], "synthetic": synthetic,
        **_public_artwork(analysis, store.save_file(data), keep_elements=False), **assessment,
        "rulebook_sha256": store.save_file(rulebook_data or book.model_dump_json().encode()) if book else None,
        "specification": dict(spec, sha256=store.save_file(specs_data)) if spec else None,
        "regulatory_document": references or None,
    }
    with store.change(project_id) as current:
        require_approved_brief(current, contract["version"])
        if release == "final":
            latest = current["contracts"][-1]["version"]
            for applies, rule_id, label, expected, observed, reason, source in (
                (contract["version"] != latest, "RELEASE-CHECKLIST", "Current release checklist", f"Frozen v{latest}", f"Frozen v{contract['version']}",
                 "This verification uses a superseded contract. Run final verification against the current version.",
                 f"Frozen checklist v{contract['version']} · current job v{latest}"),
                (synthetic, "RELEASE-FIXTURE", "Production proof origin", "Production artwork", "Declared synthetic proof",
                 "The submitted proof is declared synthetic and cannot qualify for final print release.",
                 f"{filename} · PDF subject: {analysis['fixture_subject']}" if analysis["fixture_subject"] else f"{filename} · bundled demo intake"),
                (contract.get("status") == "interim", "RELEASE-APPROVAL", "Checklist approval for final release",
                 "Fully reviewed release checklist", f"Interim checklist v{contract['version']}",
                 "The frozen checklist still has unresolved approvals. Complete and freeze the release checklist.",
                 f"Frozen checklist v{contract['version']} · status interim"),
            ):
                if not applies:
                    continue
                proof["findings"].append({"id": rule_id, "element": label, "state": "FAIL", "expected": expected,
                                          "observed": observed, "reason": reason, "source": source, "severity": "blocker",
                                          "evidence": [], "original_evidence": [], "category": "release",
                                          "reviewer_decision": None})
                proof["counts"]["FAIL"] += 1
                proof["readiness"] = "BLOCKED"
        current["proofs"].append(proof)
        _event(current, "Verified proof", f"{filename} · contract v{contract['version']} · {proof['readiness']}")
    return current


def create_app(data_dir=None, *, team_passwords: dict[Team, str] | None = None,
               team_signup_codes: dict[Team, str] | None = None):
    storage = Path(data_dir or os.getenv("ARTWORKIQ_DATA") or ROOT / ".artworkiq")
    store = Store(storage if storage.is_absolute() else ROOT / storage)
    app = FastAPI(title="ArtworkIQ", version="1.0")
    app.state.store = store
    sessions = TeamSessions(store, team_passwords, team_signup_codes)
    app.include_router(auth_routes(sessions))
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
                       allow_methods=["GET", "POST", "PATCH"], allow_headers=["*"])

    @app.middleware("http")
    async def protect_api(request: Request, call_next):
        if not request.url.path.startswith("/api/"):
            return await call_next(request)
        if (request.method not in {"GET", "HEAD", "OPTIONS"}
                and request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}):
            return JSONResponse({"detail": "Send this request from the ArtworkIQ workspace."}, status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    def require_product(request: Request):
        return sessions.require("product", request)

    def require_design(request: Request):
        return sessions.require("design", request)

    product = APIRouter(prefix="/api/product", dependencies=[Depends(require_product)])
    design = APIRouter(prefix="/api", dependencies=[Depends(require_design)])

    @app.exception_handler(ProjectNotFound)
    async def unknown_project(_, __):
        return Response('{"detail":"Project was not found"}', status_code=404, media_type="application/json")

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    async def save_upload(artwork, email, workbook, name, country, submitted_by):
        artwork_data, filename = await _read(artwork, ".pdf")
        workbook_data, workbook_name = await _read(workbook, ".xlsx")
        return await run_in_threadpool(_create_project, store, artwork_data, filename, email, workbook_data,
                                       workbook_name, name, country, submitted_by=submitted_by)

    def require_handoff(project):
        if project.get("submitted_by") != "product":
            raise ProjectNotFound(project["id"])
        return project

    def product_detail(project):
        review = latest_review(project)
        return dict(summary(project), review={
            **{key: review[key] for key in ("id", "number", "state", "sent_by", "sent_at")},
            **{key: review.get(key) for key in ("decided_by", "decided_at", "contract_version")},
            "rows": review["checklist"]["rows"], "checklist_status": review["checklist"]["status"],
        } if review else None)

    def post_message(project_id, team, username, submission):
        project = store.get(project_id)
        if team == "product":
            require_handoff(project)
        text = submission.text.strip()
        if not text:
            raise HTTPException(422, "Enter a message")
        message = store.add_message(project_id, str(submission.id), team, username, text)
        if (message["team"], message["username"], message["text"]) != (team, username, text):
            raise HTTPException(409, "This message ID is already in use")
        return message

    @product.get("/requests")
    def product_requests():
        return {"projects": [summary(project) for project in store.all() if project.get("submitted_by") == "product"]}

    @product.post("/requests", status_code=201)
    async def submit_request(artwork: Annotated[UploadFile, File()], email: Annotated[str, Form()],
                             workbook: Annotated[UploadFile | None, File()] = None,
                             name: Annotated[str, Form()] = "", country: Annotated[str, Form()] = "US"):
        return summary(await save_upload(artwork, email, workbook, name, country, "product"))

    @product.get("/requests/{project_id}")
    def product_request(project_id: str):
        return product_detail(require_handoff(store.get(project_id)))

    @product.get("/requests/{project_id}/original.pdf")
    def product_original(project_id: str):
        original = require_handoff(store.get(project_id))["original"]
        return FileResponse(store.path(original["sha256"]), media_type="application/pdf",
                            filename=original["filename"], content_disposition_type="inline")

    @product.post("/requests/{project_id}/reviews/{review_id}/decision")
    def review_handoff(project_id: str, review_id: str, submission: ProductDecision,
                       username: Annotated[str, Depends(require_product)]):
        with store.change(project_id) as current:
            require_handoff(current)
            review = decide_review(current, review_id, submission.decision, username)
            if review:
                action = "Product accepted change brief" if review["state"] == "accepted" else "Product requested changes"
                _event(current, action, f"Review {review['number']} · {username}", review_id=review_id, reviewer=username)
        return product_detail(current)

    @product.get("/requests/{project_id}/messages")
    def product_messages(project_id: str, after: Annotated[int, Query(ge=0)] = 0):
        require_handoff(store.get(project_id))
        return {"messages": store.messages(project_id, after)}

    @design.get("/chats")
    def chat_inbox():
        return {"conversations": store.chat_threads()}

    @design.get("/projects/{project_id}/messages")
    def design_messages(project_id: str, after: Annotated[int, Query(ge=0)] = 0):
        store.get(project_id)
        return {"messages": store.messages(project_id, after)}

    @product.post("/requests/{project_id}/messages", status_code=201)
    def product_message(project_id: str, submission: ChatMessage, username: Annotated[str, Depends(require_product)]):
        return post_message(project_id, "product", username, submission)

    @design.post("/projects/{project_id}/messages", status_code=201)
    def design_message(project_id: str, submission: ChatMessage, username: Annotated[str, Depends(require_design)]):
        return post_message(project_id, "design", username, submission)

    @product.get("/requests/{project_id}/proofs/{proof_id}/{artifact}")
    def product_proof_artifact(project_id: str, proof_id: str, artifact: Literal["carton.pdf", "compliance.pdf"]):
        current = require_handoff(store.get(project_id))
        proof = _lookup(current["proofs"], proof_id)
        if artifact == "carton.pdf":
            return FileResponse(store.path(proof["sha256"]), media_type="application/pdf",
                                filename=proof["filename"], content_disposition_type="inline")
        return Response(compliance_pdf(current, proof, include_audit_reference=False), media_type="application/pdf",
                        headers={"Content-Disposition": 'attachment; filename="proof-verification-report.pdf"'})

    @design.get("/projects")
    def list_projects():
        return {"projects": [summary(project) for project in store.all()]}

    @design.get("/projects/{project_id}")
    def project(project_id: str):
        return store.get(project_id)

    @design.post("/projects", status_code=201)
    async def create(artwork: Annotated[UploadFile, File()], email: Annotated[str, Form()],
                     workbook: Annotated[UploadFile | None, File()] = None,
                     name: Annotated[str, Form()] = "", country: Annotated[str, Form()] = "US"):
        return await save_upload(artwork, email, workbook, name, country, "design")

    @design.post("/demo", status_code=201)
    def import_demo():
        if not (DEMO / "berry-crunch.original.pdf").is_file():
            example = max((item for item in store.all() if item["demo"]),
                          key=lambda item: len(item["proofs"]), default=None)
            if example:
                return example
            raise HTTPException(404, "The Berry Crunch example files are unavailable. Create a project from your own artwork.")
        return _create_project(store, (DEMO / "berry-crunch.original.pdf").read_bytes(), "berry-crunch.original.pdf",
                               (DEMO / "email.txt").read_text(encoding="utf-8-sig"),
                               (DEMO / "berry-crunch.draft.xlsx").read_bytes(), "berry-crunch.draft.xlsx",
                               "Berry Crunch · US carton", "US", demo=True)

    @design.patch("/projects/{project_id}/rows/{row_id}")
    def review_row(project_id: str, row_id: str, review: Review):
        with store.change(project_id) as current:
            revision = current["revision"]
            row = _lookup(revision["rows"], row_id)
            old = {key: row.get(key) for key in ("target", "status", "source", "decision")}
            if review.decision == "edit":
                if review.target is None:
                    raise HTTPException(422, "An edit requires an exact target")
                _resolve_row(row, review.target, f"Reviewer edit · {review.target}" + (f" · {review.note}" if review.note else ""))
            elif review.decision == "accept" and (row["status"] != "ready" or row["target"] is None):
                raise HTTPException(409, "Supply an approved value or leave this item open")
            elif review.decision == "clarify":
                row["status"] = "needs_review"
                if not any(row_id in item["row_ids"] and not item["answer"] for item in revision["questions"]):
                    question = review.note.strip() or f"What exact change should be approved for {row['element']}?"
                    revision["questions"].append({
                        "id": f"Q{len(revision['questions']) + 1:02d}", "field": row["field"], "question": question,
                        "text": question, "reason": "Reviewer requested clarification.", "row_ids": [row_id],
                        "required": row["required"], "evidence": row["evidence"], "answer": None,
                    })
            row["decision"] = review.decision
            row["note"] = review.note
            case = {"element": row["element"], "field": row["field"], "target": row["target"], "detail": review.note,
                    "decision": review.decision, "evidence": row["evidence"], "source_version": current["original"]["sha256"],
                    "country": current["country"], "previous": old}
            _event(current, "Reviewed revision row", f"{row_id} · {review.decision} · {row['element']}", case=case)
            mark_review_superseded(current)
        return current

    @design.post("/projects/{project_id}/rows/accept-ready")
    def accept_ready(project_id: str):
        with store.change(project_id) as current:
            selected = [row for row in current["revision"]["rows"]
                        if row["status"] == "ready" and row["target"] is not None and not row.get("decision")]
            if not selected:
                raise HTTPException(409, "There are no unreviewed ready rows")
            for row in selected:
                row["decision"] = "accept"
                case = {"element": row["element"], "field": row["field"], "target": row["target"], "detail": "Explicit bulk review of ready rows",
                        "decision": "accept", "evidence": row["evidence"], "source_version": current["original"]["sha256"],
                        "country": current["country"]}
                _event(current, "Reviewed revision row", f"{row['id']} · accept · {row['element']}", case=case)
            mark_review_superseded(current)
        return current

    @design.patch("/projects/{project_id}/questions/{question_id}")
    def answer_question(project_id: str, question_id: str, submission: Answer):
        answer = submission.answer.strip()
        if not answer:
            raise HTTPException(422, "Enter an answer")
        with store.change(project_id) as current:
            revision = current["revision"]
            question = _lookup(revision["questions"], question_id)
            question["answer"] = answer
            question["answered_at"] = now()
            for row_id in question["row_ids"]:
                if question.get("apply_to_target") is False:
                    continue
                row = _lookup(revision["rows"], row_id)
                if row.get("decision") == "reject":
                    continue
                _resolve_row(row, answer, f"Reviewer answer · {question_id} · {answer}")
                row["decision"] = "edit"
            _event(current, "Answered review question", f"{question_id} · {answer}")
            mark_review_superseded(current)
        return current

    @design.post("/projects/{project_id}/product-review")
    def submit_product_review(project_id: str, username: Annotated[str, Depends(require_design)]):
        with store.change(project_id) as current:
            require_handoff(current)
            review = send_for_review(current, username)
            if review:
                _event(current, "Design sent change brief for Product approval", f"Review {review['number']} · {username}",
                       review_id=review["id"], reviewer=username)
        return current

    @design.post("/projects/{project_id}/approve")
    def approve(project_id: str):
        with store.change(project_id) as current:
            if current.get("submitted_by") == "product":
                raise HTTPException(409, "Send this brief for Product approval")
            contract = freeze_checklist(current, review_checklist(current))
            _event(current, "Froze revision contract", f"Version {contract['version']} · {contract['status']}")
        return current

    @design.post("/projects/{project_id}/verify")
    async def verify(project_id: str, proof: Annotated[UploadFile, File()],
                     rulebook: Annotated[UploadFile | None, File()] = None,
                     specifications: Annotated[UploadFile | None, File()] = None,
                     regulations: Annotated[UploadFile | None, File()] = None,
                     contract_version: Annotated[int | None, Form()] = None,
                     release: Annotated[Release, Form()] = "interim"):
        data, filename = await _read(proof, ".pdf")
        rules, _ = await _read(rulebook, ".json")
        specs, specs_name = await _read(specifications, ".xlsx")
        refs, refs_name = await _read(regulations, ".pdf")
        try:
            return await run_in_threadpool(_verify, store, project_id, data, filename, contract_version,
                                           release, rules, specs, specs_name, refs, refs_name)
        except (ValidationError, UnicodeDecodeError, json.JSONDecodeError, BadZipFile, InvalidFileException, KeyError) as error:
            raise HTTPException(422, f"Invalid rulebook or specification: {str(error)[:300]}") from error

    @design.post("/projects/{project_id}/demo-proof/{variant}")
    def demo_proof(project_id: str, variant: Literal["a", "b"], options: DemoProof | None = None):
        current = store.get(project_id)
        if not current["demo"]:
            raise HTTPException(409, "Synthetic proofs are available for the example project")
        options = options or DemoProof()
        filename = f"proof-{variant}.synthetic.pdf"
        path = DEMO / filename
        if not path.is_file():
            proof = next((item for item in current["proofs"] if item["synthetic"] and item["filename"] == filename), None)
            if not proof:
                raise HTTPException(404, "This synthetic proof is unavailable.")
            path = store.path(proof["sha256"])
        return _verify(store, project_id, path.read_bytes(), filename, options.contract_version,
                       options.release, synthetic=True)

    @design.patch("/projects/{project_id}/proofs/{proof_id}/findings/{finding_id}")
    def review_finding(project_id: str, proof_id: str, finding_id: str, review: Review):
        with store.change(project_id) as current:
            proof = _lookup(current["proofs"], proof_id)
            finding = _lookup(proof["findings"], finding_id)
            finding["reviewer_decision"] = review.decision
            finding["reviewer_note"] = review.note
            case = {"element": finding["element"], "field": finding.get("field"), "target": finding.get("expected"),
                    "detail": review.note, "decision": review.decision, "evidence": finding["evidence"],
                    "source_version": proof["sha256"], "country": current["country"], "contract_version": proof["contract_version"]}
            _event(current, "Reviewed proof finding", f"{finding_id} · {review.decision} · {finding['element']}", case=case)
        return current

    @design.get("/projects/{project_id}/original.pdf")
    def original_pdf(project_id: str):
        return FileResponse(store.path(store.get(project_id)["original"]["sha256"]), media_type="application/pdf")

    @design.get("/projects/{project_id}/proofs/{proof_id}.pdf")
    def proof_file(project_id: str, proof_id: str):
        proof = _lookup(store.get(project_id)["proofs"], proof_id)
        return FileResponse(store.path(proof["sha256"]), media_type="application/pdf")

    @design.get("/rules")
    def rules():
        return default_book().model_dump()

    @design.get("/cases")
    def cases(q: str = ""):
        return {"cases": review_cases(store, q[:1000])}

    @design.get("/projects/{project_id}/exports/{filename}")
    def export(project_id: str, filename: Literal["brief.pdf", "brief.csv", "compliance.pdf", "audit.json", "casebook.pdf", "contract.json"],
               contract_version: int | None = None, proof_id: str | None = None):
        current = store.get(project_id)
        if filename == "audit.json":
            data = json.dumps(current, ensure_ascii=False, indent=2).encode()
            media_type = "application/json"
        elif filename == "casebook.pdf":
            data = casebook_pdf(current)
            media_type = "application/pdf"
        elif filename == "compliance.pdf":
            proof = _select(current["proofs"], "id", proof_id)
            data = compliance_pdf(current, proof)
            media_type = "application/pdf"
        else:
            contract = _select(current["contracts"], "version", contract_version)
            if filename == "contract.json":
                data = json.dumps(contract, ensure_ascii=False, indent=2).encode()
                media_type = "application/json"
            else:
                data = brief_csv(contract) if filename == "brief.csv" else brief_pdf(current, contract)
                media_type = "text/csv" if filename == "brief.csv" else "application/pdf"
        return Response(data, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    app.include_router(product)
    app.include_router(design)
    return app


app = create_app()
