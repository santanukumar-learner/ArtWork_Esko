import json

import pymupdf as pdf

from artworkiq.beta import advise


def _proof():
    with pdf.open() as document:
        page = document.new_page(width=400, height=400)
        page.insert_text((15, 25), "Print mark")
        return document.tobytes()


def _finding(state="NEEDS_REVIEW", method="registered_pixel_diff"):
    return {"state": state, "evidence": [{"page": 1, "bbox": [8, 8, 72, 36], "method": method}]}


def test_beta_is_opt_in_and_adds_only_crop_advice(monkeypatch):
    monkeypatch.setenv("ARTWORKIQ_LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.delenv("ARTWORKIQ_BETA_MODEL", raising=False)
    calls = []

    def response(model, messages):
        calls.append(model)
        # The provider receives the measured image crop as its only user data.
        content = messages[1]["content"][0]
        assert content["image_url"]["url"].startswith("data:image/png;base64,")
        return json.dumps({"observation": "The crop shows the words Print mark.", "reason": "Visible dark letters."})

    monkeypatch.setattr("artworkiq.beta.completion", response)
    findings = [_finding("PASS"), _finding(), _finding(), _finding(), _finding(method="native_pdf")]
    advise(_proof(), findings)
    assert not calls

    monkeypatch.setenv("ARTWORKIQ_BETA_MODEL", "vision-model")
    advise(_proof(), findings)
    assert calls == ["vision-model", "vision-model"]
    assert findings[1]["ai_observation"]["advisory"] is True
    assert findings[1]["ai_observation"]["bbox"] == [8, 8, 72, 36]
    assert findings[1]["state"] == "NEEDS_REVIEW"
    assert all("ai_observation" not in findings[i] for i in (0, 3, 4))
