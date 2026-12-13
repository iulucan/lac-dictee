import base64
import os

from .common import OCRResult, _VISION_PROMPT, transcription, VISION_TOKENS


def chat(system, user, max_tokens):
    import anthropic

    client = anthropic.Anthropic(timeout=45, max_retries=0)
    msg = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    if msg.stop_reason == "max_tokens":
        raise ValueError("Incomplete response.")
    return msg.content[0].text


def vision(raw_bytes: bytes) -> OCRResult:
    """Use Claude Vision to transcribe handwritten French text (image or PDF)."""
    import anthropic

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY not set.")

    client = anthropic.Anthropic(api_key=api_key, timeout=45, max_retries=0)

    if raw_bytes.startswith(b"%PDF"):
        b64 = base64.standard_b64encode(raw_bytes).decode("utf-8")
        content = [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": b64,
                },
            },
            {
                "type": "text",
                "text": "Transcribe the handwritten French dictation in this document.",
            },
        ]
    else:
        if raw_bytes[:3] == b"\xff\xd8\xff":
            media_type = "image/jpeg"
        elif raw_bytes[:8] == b"\x89PNG\r\n\x1a\n":
            media_type = "image/png"
        else:
            media_type = "image/jpeg"

        b64 = base64.standard_b64encode(raw_bytes).decode("utf-8")
        content = [
            {
                "type": "image",
                "source": {"type": "base64", "media_type": media_type, "data": b64},
            },
            {"type": "text", "text": "Transcribe this handwritten French dictation."},
        ]

    message = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=VISION_TOKENS,
        system=_VISION_PROMPT,
        messages=[{"role": "user", "content": content}],
    )

    if message.stop_reason == "max_tokens":
        raise ValueError("Incomplete transcription.")
    return transcription(message.content[0].text)
