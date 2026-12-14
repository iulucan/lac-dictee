"""Self-contained sample viewer. Only fixed bundled documents can reach OCR."""

import io
import os
from pathlib import Path

import streamlit as st
from PIL import Image

from .local import compare
from .demo_quality import saved_apple_text, word_edits
from .ocr import extract_text_from_image
from .pdf_export import generate_pdf
from .providers import apple, ocria
from .uploads import open_pdf, processing_lock

DATA = Path(__file__).resolve().parents[1] / "data"
SAMPLES = {"Photo (JPG)": "photo.jpg", "Scan (PDF)": "scan.pdf"}
TRANSCRIPT = """Il est petit, grand ou gros.
Il est blanc, marron, verre, rouge, noire ou orange.
Il est très bon, mais il peu-etre dangerous.
Il peut habite à Paris.
C'est le champignon."""


def engines():
    options = {
        "PaddleOCR v6": "paddle",
        "OCRia-1 · experimental demo": "ocria",
        "Tesseract": "local",
    }
    if apple.available():
        options["Apple Vision"] = "apple"
    if os.getenv("LACDICTEE_DEMO_VISION") == "1":
        if os.getenv("ANTHROPIC_API_KEY"):
            options["Claude Vision"] = "claude"
        if os.getenv("GROQ_API_KEY"):
            options["Groq Vision"] = "groq"
    return options


def sample_bytes(sample):
    return (DATA / "demo" / "quick" / SAMPLES[sample]).read_bytes()


@st.cache_data(max_entries=2, show_spinner=False)
def preview(sample):
    raw = sample_bytes(sample)
    with processing_lock:
        if raw.startswith(b"%PDF"):
            with open_pdf(raw) as doc:
                raw = doc[0].get_pixmap(dpi=140).tobytes("png")
        with Image.open(io.BytesIO(raw)) as image:
            # Both approved pages have a large blank area below the writing.
            image.thumbnail((1400, 2100))
            crop = image.crop((0, 0, image.width, int(image.height * 0.42)))
            buf = io.BytesIO()
            crop.save(buf, format="JPEG", quality=93)
            return buf.getvalue()


@st.cache_data(max_entries=8, ttl=3600, show_spinner=False)
def read_sample(sample, engine):
    if engine not in engines().values():
        raise ValueError("Unavailable demo engine")
    if engine == "ocria":
        return ocria.transcribe_sample(sample)
    raw = sample_bytes(sample)
    if engine in ("claude", "groq"):
        result = extract_text_from_image(raw, engine)
    else:
        with processing_lock:
            result = extract_text_from_image(raw, engine)
    if not result.text.strip():
        raise ValueError("Empty transcription")
    return result.text


def _reading(label, text):
    st.markdown(f"**{label}**")
    st.text(text)
    lines = [line for line in text.splitlines() if line.strip()]
    # These two documents contain a heading and five lines of dictation.
    if len(lines) != 6:
        st.warning(
            "The page layout was not recognized. Check the title and all five lines before grading."
        )
        return
    edits, count = word_edits(" ".join(lines[1:]), TRANSCRIPT)
    message = f"{edits} word edits against the {count}-word manual transcription."
    if edits > count / 3:
        st.warning(
            message
            + " Too many differences for reliable grading. Check against the image."
        )
    else:
        st.caption(message)


def render_demo():
    sample = st.radio(
        "Choose a sample", list(SAMPLES), horizontal=True, key="demo_sample"
    )
    st.image(preview(sample), use_container_width=True)
    st.caption("Two views of the same page. The scan cuts off part of the second line.")
    with st.expander("Try OCR on this sample", expanded=True):
        st.caption(
            "The word count below measures how much the reading differs from the manual transcription. It ignores the title, capitalization and punctuation between words."
        )
        options = engines()
        name = st.selectbox("OCR engine", list(options), key="demo_engine")
        engine = options[name]
        if engine == "ocria":
            st.warning(
                "Read sample sends only this approved demo document to the third-party Hugging Face Space hugging-apps/ocria-1. Processing can take up to three minutes. The model may correct student mistakes. Review the raw output carefully."
            )
            st.caption(
                "This experimental service may be busy or require authentication. PaddleOCR remains available. This demo sends only the selected sample, never your uploaded files or edited text."
            )
        if engine in ("groq", "claude"):
            st.caption(
                f"Only the selected demo file goes to {name}. API charges may apply."
            )
        st.caption(
            "Results may be reused for one hour. Compare the raw reading against the handwriting."
        )
        if st.button("Read sample", key="demo_read"):
            st.session_state.pop("_demo_reading", None)
            try:
                with st.spinner("Reading sample…"):
                    st.session_state["_demo_reading"] = (
                        sample,
                        engine,
                        read_sample(sample, engine),
                    )
            except Exception:
                st.warning(
                    "Reading failed. Try another engine or use the prepared text below."
                )

        reading = st.session_state.get("_demo_reading")
        if reading and reading[:2] == (sample, engine):
            _reading(f"{name} · server result", reading[2])

        saved = saved_apple_text(SAMPLES[sample], sample_bytes(sample))
        if saved and st.checkbox(
            "Compare with a recorded Apple Vision result", key="demo_saved"
        ):
            _reading("Apple Vision · saved on a Mac on 14 Dec 2026", saved)
            st.caption(
                "This recorded result applies only to this sample. Apple Vision requires a Mac for new readings."
            )

    reference = (
        (DATA / "samples" / "A1_champignons.txt").read_text(encoding="utf-8").strip()
    )
    st.caption(
        "The editable example below was transcribed by hand from the photo. "
        "The title is excluded. Try changing “habite” to “habiter” to see the score update."
    )
    left, right = st.columns(2)
    text = left.text_area(
        "Example transcription", TRANSCRIPT, height=180, max_chars=4000, key="demo_text"
    )
    right.text_area(
        "Reference", reference, height=180, disabled=True, key="demo_reference"
    )
    try:
        result = compare(text, reference)
    except ValueError as exc:
        st.info(str(exc))
        return
    st.subheader(f"Example score · {result.score}/100")
    st.caption(
        f"{result.error_count} differences · {result.total_words} reference words · "
        "Local comparison only. No entry in class history."
    )
    if result.errors:
        st.table(
            [
                {
                    "Written": e.wrong or "—",
                    "Expected": e.correct or "—",
                    "Difference": e.type.replace("_", " "),
                }
                for e in result.errors
            ]
        )
    st.download_button(
        "Download example report",
        generate_pdf(result, "Demo", reference),
        file_name="lacdictee-demo.pdf",
        mime="application/pdf",
        key="demo_download",
        on_click="ignore",
    )


@st.dialog("Try LacDictée · Les champignons", width="large")
def show_demo():
    render_demo()
