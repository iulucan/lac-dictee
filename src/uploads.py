"""Validate uploads before decoding, displaying or sending them to a provider."""

import io
from threading import RLock
from contextlib import contextmanager

import fitz
from PIL import Image

# Bound simultaneous image processing and keep PyMuPDF calls serialized.
processing_lock = RLock()

MAX_BYTES = 10 * 1024**2
MAX_PAGES = 5
MAX_PIXELS = 16_000_000
MAX_CHARS = 4000
MAX_WORDS = 500


def check_size(raw):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("Choose a non-empty file up to 10 MB.")


def check_text(text):
    if (
        len(text) > MAX_CHARS
        or len(text.split()) > MAX_WORDS
        or len(text.splitlines()) > 100
    ):
        raise ValueError("Use up to 500 words, 4000 characters and 100 lines per text.")


@contextmanager
def open_pdf(raw):
    check_size(raw)
    with processing_lock, fitz.open(stream=raw, filetype="pdf") as doc:
        if doc.needs_pass or not 1 <= len(doc) <= MAX_PAGES:
            raise ValueError("Use an unlocked PDF with 1–5 pages.")
        for page in doc:
            rect = page.rect
            if (
                rect.is_empty
                or max(rect.width, rect.height) > 2000
                or rect.get_area() > 1_500_000
            ):
                raise ValueError("PDF page dimensions are too large.")
        yield doc


def validate_upload(raw):
    check_size(raw)
    if raw.startswith(b"%PDF"):
        with open_pdf(raw) as doc:
            return len(doc)
    with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG"]) as image:
        if image.width * image.height > MAX_PIXELS or max(image.size) > 8192:
            raise ValueError(
                "Resize the photo to 16 megapixels or less and at most 8192 px per side."
            )
        image.verify()
    return 1
