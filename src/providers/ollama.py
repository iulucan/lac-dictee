import json

import requests

_OLLAMA_URL = "http://localhost:11434/api/chat"
_OLLAMA_MODEL = "mistral"


def available() -> bool:
    try:
        r = requests.get("http://localhost:11434/api/tags", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


def chat(system: str, user: str, max_tokens: int, *, schema=None) -> str:
    payload = {
        "model": _OLLAMA_MODEL,
        "stream": False,
        "options": {"num_predict": max_tokens, "temperature": 0},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    }
    if schema:
        payload["format"] = schema
    r = requests.post(_OLLAMA_URL, json=payload, timeout=120)
    r.raise_for_status()
    return r.json()["message"]["content"]


def explain(errors):
    """Explain up to ten differences. The model cannot edit the grade."""
    selected = [error for error in errors if error.type == "spelling"][:10]
    if not selected:
        return
    schema = {
        "type": "array",
        "items": {"type": "string"},
        "minItems": len(selected),
        "maxItems": len(selected),
    }
    pairs = [[e.wrong, e.correct] for e in selected]
    response = chat(
        "For each French [student, correct] pair, explain the correction in one short English sentence. Return a JSON array of strings in order.",
        json.dumps(pairs, ensure_ascii=False),
        512,
        schema=schema,
    )
    reasons = json.loads(response)
    if (
        not isinstance(reasons, list)
        or len(reasons) != len(selected)
        or not all(isinstance(s, str) and s.strip() for s in reasons)
    ):
        raise ValueError("Incomplete explanations.")
    for error, reason in zip(selected, reasons):
        error.explanation = "AI suggestion (verify): " + reason
