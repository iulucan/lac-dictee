from unittest.mock import patch

import fitz
import pytest
from streamlit.testing.v1 import AppTest

from src.correction import correct_dictation
from src.ocr import extract_text_from_image
from src.uploads import validate_upload, MAX_BYTES


def test_local_comparison():
    result = correct_dictation(
        "L’eleve chante bien", "L'élève chante très bien.", "local"
    )
    assert result.score == 50
    assert result.errors_by_type == {"accent": 1, "missing_word": 1}
    assert correct_dictation("Le le chat", "Le chat", "local").errors_by_type == {
        "extra_word": 1
    }


def test_upload_limits():
    with pytest.raises(ValueError, match="10 MB"):
        validate_upload(b"x" * (MAX_BYTES + 1))
    with fitz.open() as doc:
        for _ in range(6):
            doc.new_page()
        with pytest.raises(ValueError, match="pages"):
            validate_upload(doc.tobytes())
    with fitz.open() as doc:
        doc.new_page(width=5000, height=5000)
        with pytest.raises(ValueError, match="dimensions"):
            validate_upload(doc.tobytes())


def test_local_ocr_pages():
    with fitz.open() as doc:
        for word in ["Bonjour", "Paris"]:
            page = doc.new_page(width=400, height=150)
            page.insert_text((40, 80), word, fontsize=32)
        with patch("src.ocr._infinity_parser_ocr") as remote:
            result = extract_text_from_image(doc.tobytes(), "local")
            remote.assert_not_called()
    assert result.text.split() == ["Bonjour", "Paris"]


def test_paid_limits():
    with patch(
        "src.correction.claude.chat",
        return_value='{"score":100,"total_words":1,"errors":[]}',
    ) as chat:
        with pytest.raises(ValueError):
            correct_dictation("mot " * 501, "mot", "claude")
        chat.assert_not_called()
        correct_dictation("mot", "mot", "claude")
        assert chat.call_args.args[-1] == 2048


def test_web_without_credentials(monkeypatch):
    monkeypatch.delenv("LACDICTEE_PRO", raising=False)
    with patch("src.correction._configured") as providers:
        app = AppTest.from_file("app.py", default_timeout=60).run()
        assert not app.exception
        app.text_area(key="correct_text_area").input("Les élèves sont ici.")
        app.text_area(key="ocr_text_area").input("Les eleves sont ici.")
        next(b for b in app.button if "Analyze" in b.label).click().run()
        assert not app.exception
        assert app.session_state["reports"][0].score == 75
        assert app.get("download_button")
        other = AppTest.from_file("app.py", default_timeout=60).run()
        assert not other.exception
        assert other.session_state["reports"] == []
        assert len(app.session_state["reports"]) == 1
        app.button(key="btn_new_dictee").click().run()
        assert not app.exception and not app.text_area(key="ocr_text_area").value
        providers.assert_not_called()


def test_ollama_preserves_score_and_accent_explanation():
    with patch(
        "src.providers.ollama.chat", return_value='["Check the ending."]'
    ) as chat:
        result = correct_dictation("Les eleves chante", "Les élèves chantent", "ollama")
        assert result.score == 33
        assert result.errors[0].type == "accent"
        assert "accent" in result.errors[0].explanation
        assert "Check the ending" in result.errors[1].explanation
        assert chat.call_args.args[2] == 512


def test_photo_requires_review_after_reading_and_editing():
    from types import SimpleNamespace
    from src.ocr import OCRResult

    upload = SimpleNamespace(file_id="photo", getvalue=lambda: b"%PDF")
    with (
        patch(
            "streamlit.file_uploader",
            side_effect=lambda *a, **kw: upload
            if kw["key"] == "student_upload"
            else None,
        ),
        patch("src.uploads.validate_upload", return_value=1),
        patch(
            "src.ocr.extract_text_from_image",
            return_value=OCRResult("Titre\nChar pignons sur FUe", 0.94),
        ),
    ):
        app = AppTest.from_file("app.py", default_timeout=60).run()
        app.text_area(key="correct_text_area").input("Il est petit, grand ou gros.")
        app.button(key="read_file").click().run()
        assert not app.exception
        assert any("share few words" in w.value for w in app.warning)

        def blocked():
            return next(b for b in app.button if "Analyze" in b.label).disabled

        assert blocked()
        app.checkbox(key="transcription_verified").check().run()
        assert not blocked()
        next(b for b in app.button if "Exclude first" in b.label).click().run()
        assert blocked()
        assert app.text_area(key="ocr_text_area").value == "Char pignons sur FUe"
        next(b for b in app.button if "Restore first" in b.label).click().run()
        assert app.text_area(key="ocr_text_area").value.startswith("Titre\n")
        app.checkbox(key="transcription_verified").check().run()
        assert not blocked()
        app.text_area(key="ocr_text_area").input("Il est petit grand ou gros").run()
        assert not app.exception and blocked()
        assert not app.warning
        assert app.session_state["reports"] == []


def test_upload_selection_is_explicit_and_result_requires_review():
    from types import SimpleNamespace
    from unittest.mock import patch
    from streamlit.testing.v1 import AppTest
    from src.providers.common import OCRResult

    upload = SimpleNamespace(file_id="test", getvalue=lambda: b"%PDF")
    with (
        patch(
            "streamlit.file_uploader",
            side_effect=lambda *a, **kw: upload
            if kw["key"] == "student_upload"
            else None,
        ),
        patch("src.uploads.validate_upload", return_value=1),
        patch(
            "src.ocr.extract_text_from_image",
            return_value=OCRResult("Il habite Paris", 0.0, "Review every line."),
        ) as read,
    ):
        app = AppTest.from_file("app.py", default_timeout=60).run()
        engine = next(r for r in app.radio if r.label == "Text recognition")
        assert engine.value == "PaddleOCR v6 · handwriting"
        engine.set_value("OCRia-1 · experimental").run()
        read.assert_not_called()
        assert any("public Hugging Face" in w.value for w in app.warning)
        app.text_area(key="correct_text_area").input("Private reference").run()
        app.button(key="read_file").click().run()
        assert not app.exception
        read.assert_called_once_with(b"%PDF", "ocria")
        assert app.text_area(key="ocr_text_area").value == "Il habite Paris"
        assert next(b for b in app.button if "Analyze" in b.label).disabled
        next(r for r in app.radio if r.label == "Text recognition").set_value(
            "PaddleOCR v6 · handwriting"
        ).run()
        assert app.text_area(key="ocr_text_area").value == ""
