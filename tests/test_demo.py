import io
from unittest.mock import patch

import fitz
import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

from src import demo
from src.ocr import OCRResult


def test_only_two_sanitized_demo_assets():
    assert set(demo.SAMPLES.values()) == {"photo.jpg", "scan.pdf"}
    with pytest.raises(KeyError):
        demo.sample_bytes("../other.jpg")
    with Image.open(io.BytesIO(demo.sample_bytes("Photo (JPG)"))) as image:
        assert not image.getexif()
        assert image.height > image.width
    with fitz.open(stream=demo.sample_bytes("Scan (PDF)"), filetype="pdf") as doc:
        assert len(doc) == 1 and not doc.embfile_count()
        assert not any(v for k, v in doc.metadata.items() if k != "format")


def test_demo_link_keeps_classroom_data_separate():
    with patch("src.demo.extract_text_from_image") as ocr:
        app = AppTest.from_file("app.py", default_timeout=60)
        app.query_params["demo"] = "1"
        app.run()
        assert not app.exception
        assert app.text_area(key="demo_text").value == demo.TRANSCRIPT
        assert app.text_area(key="ocr_text_area").value == ""
        assert app.session_state["reports"] == []
        assert app.get("download_button")
        ocr.assert_not_called()


def test_sample_ocr_sends_only_selected_asset(monkeypatch, tmp_path):
    monkeypatch.setenv("GROQ_API_KEY", "mock")
    monkeypatch.delenv("LACDICTEE_DEMO_VISION", raising=False)
    assert "groq" not in demo.engines().values()
    monkeypatch.setenv("LACDICTEE_DEMO_VISION", "1")
    demo.read_sample.clear()
    with patch(
        "src.demo.extract_text_from_image", return_value=OCRResult("raw text", 0.5)
    ) as ocr:
        script = tmp_path / "demo_app.py"
        script.write_text("from src.demo import render_demo\nrender_demo()")
        app = AppTest.from_file(str(script), default_timeout=60).run()
        app.radio(key="demo_sample").set_value("Scan (PDF)").run()
        app.selectbox(key="demo_engine").select("Groq Vision").run()
        app.text_area(key="demo_text").input("Private edits").run()
        ocr.assert_not_called()
        app.button(key="demo_read").click().run()
        assert not app.exception
        ocr.assert_called_once_with(demo.sample_bytes("Scan (PDF)"), "groq")
        assert app.text_area(key="demo_text").value == "Private edits"
        assert app.text[0].value == "raw text"
        app.radio(key="demo_sample").set_value("Photo (JPG)").run()
        assert not app.text
        ocr.assert_called_once()
    demo.read_sample.clear()
