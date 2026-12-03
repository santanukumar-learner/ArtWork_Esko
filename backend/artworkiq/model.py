"""Minimal OpenAI-compatible transport for configured text and image models."""

import os

import httpx


def configured_model(variable: str) -> str:
    base = os.getenv("ARTWORKIQ_LLM_BASE_URL", "").strip()
    return os.getenv(variable, "").strip() if base else ""


def completion(model: str, messages: list[dict]) -> str:
    endpoint = os.environ["ARTWORKIQ_LLM_BASE_URL"].strip().rstrip("/")
    if not endpoint.endswith("/chat/completions"):
        endpoint += "/chat/completions"
    headers = {"Content-Type": "application/json"}
    api_key = os.getenv("ARTWORKIQ_LLM_API_KEY", "").strip()
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    body = {"model": model, "response_format": {"type": "json_object"}, "messages": messages}
    try:
        response = httpx.post(endpoint, json=body, headers=headers, timeout=12)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise OSError("The model provider request failed.") from exc
    if len(response.content) > 1_000_000:
        raise ValueError("Model response exceeded the maximum size.")
    content = response.json()["choices"][0]["message"]["content"]
    if not isinstance(content, str):
        raise ValueError("Model response has no JSON text.")
    return content
