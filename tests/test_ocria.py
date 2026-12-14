"""The public OCRia demo must never send arbitrary uploads or edited text."""

from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image

from src.providers import ocria


@pytest.mark.parametrize("sample", list(ocria.FILES))
def test_only_bundled_samples_are_uploaded(monkeypatch, sample):
    uploaded = []

    def upload(path):
        uploaded.append(Path(path))
        with Image.open(path) as image:
            assert image.format == "PNG"
            assert not image.getexif()
        return "uploaded-demo"

    client = Mock()
    client.submit.return_value.result.return_value = [
        "formatted",
        "raw student errors",
        1,
    ]
    factory = Mock(return_value=client)
    monkeypatch.setattr(ocria, "Client", factory)
    monkeypatch.setattr(ocria, "handle_file", upload)
    assert ocria.transcribe_sample(sample) == "raw student errors"
    factory.assert_called_once_with(
        ocria.SPACE, verbose=False, download_files=False, httpx_kwargs={"timeout": 30}
    )
    client.submit.assert_called_once_with("uploaded-demo", 512, api_name="/transcribe")
    assert not uploaded[0].exists()


def test_unknown_sample_never_contacts_service(monkeypatch):
    factory = Mock()
    monkeypatch.setattr(ocria, "Client", factory)
    with pytest.raises(KeyError):
        ocria.transcribe_sample("/private/document.pdf")
    factory.assert_not_called()


def test_timeout_cancels_job_and_cleans_file(monkeypatch):
    client = Mock()
    client.submit.return_value.result.side_effect = TimeoutError
    paths = []
    monkeypatch.setattr(ocria, "Client", Mock(return_value=client))
    monkeypatch.setattr(ocria, "handle_file", lambda path: paths.append(Path(path)))
    with pytest.raises(TimeoutError):
        ocria.transcribe_sample("Photo (JPG)")
    client.submit.return_value.cancel.assert_called_once()
    assert not paths[0].exists()


def test_multipage_upload_rejected_before_network(monkeypatch):
    import fitz
    from src.ocr import extract_text_from_image

    factory = Mock()
    monkeypatch.setattr(ocria, "Client", factory)
    with fitz.open() as doc:
        doc.new_page()
        doc.new_page()
        with pytest.raises(ValueError, match="one PDF page"):
            extract_text_from_image(doc.tobytes(), "ocria")
    factory.assert_not_called()

