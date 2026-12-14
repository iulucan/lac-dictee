"""Remote OCRia-1 adapter restricted to the two approved demo documents."""

from pathlib import Path
import tempfile

from gradio_client import Client, handle_file
from PIL import Image
from src.uploads import open_pdf

SPACE = "hugging-apps/ocria-1"
FILES = {"Photo (JPG)": "photo.jpg", "Scan (PDF)": "scan.pdf"}


def transcribe_sample(sample):
    path = Path(__file__).resolve().parents[2] / "data/demo/quick" / FILES[sample]
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "page.png"
        if path.suffix == ".pdf":
            with open_pdf(path.read_bytes()) as doc:
                doc[0].get_pixmap(dpi=200).save(target)
        else:
            with Image.open(path) as image:
                image.convert("RGB").save(target)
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
    return result[1].strip()
