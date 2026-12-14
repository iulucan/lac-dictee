"""Explicit OCRia-1 requests for validated single-page uploads and demo samples."""

import io
from pathlib import Path
import tempfile

from gradio_client import Client, handle_file
from PIL import Image, ImageOps
from src.uploads import open_pdf, validate_upload
from .common import OCRResult

SPACE = "hugging-apps/ocria-1"
FILES = {"Photo (JPG)": "photo.jpg", "Scan (PDF)": "scan.pdf"}


def transcribe_sample(sample):
    path = Path(__file__).resolve().parents[2] / "data/demo/quick" / FILES[sample]
    return transcribe_upload(path.read_bytes()).text


def transcribe_upload(raw):
    if validate_upload(raw) != 1:
        raise ValueError("OCRia-1 accepts one PDF page. Split the PDF first.")
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "page.png"
        if raw.startswith(b"%PDF"):
            with open_pdf(raw) as doc:
                doc[0].get_pixmap(dpi=200).save(target)
        else:
            with Image.open(io.BytesIO(raw)) as image:
                image = ImageOps.exif_transpose(image).convert("RGB")
                image.info.clear()
                image.thumbnail((2500, 2500))
                image.save(target)
        client = Client(
            SPACE, verbose=False, download_files=False, httpx_kwargs={"timeout": 30}
        )
        job = client.submit(handle_file(str(target)), 512, api_name="/transcribe")
        try:
            result = job.result(timeout=180)
        except TimeoutError:
            job.cancel()
            raise
    if (
        not isinstance(result, (list, tuple))
        or len(result) < 2
        or not isinstance(result[1], str)
        or not result[1].strip()
    ):
        raise ValueError("No transcription returned")
    return OCRResult(
        result[1].strip(),
        0.0,
        "Experimental OCRia-1 may correct student spelling, add Markdown or truncate text. "
        "Check every line against the original before grading.",
    )
