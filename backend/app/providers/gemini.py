"""Optional help from Gemini, only with the grower's separate permission.

Gemini may only pick from fixed lists: what is visible in which photo, what is missing, and which one
of our own questions to ask next. There is no free text in the reply, so it has no way to hand a
grower a cause, a product or a dose.
"""
import base64
import json

import httpx

from ..config import settings
from ..vocab import FINDINGS, QUESTION_FIELDS

URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
VISIBLE = sorted(FINDINGS - {"photo_not_usable"})


class GeminiError(Exception):
    pass


def ready() -> bool:
    return settings.gemini_enabled and bool(settings.gemini_api_key)


def _ask(parts: list, schema: dict, timeout: float) -> dict:
    try:
        r = httpx.post(URL.format(settings.gemini_model), timeout=timeout,
                       headers={"x-goog-api-key": settings.gemini_api_key},
                       json={"contents": [{"role": "user", "parts": parts}], "generationConfig": {
                           "responseFormat": {"text": {"mimeType": "application/json", "schema": schema}}}})
        r.raise_for_status()
        reply = r.json()["candidates"][0]["content"]["parts"]
        return json.loads("".join(p.get("text", "") for p in reply if not p.get("thought")))
    except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as e:
        raise GeminiError(type(e).__name__) from e  # the message could hold the request, so leave it out


def check_reply(reply, photo_names: set[str], allowed: list[str]) -> dict:
    """Refuse the whole reply if any part of it is outside the lists or cites a photo we did not send."""
    if not isinstance(reply, dict) or set(reply) != {"observations", "missing", "question"}:
        raise GeminiError("unexpected_fields")
    seen, gaps, question = reply["observations"], reply["missing"], reply["question"]
    if not isinstance(seen, list) or not isinstance(gaps, list):
        raise GeminiError("unexpected_types")
    for o in seen:
        if not isinstance(o, dict) or set(o) != {"finding", "photo"} or o["finding"] not in VISIBLE \
                or o["photo"] not in photo_names:
            raise GeminiError("unsupported_observation")
    if any(g not in QUESTION_FIELDS for g in gaps) or question != "none" and question not in allowed:
        raise GeminiError("unsupported_question")
    return reply


def clarify(answers: dict, photos: list[tuple[str, bytes]], allowed: list[str]) -> dict:
    """`answers` must hold only fixed choices: no free text, place, date or ID is sent."""
    names = [f"{view}_{i + 1}" for i, (view, _) in enumerate(photos)]
    schema = {"type": "object", "required": ["observations", "missing", "question"], "properties": {
        "observations": {"type": "array", "maxItems": 8, "items": {
            "type": "object", "required": ["finding", "photo"], "properties": {
                "finding": {"type": "string", "enum": VISIBLE},
                "photo": {"type": "string", "enum": names or ["none"]}}}},
        "missing": {"type": "array", "items": {"type": "string", "enum": list(QUESTION_FIELDS)}},
        "question": {"type": "string", "enum": [*allowed, "none"]}}}
    parts = [{"text": "A chilli grower reported a crop problem. Report only what is clearly visible in the photos, "
                      "naming the photo. Leave out anything you are unsure of. Then pick the one question from the "
                      "list that would help a specialist most, or none. Do not guess a cause. Answers so far: "
                      + json.dumps(answers)}]
    for name, (_, data) in zip(names, photos, strict=True):
        parts += [{"text": f"Photo {name}:"},
                  {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(data).decode()}}]
    return check_reply(_ask(parts, schema, settings.gemini_timeout_s), set(names), allowed)


def transcribe(data: bytes, mime: str, language: str) -> str:
    name = {"gu": "Gujarati", "hi": "Hindi", "en": "English"}[language]
    schema = {"type": "object", "required": ["transcript"], "properties": {"transcript": {"type": "string"}}}
    reply = _ask([{"text": f"Write down exactly what is said in this {name} recording, in {name} script. Do not "
                           "translate, summarise or add anything. Return an empty string if nothing is audible."},
                  {"inlineData": {"mimeType": mime, "data": base64.b64encode(data).decode()}}], schema, 60)
    text = reply.get("transcript") if isinstance(reply, dict) else None
    if not isinstance(text, str) or len(text) > 2000:
        raise GeminiError("unexpected_transcript")
    return text.strip()
