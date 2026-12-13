"""Optional legacy providers for batch processing."""

import io
import os
import tempfile

from PIL import Image, ImageOps
from .common import OCRResult

_OCR_SPACE = "infly/infinity-parser"
_HF_MODEL = "Infinity-Parser-7B"
_HF_SPACE = "huggingface-projects/gemma-2-9b-it"


def _gemma_chat(prompt: str, max_tokens: int = 2048) -> str:
    from gradio_client import Client

    client = Client(_HF_SPACE, verbose=False)
    result = client.predict(
        message=prompt,
        max_new_tokens=max_tokens,
        temperature=0.1,
        api_name="/generate",
    )
    return result if isinstance(result, str) else str(result)


def _infinity_parser_ocr(raw_bytes: bytes) -> OCRResult:
    """Use Infinity-Parser-7B via HuggingFace Space (free, no API key needed)."""
    from gradio_client import Client, handle_file

    suffix = ".pdf" if raw_bytes.startswith(b"%PDF") else ".png"

    # If image, convert to PNG for the Space
    if not raw_bytes.startswith(b"%PDF"):
        image = Image.open(io.BytesIO(raw_bytes))
        image = ImageOps.exif_transpose(image)
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        raw_bytes = buf.getvalue()

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(raw_bytes)
        tmp_path = tmp.name

    try:
        client = Client(_OCR_SPACE, verbose=False)
        result = client.predict(
            doc_path=handle_file(tmp_path),
            prompt="Please convert the document into Markdown format.",
            model_id=_HF_MODEL,
            api_name="/doc_parser",
        )
        text = result[1].strip()
        # Strip markdown code fences if present
        lines = text.splitlines()
        lines = [line for line in lines if not line.strip().startswith("```")]
        text = "\n".join(lines).strip()
    finally:
        os.unlink(tmp_path)

    if not text:
        raise ValueError("Infinity-Parser returned empty result.")

    illegible_count = text.count("[?]")
    word_count = max(len(text.split()), 1)
    confidence = max(0.0, 1.0 - illegible_count / word_count)

    return OCRResult(text=text, confidence=confidence, warning="")
