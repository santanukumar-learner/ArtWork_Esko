from decimal import Decimal
from pathlib import Path

import pymupdf
import pytest

from artworkiq.artwork import TextRun, get_artwork, locate_literal_text
from artworkiq.quantity import quantity_tokens
from artworkiq.visual import compare_pages


DEMO = Path(__file__).resolve().parents[1] / "demo"


@pytest.fixture(scope="module")
def proofs():
    profiles = {}
    for role, filename in {
        "original": "berry-crunch.original.pdf",
        "corrected": "proof-a.synthetic.pdf",
        "faulty": "proof-b.synthetic.pdf",
    }.items():
        raw = (DEMO / filename).read_bytes()
        profiles[role] = raw, get_artwork(raw, filename)
    return profiles


def _elements(analysis, field):
    return [item for item in analysis["elements"] if item["field"] == field]


def test_original_has_grounded_targets_and_uses_visible_nutrition_facts(proofs):
    _, original = proofs["original"]
    values = {
        "net_weight": "480g",
        "oil": "Vegetable Oil (Rapeseed and Sunflower in varying proportions)",
        "sweetener": "Honey (1%)",
        "slogan": "Start tapping, swishing & shaking your tail fins!",
        "barcode": "120000000036",
    }
    for field, expected in values.items():
        item, = _elements(original, field)
        x0, y0, x1, y1 = item["bbox"]
        assert item["text"] == expected
        assert item["page"] == 1
        assert item["panel"] == "Back panel"
        assert 0 < x0 < x1 < original["pages"][0]["width"]
        assert 0 < y0 < y1 < original["pages"][0]["height"]
    assert len(_elements(original, "nutrition")) == 1
    nutrition = _elements(original, "nutrition")[0]["text"]
    assert "8 servings per container" in nutrition
    assert "Total Carbohydrate 66g" in nutrition
    assert "Typical Values" not in nutrition


def test_corrected_and_faulty_proofs_produce_distinct_crop_evidence(proofs):
    raw_original, original = proofs["original"]
    raw_a, corrected = proofs["corrected"]
    raw_b, faulty = proofs["faulty"]
    a = compare_pages(raw_original, raw_a)[1]
    b = compare_pages(raw_original, raw_b)[1]
    barcode = _elements(original, "barcode")[0]
    (logo,) = [item for item in _elements(original, "logo") if item["panel"] == "Front upper flap"]

    assert a.blank(barcode["bbox"]) == (0, 0)
    assert not _elements(corrected, "barcode")
    assert b.blank(barcode["bbox"])[0] > 0.1
    assert _elements(faulty, "barcode")[0]["text"] == barcode["text"]
    ratio_a, largest_a = a.protected_delta(logo["bbox"])
    ratio_b, largest_b = b.protected_delta(logo["bbox"])
    assert ratio_a < 0.005 and largest_a == 0
    assert ratio_b > 0.01 and largest_b > largest_a
    approved_boxes = [item["bbox"] for field in ("net_weight", "ingredients", "slogan", "barcode")
                      for item in _elements(original, field)]
    assert not a.unexpected(approved_boxes)
    assert b.unexpected(approved_boxes)


def test_universal_label_extracts_declared_volume_and_exact_copy_evidence():
    with pymupdf.open() as document:
        page = document.new_page(width=480, height=385)
        for point, text in [
            ((18, 25), "Front panel"),
            ((18, 65), "CLEANER FOR SEALED SURFACES"),
            ((18, 90), "NET VOLUME: 500 mL (16.9 fl oz)"),
            ((18, 122), "Usage: measure 25 mL into 1 L of water"),
            ((40, 150), "50 g"),
            ((18, 182), "Net contents:"),
            ((18, 200), "0,75 L"),
            ((18, 245), "Models AX-20, AX-2A and AX-2.1"),
            ((18, 276), "Actual model AX-2, shelf 2."),
            ((18, 312), "Replace this exact"),
            ((18, 328), "printed phrase."),
            ((18, 367), "Net weight: 10 mg/mL"),
        ]:
            page.insert_text(point, text, fontsize=12)
        raw = document.tobytes()

    artwork = get_artwork(raw, "cleaner.pdf")
    declarations = _elements(artwork, "net_weight")
    assert {item["text"] for item in declarations} == {"NET VOLUME: 500 mL", "16.9 fl oz", "0,75 L"}
    assert all(item["panel"] == "Page 1" for item in declarations)
    assert quantity_tokens("1.5 litres (50 fl. oz.)") == [(Decimal("1.5"), "l"), (Decimal(50), "fl oz")]
    assert quantity_tokens("50 ounces") == [(Decimal(50), "oz")]

    model, = locate_literal_text(artwork, "AX-2")
    assert model["text"] == "AX-2"
    assert 85 < model["bbox"][0] < model["bbox"][2] < 120
    assert not locate_literal_text(artwork, "ax-2")
    wrapped, = locate_literal_text(artwork, "Replace this exact printed phrase.")
    assert wrapped["bbox"][1] < 312 < wrapped["bbox"][3]


def test_sparse_native_copy_is_preserved_when_ocr_overlaps(monkeypatch):
    def overlapping_ocr(page, regions):
        text = "Model AX-O2"
        bbox = pymupdf.Rect(35, 30, 140, 60)
        return [TextRun(text, [bbox] * len(text), bbox, 12, (1, 0), "tesseract_ocr")], "extracted"

    monkeypatch.setattr("artworkiq.artwork._ocr_runs", overlapping_ocr)
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((40, 50), "Model AX-02", fontsize=12)
        raw = document.tobytes()

    artwork = get_artwork(raw, "model-code.pdf")
    model, = locate_literal_text(artwork, "AX-02")
    assert model["method"] == "native_pdf"
    assert not locate_literal_text(artwork, "AX-O2")
