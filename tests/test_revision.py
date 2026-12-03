import json
from io import BytesIO

import httpx
from openpyxl import Workbook

from artworkiq.revision import analyze_revision, extract_instructions


EMAIL = (
    "Hi team, we are moving Berry Crunch from 480 g to 600 g from the next production run. "
    "We are also simplifying the recipe: the oil is now sunflower oil only, and we are replacing the honey with date syrup. "
    'Please remove the line "Start tapping, swishing & shaking your tail fins!" as marketing is replacing it with new copy '
    "\u201cBerry good mornings start with a splash of crunch\u201d. "
    "The new barcode is coming from the GS1 team next week, so leave that empty for now."
)


def _evidence(field, text, panel="Back panel", page=1, x=10):
    return {"field": field, "text": text, "page": page, "panel": panel, "bbox": [x, 20, x + 25, 35]}


def _artwork():
    return {
        "elements": [
            _evidence("net_weight", "480g"),
            _evidence("net_weight", "480 g", "Front panel", 2),
            _evidence("oil", "Vegetable Oil (Rapeseed and Sunflower in varying proportions)"),
            _evidence("sweetener", "Honey (1%)"),
            _evidence("slogan", "Start tapping, swishing & shaking your tail fins!"),
            _evidence("barcode", "1 20000 00003 6"),
            _evidence("serving_count", "8 servings per container", "Left panel"),
            _evidence("serving_size", "Serving size 85", "Left panel"),
            _evidence("ingredients", "INGREDIENTS: Sunflower Seeds, Walnuts, Honey (1%)"),
            _evidence("nutrition", "Nutrition Facts Total Carbohydrate 66g", "Left panel"),
            _evidence("logo", "Dancing Fish", "Front panel"),
        ],
        "lines": [_evidence("other", "Sunflower Seeds", x=19)],
    }


def _workbook_bytes():
    book = Workbook()
    tab = book.active
    tab.title = "Content Sheet - US"
    tab["D3"], tab["E3"] = "Status", "Draft / In Review"
    tab["A26"], tab["B26"] = "Ingredient List", "Sunflower seeds, Honey (9%)"
    tab["A34"], tab["B34"] = "Number of Servings per Package", 8
    tab["A36"], tab["B36"] = "Serving Size", "Not clearly legible in extracted artwork text"
    tab["A46"], tab["D46"] = "Nutrient Composition", "480g"
    tab["A53"], tab["B53"] = "Total Carbohydrate", "15g"
    content = BytesIO()
    book.save(content)
    return content.getvalue()


def test_extracts_five_email_instructions_with_exact_spans(monkeypatch):
    monkeypatch.delenv("ARTWORKIQ_LLM_BASE_URL", raising=False)
    instructions, _, mode = extract_instructions(EMAIL)
    assert mode["mode"] == "rules"
    assert [(item["field"], item["new"]) for item in instructions] == [
        ("net_weight", "600 g"), ("oil", "sunflower oil"), ("sweetener", "date syrup"),
        ("slogan", "Berry good mornings start with a splash of crunch"), ("barcode", ""),
    ]
    assert instructions[-1]["action"] == "remove"
    for item in instructions:
        assert item["quote"] == EMAIL[item["start"]:item["end"]]
        assert item["line"] == 1
        assert item["column"] == item["start"] + 1


def test_non_pack_mass_change_is_not_a_net_weight_proposal(monkeypatch):
    monkeypatch.delenv("ARTWORKIQ_LLM_BASE_URL", raising=False)
    brief = analyze_revision("Reduce added sugar from 15 g to 10 g. The oil is now sunflower oil only.", _artwork())
    assert [item["field"] for item in brief["instructions"]] == ["oil"]


def test_mixed_oil_and_invalid_gtin_remain_open(monkeypatch):
    monkeypatch.delenv("ARTWORKIQ_LLM_BASE_URL", raising=False)
    brief = analyze_revision("The oil is now sunflower oil and coconut oil. Barcode should be 120000000035.", _artwork())
    rows = {row["field"]: row for row in brief["rows"]}
    assert rows["oil"]["status"] == rows["barcode"]["status"] == "needs_review"
    assert "coconut oil" in rows["oil"]["target"].lower()
    assert "GTIN check digit" in rows["barcode"]["reason"]


def test_reconciles_draft_with_artwork_and_leaves_unknown_values_open(monkeypatch):
    monkeypatch.delenv("ARTWORKIQ_LLM_BASE_URL", raising=False)
    brief = analyze_revision(EMAIL, _artwork(), _workbook_bytes())
    rows = {row["field"]: row for row in brief["rows"]}
    assert brief["reference"]["status"] == "Draft / In Review"
    conflict = brief["conflicts"][0]
    assert conflict["artwork"] == "Honey (1%)"
    assert conflict["reference"] == "Honey (9%)"
    assert conflict["reference_evidence"][0]["cell"] == "B26"
    assert "Walnuts" in brief["conflicts"][1]["message"]
    assert brief["conflicts"][2]["reference_evidence"][0]["cell"] == "B53"
    assert rows["sweetener"]["target"] == "date syrup"
    assert rows["sweetener"]["status"] == "needs_review"
    assert rows["ingredients"]["target"] is None
    assert rows["serving_count"]["current"] == "8 servings per container"
    assert rows["serving_count"]["target"] is None
    assert rows["serving_size"]["target"] is None
    assert any(question["field"] == "barcode" and not question["row_ids"] for question in brief["questions"])
    assert rows["barcode"]["target"] == ""
    assert "net-content change" in rows["barcode"]["reason"]
    assert len(rows["net_weight"]["evidence"]) == 2
    assert rows["oil"]["evidence"][0]["bbox"] == [10, 20, 35, 35]
    assert "Seeds" not in rows["oil"]["current"]
    assert {item["field"] for item in brief["protected"]} == {"logo"}


def test_oil_evidence_does_not_fall_back_to_sunflower_seeds(monkeypatch):
    monkeypatch.delenv("ARTWORKIQ_LLM_BASE_URL", raising=False)
    brief = analyze_revision("The oil is now sunflower oil only.", {"lines": _artwork()["lines"]})
    assert brief["rows"][0]["evidence"] == []
    assert brief["rows"][0]["status"] == "needs_review"


def test_conflicting_email_targets_remain_unresolved(monkeypatch):
    monkeypatch.delenv("ARTWORKIQ_LLM_BASE_URL", raising=False)
    brief = analyze_revision("Change net weight to 600 g. Net weight should be 700 g.", _artwork())
    row = brief["rows"][0]
    assert row["target"] is None
    assert row["status"] == "needs_review"
    assert brief["conflicts"][0]["row_ids"] == [row["id"]]


def test_models_cannot_invent_email_evidence(monkeypatch):
    monkeypatch.setenv("ARTWORKIQ_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("ARTWORKIQ_LLM_MODEL", "test")
    model = {
        "instructions": [
            {"field": "net_weight", "action": "replace", "quote": "from 480 g to 600 g", "old": "480 g", "new": "700 g"},
            {"field": "claims", "action": "replace", "quote": "The certified claim is organic", "old": None, "new": "organic"},
        ],
        "candidate_impacts": ["claims"],
    }
    payload = {"choices": [{"message": {"content": json.dumps(model)}}]}
    monkeypatch.setattr("artworkiq.model.httpx.post", lambda url, **_: httpx.Response(200, json=payload, request=httpx.Request("POST", url)))
    instructions, _, mode = extract_instructions("Move from 480 g to 600 g.")
    assert mode["mode"] == "rules"
    assert [(item["field"], item["new"]) for item in instructions] == [("net_weight", "600 g")]


def test_valid_model_suggestion_requires_reviewer_confirmation(monkeypatch):
    monkeypatch.setenv("ARTWORKIQ_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("ARTWORKIQ_LLM_MODEL", "test")
    email = "Engineering requests 42 g per serving in the serving-size field."
    model = {
        "instructions": [{"field": "serving_size", "action": "replace", "quote": email, "old": None, "new": "42 g"}],
        "candidate_impacts": ["allergens"],
    }
    payload = {"choices": [{"message": {"content": json.dumps(model)}}]}
    monkeypatch.setattr("artworkiq.model.httpx.post", lambda url, **_: httpx.Response(200, json=payload, request=httpx.Request("POST", url)))
    brief = analyze_revision(email, _artwork())
    assert brief["ai"]["mode"] == "hybrid"
    assert [(row["field"], row["target"], row["status"]) for row in brief["rows"]] == [("serving_size", "42 g", "needs_review")]


def test_missing_or_malformed_workbook_preserves_revision(monkeypatch):
    monkeypatch.delenv("ARTWORKIQ_LLM_BASE_URL", raising=False)
    brief = analyze_revision(EMAIL, _artwork(), b"invalid workbook")
    assert brief["reference"]["status"] == "Unreadable"
    assert len(brief["instructions"]) == 5
