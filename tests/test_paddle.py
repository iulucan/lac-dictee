"""Offline regression checks on the approved documents and unrelated text."""

from io import BytesIO

from PIL import Image, ImageDraw, ImageFont
import pytest

from src.demo import SAMPLES, TRANSCRIPT, engines, sample_bytes
from src.demo_quality import word_edits
from src.ocr import extract_text_from_image


@pytest.mark.parametrize("sample", SAMPLES)
def test_real_handwriting_without_correcting_the_student(sample):
    assert next(iter(engines().values())) == "paddle"
    result = extract_text_from_image(sample_bytes(sample), "paddle")
    assert len(result.text.splitlines()) == 6, result.text
    body = result.text.partition("\n")[2]
    assert word_edits(body, TRANSCRIPT)[0] <= 9, result.text
    assert "habite à Paris" in body and "noire" in body


def test_recognizes_unrelated_input_and_blank_page():
    page = Image.new("RGB", (800, 240), "white")

    def read():
        buffer = BytesIO()
        page.save(buffer, format="PNG")
        return extract_text_from_image(buffer.getvalue(), "paddle").text

    assert read() == ""
    ImageDraw.Draw(page).text(
        (50, 66), "Bonjour Marie", font=ImageFont.load_default(size=64), fill="black"
    )
    assert "Bonjour" in read()
