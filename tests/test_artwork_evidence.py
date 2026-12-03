from pathlib import Path

import pytest

from artworkiq.artwork import get_artwork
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
