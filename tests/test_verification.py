import json
from pathlib import Path

import pymupdf as pdf
import pytest

from artworkiq.artwork import get_artwork
from artworkiq.revision import analyze_revision
from artworkiq.rulebook import default_book, read_book, valid_gtin
from artworkiq.verification import verify_proof


DEMO = Path(__file__).resolve().parents[1] / "demo"


@pytest.fixture(autouse=True)
def local_engines(monkeypatch):
    monkeypatch.delenv("ARTWORKIQ_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("ARTWORKIQ_VISION_BASE_URL", raising=False)


@pytest.fixture(scope="module")
def carton_files():
    filenames = ("berry-crunch.original.pdf", "proof-a.synthetic.pdf", "proof-b.synthetic.pdf")
    documents = {}
    for filename in filenames:
        raw = (DEMO / filename).read_bytes()
        documents[filename] = (raw, get_artwork(raw, filename))
    return documents


@pytest.fixture
def frozen_contract(carton_files):
    _, original = carton_files["berry-crunch.original.pdf"]
    brief = analyze_revision(
        (DEMO / "email.txt").read_text(encoding="utf-8-sig"),
        original,
        (DEMO / "berry-crunch.draft.xlsx").read_bytes(),
        "berry-crunch.draft.xlsx",
    )
    for row in brief["rows"]:
        if row["status"] == "ready":
            row["decision"] = "accept"
    return {"version": 1, "rows": brief["rows"], "protected": brief["protected"], "status": "interim"}


def _inspect(carton_files, contract, proof, *, country="US", release="interim", book=None, spec=None):
    original_data, original = carton_files["berry-crunch.original.pdf"]
    proof_data, artwork = carton_files[proof] if isinstance(proof, str) else proof
    return verify_proof(
        original_data, proof_data, original, artwork, contract,
        book or default_book(), country, "Berry Crunch", release, spec=spec,
    )


def _findings(report, category):
    return [finding for finding in report["findings"] if finding["category"] == category]


def _by_field(report, category):
    return {finding["field"]: finding for finding in _findings(report, category)}


def test_corrected_proof_preserves_art_and_remains_open_for_reviewer(carton_files, frozen_contract):
    report = _inspect(carton_files, frozen_contract, "proof-a.synthetic.pdf")
    contract = _by_field(report, "contract")
    for field in ("net_weight", "oil", "slogan", "barcode"):
        finding = contract[field]
        assert finding["state"] == "PASS"
        assert finding["evidence"][0]["bbox"]
        assert finding["original_evidence"][0]["bbox"]
    assert contract["barcode"]["observed"] == "Visually blank region"
    assert contract["barcode"]["evidence"][0]["method"] == "registered_region"
    assert contract["sweetener"]["state"] == "NEEDS_REVIEW"
    assert contract["sweetener"]["observed"] == "Date Syrup"
    assert contract["serving_count"]["state"] == "NEEDS_REVIEW"
    assert contract["nutrition"]["state"] == "NEEDS_REVIEW"
    claim = _by_field(report, "regulatory")["claims"]
    assert claim["state"] == "FAIL"
    assert claim["source_url"].endswith("section-101.60")
    assert [item["field"] for item in claim["evidence"]] == ["claims", "ingredients"]
    assert "Coconut Sugar" in claim["evidence"][1]["text"]
    assert _by_field(report, "regulatory")["manufacturer"]["state"] == "NEEDS_REVIEW"
    assert report["counts"]["FAIL"] == 1
    assert report["readiness"] == "BLOCKED"
    assert all(finding["state"] == "PASS" for finding in _findings(report, "protected"))
    assert not _findings(report, "visual")


def test_faulty_proof_flags_obsolete_text_rule_violations_and_changed_logo(carton_files, frozen_contract):
    report = _inspect(carton_files, frozen_contract, "proof-b.synthetic.pdf")
    findings = {finding["id"]: finding for finding in report["findings"]}
    contract = _by_field(report, "contract")
    assert [contract[field]["state"] for field in ("net_weight", "oil", "slogan", "barcode")] == ["FAIL"] * 4
    assert contract["net_weight"]["observed"] == "480g"
    assert contract["oil"]["observed"] == "Coconut Oil"
    assert contract["barcode"]["observed"] == "120000000036"
    assert "burst of crunch" in contract["slogan"]["observed"]
    assert any(finding["field"] == "sweetener" and finding["state"] == "FAIL"
               and finding["observed"] == "Honey (1%)" for finding in _findings(report, "contract"))
    assert findings["COPY-01"]["state"] == "FAIL"
    assert findings["BRAND-01"]["state"] == "FAIL"
    changes = _findings(report, "visual")
    assert any(finding["evidence"][0]["method"] == "registered_pixel_diff" for finding in changes)
    changed_logo, = [finding for finding in _findings(report, "protected")
                     if finding["field"] == "logo" and finding["state"] == "FAIL"]
    assert changed_logo["original_evidence"][0]["panel"] == "Front upper flap"
    assert report["readiness"] == "BLOCKED"


def test_blank_barcode_satisfies_interim_but_blocks_final_print(carton_files, frozen_contract):
    interim = _inspect(carton_files, frozen_contract, "proof-a.synthetic.pdf", release="interim")
    final = _inspect(carton_files, frozen_contract, "proof-a.synthetic.pdf", release="final")
    assert _by_field(interim, "contract")["barcode"]["state"] == "PASS"
    assert _by_field(interim, "industry_standard")["gtin"]["state"] == "NEEDS_REVIEW"
    assert _by_field(final, "industry_standard")["gtin"]["state"] == "FAIL"
    assert interim["final_print_hold"] and final["final_print_hold"]
    assert interim["readiness"] == "BLOCKED"  # Retained sugar claim is a separate failure.
    assert final["readiness"] == "BLOCKED"


def test_stale_rulebook_is_not_applied(carton_files, frozen_contract):
    stale = default_book().model_dump()
    stale["version"] -= 1
    document = json.dumps(stale).encode()
    report = _inspect(carton_files, frozen_contract, "proof-b.synthetic.pdf", book=read_book(document))
    assert report["rulebook_version"] == 1
    assert {finding["state"] for finding in _findings(report, "company")} == {"NOT_ASSESSED"}
    assert "active version" in _findings(report, "company")[0]["reason"]
    assert _by_field(report, "contract")["net_weight"]["state"] == "FAIL"


def test_us_rules_report_out_of_scope_for_other_markets(carton_files, frozen_contract):
    report = _inspect(carton_files, frozen_contract, "proof-a.synthetic.pdf", country="CA")
    assert {finding["state"] for finding in _findings(report, "company")} == {"NOT_ASSESSED"}
    assert {finding["state"] for finding in _findings(report, "regulatory")} == {"NOT_ASSESSED"}
    assert _by_field(report, "contract")["net_weight"]["state"] == "PASS"
    assert _by_field(report, "industry_standard")["gtin"]["state"] == "NEEDS_REVIEW"


@pytest.mark.parametrize("readable,expected", [(True, "FAIL"), (False, "NEEDS_REVIEW")])
def test_missing_mandatory_fields_and_unreadable_evidence(carton_files, frozen_contract, readable, expected):
    with pdf.open() as document:
        page = document.new_page()
        if readable:
            page.insert_text((60, 115), "Sample proof with readable packaging copy.")
        else:
            page.draw_circle((160, 150), 25, color=(0.35, 0.17, 0.5), fill=(0.35, 0.17, 0.5))
        raw = document.tobytes()
    artwork = get_artwork(raw, "sparse-proof.pdf")
    assert artwork["pages"][0]["readable"] is readable
    report = _inspect(carton_files, frozen_contract, (raw, artwork))
    findings = {finding["id"]: finding for finding in report["findings"]}
    for identifier in ("ING-01", "NUTR-01", "MFR-01", "REG-net_weight", "REG-ingredients", "REG-manufacturer"):
        assert findings[identifier]["state"] == expected
        assert not findings[identifier]["evidence"]
    assert _by_field(report, "contract")["net_weight"]["state"] == "NEEDS_REVIEW"


def _recipe_pdf(recipe, filename):
    with pdf.open() as document:
        page = document.new_page(width=900, height=450)
        page.insert_text((72, 85), f"INGREDIENTS: {recipe}", fontsize=12)
        data = document.tobytes()
    return data, get_artwork(data, filename)


def test_ingredient_reflow_exemption_does_not_hide_a_different_unrequested_ingredient():
    original_recipe = (
        "Wholegrain Oat Flakes, Toasted Walnuts, Sunflower Seeds, Dried Blueberries, Rapeseed Oil, Honey (1%)."
    )
    original_data, original = _recipe_pdf(original_recipe, "original.pdf")
    proof_recipe = (
        "Wholegrain Oat Flakes, Caramel Pecans, Sunflower Seeds, Dried Blueberries, Sunflower Oil, Date Syrup."
    )
    proof_data, proof = _recipe_pdf(proof_recipe, "changed.pdf")
    revision = analyze_revision("The oil is now sunflower oil only. Replace honey with date syrup.", original)
    report = verify_proof(
        original_data, proof_data, original, proof, revision,
        default_book(), "US", "Berry Crunch", "interim",
    )
    assert _by_field(report, "contract")["oil"]["state"] == "PASS"
    assert any(finding["id"].startswith("DIFF-") for finding in _findings(report, "visual"))


def test_wrong_oil_is_reported_even_when_the_approved_oil_also_appears():
    original_data, original = _recipe_pdf("Oats, Rapeseed Oil, Sunflower Seeds.", "original.pdf")
    proof_data, proof = _recipe_pdf("Oats, Canola Oil, Sunflower Oil, Sunflower Seeds.", "changed.pdf")
    revision = analyze_revision("The oil is now sunflower oil only.", original)
    report = verify_proof(
        original_data, proof_data, original, proof, revision,
        default_book(), "US", "Berry Crunch", "interim",
    )
    oil = _by_field(report, "contract")["oil"]
    assert oil["state"] == "FAIL"
    assert [item["text"] for item in oil["evidence"]] == ["Canola Oil", "Sunflower Oil"]


def test_correct_text_without_registerable_region_cannot_pass(carton_files, frozen_contract):
    proof_data, _ = carton_files["proof-a.synthetic.pdf"]
    with pdf.open(stream=proof_data, filetype="pdf") as proof:
        proof[0].set_rotation(90)
        altered = proof.tobytes()
    artwork = get_artwork(altered, "rotated-proof-a.pdf")
    report = _inspect(carton_files, frozen_contract, (altered, artwork))
    weight = _by_field(report, "contract")["net_weight"]
    assert weight["observed"] == "600 g"
    assert weight["state"] == "NEEDS_REVIEW"
    assert "could not be registered" in weight["reason"]
    assert all(finding["state"] == "NEEDS_REVIEW" for finding in _findings(report, "protected"))


def test_dangling_barcode_digits_are_not_a_blank_pass(carton_files, frozen_contract):
    proof_data, _ = carton_files["proof-a.synthetic.pdf"]
    with pdf.open(stream=proof_data, filetype="pdf") as proof:
        proof[0].insert_text((84, 816), "1 20000 00003 6", fontsize=7)
        altered = proof.tobytes()
    artwork = get_artwork(altered, "digits-only-proof.pdf")
    assert not any(item["field"] == "barcode" for item in artwork["elements"])
    report = _inspect(carton_files, frozen_contract, (altered, artwork))
    barcode = _by_field(report, "contract")["barcode"]
    assert barcode["state"] == "FAIL"
    assert barcode["evidence"][0]["text"] == "1 20000 00003 6"
    assert barcode["evidence"][0]["bbox"]


def test_mixed_pdf_with_raster_sensitive_field_requires_visual_review(carton_files, frozen_contract):
    with pdf.open() as text_image, pdf.open() as proof:
        image_page = text_image.new_page(width=210, height=70)
        image_page.insert_text((12, 40), "INGREDIENTS: Oats.", fontsize=13)
        raster = image_page.get_pixmap()
        page = proof.new_page()
        page.insert_text((50, 55), "A version of the carton.")
        page.insert_image(pdf.Rect(40, 80, 250, 150), pixmap=raster)
        blob = proof.tobytes()
    artwork = get_artwork(blob, "mixed-native-raster.pdf")
    assert artwork["pages"][0]["readable"]
    assert artwork["pages"][0]["raster_regions"]
    assert not any(item["field"] == "ingredients" for item in artwork["elements"])
    report = _inspect(carton_files, frozen_contract, (blob, artwork))
    assert _by_field(report, "regulatory")["ingredients"]["state"] == "NEEDS_REVIEW"


def test_approved_workbook_cannot_override_retired_gtin(carton_files, frozen_contract):
    gtin = "120000000036"
    assert valid_gtin(gtin)
    assert not valid_gtin(gtin[:-1] + "5")
    spec = {"filename": "approved-gtin.xlsx", "approved": True,
            "fields": {"gtin": [{"value": gtin, "cell": "Approved Specification!B2"}]}}
    report = _inspect(carton_files, frozen_contract, "proof-b.synthetic.pdf", release="final", spec=spec)
    check = _by_field(report, "industry_standard")["gtin"]
    assert check["state"] == "FAIL"
    assert "original GTIN remains" in check["reason"]
    assert {item["field"] for item in check["original_evidence"]} == {"barcode", "net_weight"}
    assert check["source_url"].startswith("https://ref.gs1.org/")
