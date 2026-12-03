from pathlib import Path

import pymupdf
import pytest

from artworkiq.artwork import get_artwork
from artworkiq.revision import _find_evidence
from artworkiq.verification import _contract_check
from artworkiq.visual import compare_pages


def test_multiline_ocr_slogan_preserves_measured_source_regions():
    artwork = {"elements": [], "lines": [
        {"id": "a", "text": "A little sunshine ~", "page": 1, "bbox": [100, 200, 300, 250],
         "method": "tesseract_ocr", "verification": "needs_review"},
        {"id": "b", "text": "in every bowl =", "page": 1, "bbox": [110, 230, 300, 270],
         "method": "tesseract_ocr", "verification": "needs_review"},
    ]}
    found = _find_evidence(artwork, "slogan", "A little sunshine in every bowl")
    assert len(found) == 1
    assert found[0]["text"] == "A little sunshine in every bowl"
    assert found[0]["bbox"] == [100, 200, 300, 270]
    assert found[0]["verification"] == "needs_review"
    assert _find_evidence(artwork, "slogan", "An unrelated slogan") == []


def test_flattened_pdf_reads_ocr_fields_and_retains_review_status():
    data_dir = Path(__file__).resolve().parents[1] / ".tools" / "tessdata"
    if not (data_dir / "eng.traineddata").is_file():
        pytest.skip("Local English OCR data is unavailable")
    with pymupdf.open() as original:
        page = original.new_page(width=560, height=280)
        page.insert_text((30, 50), "A little sunshine", fontsize=18)
        page.insert_text((35, 75), "in every bowl", fontsize=18)
        page.insert_text((35, 190), "Net Weight", fontsize=18)
        page.insert_text((35, 220), "450 g", fontsize=24)
        page.insert_text((220, 210), "Net Weight: 450 g", fontsize=20)
        page.insert_text((385, 50), "Serving Size: 50 g", fontsize=15)
        page.insert_text((385, 85), "Servings Per Pack: 9", fontsize=15)
        page.insert_text((385, 120), "8 g", fontsize=15)
        page.insert_text((30, 260), "Barcode pending", fontsize=15)
        image = page.get_pixmap(matrix=pymupdf.Matrix(2, 2))
        with pymupdf.open() as flattened:
            page = flattened.new_page(width=560, height=720)
            page.insert_image(pymupdf.Rect(0, 220, 560, 500), pixmap=image)
            data = flattened.tobytes()
    analysis = get_artwork(data, "flattened.pdf")
    assert analysis["pages"][0]["ocr_status"] == "extracted"
    weights = [item for item in analysis["elements"] if item["field"] == "net_weight"]
    assert sorted(item["text"] for item in weights) == ["450 g", "450 g"]
    assert all(400 < item["bbox"][1] < item["bbox"][3] < 460 for item in weights)
    slogan, = _find_evidence(analysis, "slogan", "A little sunshine in every bowl")
    assert 240 < slogan["bbox"][1] < slogan["bbox"][3] < 310
    assert {item["field"] for item in analysis["elements"]} >= {"serving_size", "serving_count", "barcode_placeholder"}
    assert not any(item["field"] == "barcode" for item in analysis["elements"])
    assert all(item["verification"] == "needs_review" for item in analysis["elements"])

    maps = compare_pages(data, data)
    reviewed = {"status": "ready", "decision": "accept", "required": True, "source": "Reviewer approval",
                "action": "replace"}
    change = dict(reviewed, id="R01", element="Marketing slogan", field="slogan", current=slogan["text"],
                  evidence=[slogan], target="Bring sunshine to your breakfast.")
    proof = _contract_check(change, analysis, maps, "interim")
    assert proof["state"] == "FAIL"
    assert proof["observed"] == slogan["text"]
    assert [item["bbox"] for item in proof["evidence"]] == [slogan["bbox"]]

    count, = _find_evidence(analysis, "serving_count")
    serving = dict(reviewed, id="R02", element="Servings per container", field="serving_count",
                   evidence=[count], target="9")
    assert _contract_check(serving, analysis, maps, "interim")["state"] == "PASS"

    placeholder, = _find_evidence(analysis, "barcode")
    barcode = dict(reviewed, id="R03", element="Barcode", field="barcode", action="remove",
                   evidence=[placeholder], target="")
    assert _contract_check(barcode, analysis, maps, "interim")["state"] == "NEEDS_REVIEW"
