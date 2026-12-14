"""OCR entry points for the web app and legacy batch scripts."""

import io
import os

import fitz
import pytesseract
from PIL import Image, ImageFilter, ImageEnhance, ImageOps

from .providers import apple, claude, groq, paddle, ocria
from .providers.common import OCRResult
from .providers.huggingface import _infinity_parser_ocr
from .uploads import open_pdf, validate_upload


def preprocess_image(image: Image.Image) -> Image.Image:
    return _preprocess_image(image)


def _preprocess_image(image: Image.Image) -> Image.Image:
    image = image.convert("L")
    image = ImageOps.autocontrast(image, cutoff=2)
    image = image.filter(ImageFilter.SHARPEN)
    image = ImageEnhance.Contrast(image).enhance(1.8)
    return image


def _tesseract_ocr(image: Image.Image) -> OCRResult:
    """Last-resort Tesseract OCR."""
    try:
        data = pytesseract.image_to_data(
            image, lang="fra", timeout=20, output_type=pytesseract.Output.DICT
        )
    except pytesseract.TesseractNotFoundError:
        raise RuntimeError(
            "Tesseract is not installed. macOS: brew install tesseract tesseract-lang"
        )

    lines, confidences = {}, []
    layout = [data[k] for k in ("block_num", "par_num", "line_num") if k in data]
    for i, word in enumerate(data["text"]):
        word = word.strip()
        if word:
            line = tuple(column[i] for column in layout)
            lines.setdefault(line, []).append(word)
            conf = float(data["conf"][i])
            if conf >= 0:
                confidences.append(conf)

    text = "\n".join(" ".join(words) for words in lines.values())
    avg_conf = (sum(confidences) / len(confidences) / 100) if confidences else 0.0

    warning = (
        "Low OCR confidence — please review the extracted text carefully."
        if avg_conf < 0.5
        else ""
    )
    return OCRResult(text=text, confidence=avg_conf, warning=warning)


def _read_page(image, engine):
    if engine == "paddle":
        return paddle.recognize(image)
    if engine == "apple":
        return apple.recognize(image)
    result = _tesseract_ocr(preprocess_image(image))
    if not result.text:
        # Contrast enhancement can erase faint pen strokes on scanned pages.
        result = _tesseract_ocr(image.convert("L"))
        if result.text:
            result.warning = "Only the grayscale scan produced text. Check every line."
    return result


def local_ocr(raw, engine="local"):
    if not raw.startswith(b"%PDF"):
        with Image.open(io.BytesIO(raw)) as image:
            image.thumbnail((2500, 2500))
            return _read_page(ImageOps.exif_transpose(image), engine)

    results = []
    with open_pdf(raw) as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=150, colorspace=fitz.csGRAY)
            image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
            results.append(_read_page(image, engine))
    return OCRResult(
        "\n".join(r.text for r in results).strip(),
        sum(r.confidence for r in results) / len(results),
        "Review the scanned pages carefully."
        if any(r.warning for r in results)
        else "",
    )


def extract_text_from_image(file, provider="auto") -> OCRResult:
    """The web UI always supplies an explicit provider. Auto is for batch scripts."""
    raw = file.read() if hasattr(file, "read") else file
    validate_upload(raw)
    if provider in ("local", "apple", "paddle"):
        return local_ocr(raw, provider)
    engines = {
        "claude": claude.vision,
        "groq": groq.vision,
        "ocria": ocria.transcribe_upload,
    }
    if provider != "auto":
        return engines[provider](raw)
    for key, engine in [
        ("ANTHROPIC_API_KEY", claude.vision),
        ("GROQ_API_KEY", groq.vision),
        (None, _infinity_parser_ocr),
    ]:
        if key and not os.getenv(key):
            continue
        try:
            return engine(raw)
        except Exception:
            continue
    result = local_ocr(raw)
    result.warning = "Using Tesseract. Please check handwriting. " + result.warning
    return result
