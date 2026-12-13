import base64
import os

from .common import OCRResult, _VISION_PROMPT, transcription, VISION_TOKENS

_GROQ_MODEL = "llama-3.3-70b-versatile"
_GROQ_VISION_MODEL = "meta-llama/llama-4-scout-17b-16e-instruct"


def chat(system: str, user: str, max_tokens: int = 2048) -> str:
    from groq import Groq

    client = Groq(timeout=45, max_retries=0, api_key=os.environ["GROQ_API_KEY"])
    response = client.chat.completions.create(
        model=_GROQ_MODEL,
        max_tokens=max_tokens,
        temperature=0.1,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
    )
    return _content(response)


def _content(response):
    choice = response.choices[0]
    if choice.finish_reason == "length":
        raise ValueError("Incomplete response.")
    return choice.message.content


def vision(raw_bytes: bytes) -> OCRResult:
    """Use Groq Vision (llama-4-scout) to transcribe handwritten French text."""
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY not set.")

    import io
    from PIL import Image, ImageOps
    from src.uploads import open_pdf

    if raw_bytes.startswith(b"%PDF"):
        with open_pdf(raw_bytes) as doc:
            if len(doc) != 1:
                raise ValueError("Groq Vision accepts one page.")
            image = Image.open(io.BytesIO(doc[0].get_pixmap(dpi=150).tobytes("png")))
    else:
        image = Image.open(io.BytesIO(raw_bytes))
    image.thumbnail((2000, 2000))
    buf = io.BytesIO()
    ImageOps.exif_transpose(image).convert("RGB").save(buf, format="JPEG", quality=88)
    image_bytes = buf.getvalue()
    media_type = "image/jpeg"

    b64 = base64.standard_b64encode(image_bytes).decode("utf-8")

    from groq import Groq

    client = Groq(timeout=45, max_retries=0, api_key=api_key)
    response = client.chat.completions.create(
        model=_GROQ_VISION_MODEL,
        max_tokens=VISION_TOKENS,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": _VISION_PROMPT
                        + "\n\nTranscribe this handwritten French dictation.",
                    },
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:{media_type};base64,{b64}"},
                    },
                ],
            }
        ],
    )
    return transcription(_content(response))
