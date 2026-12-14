"""
LacDictée — AI-powered French dictation correction for teachers.
Run: streamlit run app.py
"""

import streamlit as st
from dotenv import load_dotenv
from pathlib import Path
from contextlib import nullcontext
import os
import json
from datetime import datetime
from dataclasses import asdict
from src.uploads import processing_lock, check_size, check_text, validate_upload, open_pdf
from src.ocr import extract_text_from_image
from src.local import weak_overlap
from src.demo import show_demo
from src.providers import apple
from src.correction import correct_dictation, reconstruct_reference
from src.pdf_export import generate_pdf
from src.storage import CorrectionRecord
from src.annotation import generate_annotated_html, generate_annotated_image, overlay_annotations_on_image

load_dotenv()
_SAMPLES_DIR = Path(__file__).parent / "data" / "samples"

def _load_library() -> list[dict]:
    idx = _SAMPLES_DIR / "index.json"
    return json.loads(idx.read_text(encoding="utf-8")) if idx.exists() else []

TYPE_LABELS = {
    "spelling":     ("🔴", "Spelling"),
    "grammar":      ("🟠", "Grammar"),
    "accent":       ("🟡", "Accent"),
    "missing_word": ("🔵", "Missing word"),
    "extra_word":   ("⚪", "Extra word"),
}


def _extract_reference_text(file) -> tuple[str, str]:
    raw = file.getvalue()
    check_size(raw)
    if file.name.lower().endswith(".txt"):
        if len(raw) > 16000:
            raise ValueError("Text file too long.")
        text, source = raw.decode("utf-8-sig").strip(), "txt"
    else:
        with open_pdf(raw) as doc:
            pages = [page.get_text().strip() for page in doc]
        if all(pages):
            text, source = "\n".join(pages), "text"
        else:
            text, source = extract_text_from_image(raw, "local").text, "ocr"
    check_text(text)
    return text, source


def _clear_review():
    st.session_state.pop("transcription_verified", None)
    st.session_state.pop("_read_warning", None)


def _remove_heading():
    first, _, body = st.session_state["ocr_text_area"].partition("\n")
    st.session_state["_heading"] = first
    st.session_state["ocr_text_area"] = body
    _clear_review()


def _restore_heading():
    heading = st.session_state.pop("_heading")
    st.session_state["ocr_text_area"] = heading + "\n" + st.session_state["ocr_text_area"]
    _clear_review()


def _reset():
    _clear_review()
    for key in ("history_id", "history_rec", "view_mode", "ocr_text_area",
                "correct_text_area", "_ocr_file_id", "_heading", "_ref_id", "student_upload",
                "ref_upload", "student_name", "exercise_name", "_pending_reference"):
        st.session_state.pop(key, None)


def _score_color(score: int) -> str:
    if score >= 80:
        return "#10b981"
    if score >= 60:
        return "#f59e0b"
    return "#ef4444"


def _render_report(correction, student_name: str, correct_text: str,
                   student_text: str = "", uploaded_file=None):
    """Render a full correction report (used for both live and history view)."""
    sc = _score_color(correction.score)
    emoji = "🏆" if correction.score >= 80 else "📈" if correction.score >= 60 else "📚"

    st.markdown(f"""
    <div style="
        background:white;border-radius:16px;padding:1.5rem 2rem;
        box-shadow:0 2px 12px rgba(0,0,0,0.08);border-left:6px solid {sc};
        margin:0.5rem 0 1.5rem;display:flex;align-items:center;gap:2.5rem;flex-wrap:wrap
    ">
        <div style="text-align:center;min-width:90px">
            <div style="font-size:4rem;font-weight:900;color:{sc};line-height:1.1">{correction.score}</div>
            <div style="font-size:0.95rem;color:#6b7280;font-weight:600">/ 100 &nbsp;{emoji}</div>
        </div>
        <div style="display:flex;gap:2.5rem;flex-wrap:wrap;align-items:center">
            <div>
                <div style="font-size:1.75rem;font-weight:700;color:#1f2937">{correction.error_count}</div>
                <div style="color:#6b7280;font-size:0.78rem;text-transform:uppercase;letter-spacing:.06em">Errors</div>
            </div>
            <div>
                <div style="font-size:1.75rem;font-weight:700;color:#1f2937">{correction.total_words}</div>
                <div style="color:#6b7280;font-size:0.78rem;text-transform:uppercase;letter-spacing:.06em">Words</div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    if correction.error_count == 0:
        st.success("🎉 Perfect dictation! No errors found.")
    else:
        st.subheader("Error breakdown")
        by_type = correction.errors_by_type
        n_cols = min(len(by_type), 2) if by_type else 1
        cols = st.columns(n_cols)
        for i, (etype, count) in enumerate(by_type.items()):
            icon, label = TYPE_LABELS.get(etype, ("⚫", etype))
            cols[i % n_cols].metric(f"{icon} {label}", count)

        st.subheader("Annotated correction")
        tab_text, tab_image, tab_overlay = st.tabs(
            ["📝 Annotated text", "🖼️ Annotated image", "✍️ Original + overlay"]
        )
        with tab_text:
            st.caption("Wrong words struck through in red · correct form shown in green")
            st.markdown(generate_annotated_html(student_text, correction), unsafe_allow_html=True)

        with tab_image:
            st.caption("Teacher red-pen style — download to share with the student")
            ann_img = generate_annotated_image(student_text, correction)
            st.image(ann_img, use_container_width=True)
            st.download_button(
                "⬇️ Download annotated image", data=ann_img,
                file_name=f"lacdictee_annotated_{student_name or 'student'}.png",
                mime="image/png", use_container_width=True, key="dl_ann_img",
            )

        with tab_overlay:
            st.caption("Errors marked directly on the original handwritten image")
            if uploaded_file is not None:
                uploaded_file.seek(0)
                raw = uploaded_file.read()
                try:
                    with processing_lock:
                        overlay_img = overlay_annotations_on_image(raw, student_text, correction)
                    st.image(overlay_img, use_container_width=True)
                    st.download_button(
                        "⬇️ Download marked paper", data=overlay_img,
                        file_name=f"lacdictee_marked_{student_name or 'student'}.png",
                        mime="image/png", use_container_width=True, key="dl_overlay",
                    )
                except Exception as e:
                    st.warning(f"Could not generate overlay: {e}")
            else:
                st.info("Upload a photo or PDF to see the overlay on the original image.")

        st.subheader("Errors")
        for err in correction.errors:
            icon, label = TYPE_LABELS.get(err.type, ("⚫", err.type))
            with st.expander(f"{icon} **{err.wrong}** → `{err.correct}` ({label})"):
                st.write(err.explanation)

    st.divider()
    pdf_bytes = generate_pdf(correction, student_name, correct_text)
    fname = f"lacdictee_{student_name or 'report'}_{__import__('datetime').date.today()}.pdf"

    col_pdf, col_new = st.columns(2)
    with col_pdf:
        st.download_button(
            "⬇️ Download PDF Report", data=pdf_bytes,
            file_name=fname, mime="application/pdf", use_container_width=True,
        )
    with col_new:
        st.button("✏️ New Dictée", use_container_width=True, type="secondary",
                  key="btn_new_dictee", on_click=_reset)


# ══════════════════════════════════════════════════════════════════════════════
# PAGE CONFIG + CSS
# ══════════════════════════════════════════════════════════════════════════════
st.set_page_config(page_title="LacDictée", page_icon="🇫🇷", layout="wide")

st.markdown("""
<style>
/* ── Base ─────────────────────────────────────────── */
.stApp { background: #f0f4f8; }
.block-container { padding-top: 1.5rem; }

/* ── Sidebar ──────────────────────────────────────── */
[data-testid="stSidebar"] {
    background: white;
    border-right: 1px solid #e2e8f0;
}

/* ── Step header badges ───────────────────────────── */
.step-header {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    margin: 1.5rem 0 0.6rem;
}
.step-badge {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 36px; height: 36px;
    border-radius: 50%;
    font-weight: 800;
    font-size: 1.05rem;
    color: white;
    flex-shrink: 0;
    box-shadow: 0 2px 8px rgba(0,0,0,0.18);
}
.step-title {
    font-size: 1.15rem;
    font-weight: 700;
    color: #1e293b;
    margin: 0;
}

/* ── Metric cards ─────────────────────────────────── */
[data-testid="stMetric"] {
    background: white;
    border-radius: 12px;
    padding: 0.75rem 1rem;
    border: 1px solid #e2e8f0;
    box-shadow: 0 1px 3px rgba(0,0,0,0.05);
}

/* ── Primary "Analyze" button ─────────────────────── */
.stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #2563eb 0%, #1d4ed8 100%);
    border: none;
    border-radius: 12px;
    font-weight: 700;
    font-size: 1.1rem;
    letter-spacing: 0.03em;
    min-height: 54px;
    box-shadow: 0 4px 14px rgba(37,99,235,0.35);
    transition: transform .15s, box-shadow .15s;
}
.stButton > button[kind="primary"]:hover:not(:disabled) {
    transform: translateY(-2px);
    box-shadow: 0 6px 20px rgba(37,99,235,0.45);
}
.stButton > button[kind="primary"]:disabled {
    background: #94a3b8;
    box-shadow: none;
}

/* ── Tabs ─────────────────────────────────────────── */
.stTabs [data-baseweb="tab-list"] { gap: 0.5rem; }
.stTabs [data-baseweb="tab"] { border-radius: 8px 8px 0 0; }

/* ── Success / info / warning ─────────────────────── */
.stSuccess, .stInfo, .stWarning { border-radius: 10px; }

/* ── File uploader ────────────────────────────────── */
[data-testid="stFileUploader"] {
    background: white;
    border-radius: 12px;
    border: 1px solid #e2e8f0;
    padding: 0.5rem;
}

/* ── Text areas ───────────────────────────────────── */
.stTextArea textarea {
    border-radius: 10px;
    border-color: #e2e8f0;
    font-size: 0.95rem;
}

/* ── Mobile ───────────────────────────────────────── */
@media (max-width: 768px) {
    [data-testid="column"] {
        width: 100% !important;
        flex: 1 1 100% !important;
        min-width: 100% !important;
    }
    .stButton > button { min-height: 48px; font-size: 16px !important; }
    .block-container { padding: 1rem 1rem 2rem !important; }
    [data-testid="stFileUploader"] section { min-height: 80px; }
}
</style>
""", unsafe_allow_html=True)


# ── Sidebar ────────────────────────────────────────────────────────────────────
with st.sidebar:
    st.image("docs/logo/LacDicteeLogo.png", use_container_width=True)
    st.divider()
    st.title("📋 History")
    st.caption("Last 20 corrections in this session")
    records = st.session_state.setdefault("reports", [])
    if not records:
        st.info("No corrections saved yet.")
    else:
        for rec in records:
            label = rec.student_name or "Unknown"
            ex = f" · {rec.exercise_name}" if rec.exercise_name else ""
            dt = rec.created_at[:19].replace("T", "  ")
            badge = "🟢" if rec.score >= 80 else "🟡" if rec.score >= 60 else "🔴"
            is_active = st.session_state.get("history_id") == rec.id
            if st.button(
                f"{badge} {label}{ex} — {rec.score}/100\n{dt}",
                key=f"rec_{rec.id}",
                use_container_width=True,
                type="primary" if is_active else "secondary",
            ):
                st.session_state["history_id"] = rec.id
                st.session_state["history_rec"] = rec
                st.session_state["view_mode"] = "history"
                st.rerun()

    if st.session_state.get("view_mode") == "history":
        st.divider()
        if st.button("✏️ New correction", use_container_width=True):
            st.session_state["view_mode"] = "correct"
            st.session_state.pop("history_id", None)
            st.session_state.pop("history_rec", None)
            st.rerun()

    st.divider()
    with st.expander("📖 Quick Load"):
        st.caption("Load a built-in exercise instantly.")
        library = _load_library()
        for ex in library[:4]:
            if st.button(
                f"{ex['level']} · {ex['title']}",
                key=f"sample_{ex['id']}",
                use_container_width=True,
            ):
                txt_path = _SAMPLES_DIR / ex["file"]
                if txt_path.exists():
                    st.session_state["correct_text_area"] = txt_path.read_text(encoding="utf-8").strip()
                    st.session_state["exercise_name"] = ex["title"]
                    st.rerun()
        st.page_link("pages/library.py", label="Browse all exercises →", use_container_width=True)

    st.divider()
    st.page_link("pages/analytics.py", label="📊 Class Analytics", use_container_width=True)
    st.page_link("pages/library.py", label="📚 Dictation Library", use_container_width=True)


# ── Page header ────────────────────────────────────────────────────────────────
st.markdown("""
<div style="display:flex;align-items:center;gap:0.75rem;margin-bottom:0.1rem">
    <span style="font-size:2.2rem">🇫🇷</span>
    <h1 style="margin:0;font-size:2rem;font-weight:800;color:#1e293b;line-height:1.2">LacDictée</h1>
</div>
<p style="color:#64748b;margin:0 0 0.75rem;font-size:1rem">
    AI-powered French dictation correction for teachers
</p>
""", unsafe_allow_html=True)
st.divider()


# ══════════════════════════════════════════════════════════════════════════════
# HISTORY VIEW
# ══════════════════════════════════════════════════════════════════════════════
if st.session_state.get("view_mode") == "history":
    rec = st.session_state.get("history_rec")
    if rec:
        st.subheader(f"📄 {rec.student_name or 'Unknown'}  ·  {rec.created_at[:19].replace('T', '  ')}")
        st.caption("Loaded from history — no recomputation")
        correction = rec.to_correction_result()
        _render_report(correction, rec.student_name, rec.correct_text, rec.student_text)
    st.stop()


# ══════════════════════════════════════════════════════════════════════════════
# NORMAL CORRECTION WORKFLOW
# ══════════════════════════════════════════════════════════════════════════════

open_demo = st.button("Try a demo · Photo or PDF", key="try_demo", use_container_width=True)
if open_demo or (st.query_params.get("demo") == "1" and not st.session_state.get("_demo_opened")):
    st.session_state["_demo_opened"] = True
    show_demo()

modes = {"Free · Local comparison": "local"}
if os.getenv("LACDICTEE_OLLAMA") == "1":
    modes["Free · Local AI (Ollama)"] = "ollama"
if os.getenv("LACDICTEE_PRO") == "1":
    if os.getenv("ANTHROPIC_API_KEY"):
        modes["Pro · Claude Vision"] = "claude"
    if os.getenv("GROQ_API_KEY"):
        modes["Pro · Groq Vision"] = "groq"

provider = modes[st.radio("Correction mode", list(modes), horizontal=True)]
vision = provider in ("groq", "claude")
if vision:
    st.warning(f"Reading sends the student's file to {provider.title()}. Analysis sends both texts. "
               "Use only authorized material. API charges may apply.")
else:
    st.caption("Choose a text recognition engine below after uploading a file. Review handwriting before scoring. "
               "Local comparison ignores punctuation and checks spelling, accents and word order.")

if provider == "ollama":
    st.caption("Mistral suggests explanations for up to 10 spelling differences. Verify suggestions before sharing.")

if "_pending_reference" in st.session_state:
    st.session_state["correct_text_area"] = st.session_state.pop("_pending_reference")

# ── Student + Exercise names ───────────────────────────────────────────────────
col_name, col_ex = st.columns(2)
with col_name:
    student_name = st.text_input(
        "Student name (optional)",
        placeholder="e.g. Marie Dupont",
        key="student_name",
    )
with col_ex:
    exercise_name = st.text_input(
        "Exercise name (optional)",
        placeholder="e.g. Les Champignons",
        key="exercise_name",
    )

# ══════════════════════════════════════════════════════════════════════════════
# STEP 1 — Reference text
# ══════════════════════════════════════════════════════════════════════════════
st.markdown("""
<div class="step-header">
    <span class="step-badge" style="background:#2563eb">1</span>
    <span class="step-title">Enter the correct dictation text</span>
</div>
""", unsafe_allow_html=True)

if "correct_text_area" not in st.session_state:
    st.session_state["correct_text_area"] = ""

tab_upload, tab_type = st.tabs(["📄 Upload PDF or TXT", "✏️ Type / paste"])

with tab_upload:
    ref_upload = st.file_uploader(
        "Upload the original dictation text", type=["pdf", "txt"], key="ref_upload",
    )
    if ref_upload and ref_upload.file_id != st.session_state.get("_ref_id"):
        try:
            with st.spinner("Extracting text…"):
                extracted, source = _extract_reference_text(ref_upload)
            if not extracted:
                raise ValueError("Empty reference.")
        except Exception:
            st.error("Cannot read this reference. Remove it and paste the text, or use a smaller UTF-8 TXT or PDF (up to 5 pages).")
            st.stop()
        st.session_state["_ref_id"] = ref_upload.file_id
        if extracted:
            st.session_state["correct_text_area"] = extracted
            if source == "ocr":
                st.warning(
                    f"⚠️ Scanned PDF — OCR used ({len(extracted.split())} words). "
                    "Review in the 'Type / paste' tab before running."
                )
            else:
                st.success(f"✅ {len(extracted.split())} words extracted — ready to correct")

with tab_type:
    st.caption("Use the 📖 Quick Load in the sidebar, or browse the full 📚 Dictation Library ←")

correct_text = st.text_area(
    "Reference text (what the student should have written):",
    height=130,
    placeholder="Le chat mange une souris dans le jardin.",
    key="correct_text_area",
)

# ══════════════════════════════════════════════════════════════════════════════
# STEP 2 — Upload student photo
# ══════════════════════════════════════════════════════════════════════════════
st.markdown("""
<div class="step-header">
    <span class="step-badge" style="background:#7c3aed">2</span>
    <span class="step-title">Upload or paste the student's dictation</span>
</div>
""", unsafe_allow_html=True)

uploaded_file = st.file_uploader(
    "Take a photo or upload a scanned PDF of the student's handwritten dictation",
    type=["jpg", "jpeg", "png", "pdf"],
    key="student_upload",
    help="Up to 10 MB, 16 MP or 5 PDF pages. Groq and OCRia-1 accept one page.",
)

engine = provider if vision else "local"
if uploaded_file and not vision:
    options = {"PaddleOCR v6 · handwriting": "paddle", "Tesseract": "local", "OCRia-1 · experimental": "ocria"}
    if apple.available():
        options["Apple Vision (on this Mac)"] = "apple"
    engine = options[st.radio("Text recognition", list(options), horizontal=True)]
if engine == "ocria":
    st.warning(
        "Read dictation sends this uploaded document to the public Hugging Face service "
        "hugging-apps/ocria-1. Use only documents you are authorized to share. "
        "Your reference text and typed edits are not sent. "
        "One page only; the service may be busy. OCRia-1 can change spelling or add formatting: "
        "review the result before grading."
    )
file_id = (uploaded_file.file_id, provider, engine) if uploaded_file else None
if st.session_state.get("_ocr_file_id") != file_id:
    _clear_review()
    st.session_state.pop("_heading", None)
    st.session_state["_ocr_file_id"] = file_id
    st.session_state["ocr_text_area"] = ""

if uploaded_file:
    try:
        raw = uploaded_file.getvalue()
        pages = validate_upload(raw)
        if engine in ("groq", "ocria") and pages > 1:
            st.error("This engine accepts one PDF page. Split the PDF or select local OCR.")
            st.stop()
        if not raw.startswith(b"%PDF"):
            st.image(raw, caption="Uploaded dictation", use_container_width=True)
    except Exception:
        st.error("Use a valid JPG, PNG or unlocked PDF up to 10 MB, 16 MP or 5 pages.")
        st.stop()
    if st.button("Read dictation", key="read_file"):
        _clear_review()
        try:
            with st.spinner("Reading dictation…"), (nullcontext() if engine in ("ocria", "groq", "claude") else processing_lock):
                result = extract_text_from_image(raw, engine)
            check_text(result.text)
            st.session_state.pop("_heading", None)
            st.session_state["ocr_text_area"] = result.text
            st.session_state["_read_warning"] = result.warning
            if not result.text.strip():
                st.warning("No text detected. Paste the student's text below.")
        except Exception:
            st.warning("Could not read this file. Try another engine, crop the photo or paste the text below.")

st.caption("Check the transcription against the original. Keep the student's mistakes. "
           "Limit per text: 500 words, 4000 characters and 100 lines.")
if uploaded_file and st.session_state.get("_read_warning"):
    st.warning(st.session_state["_read_warning"])
if uploaded_file:
    if "_heading" in st.session_state:
        st.button("Restore first line", on_click=_restore_heading)
    elif "\n" in st.session_state.get("ocr_text_area", "").strip():
        st.button("Exclude first line (title)", on_click=_remove_heading)
ocr_text = st.text_area("Student text:", height=180, key="ocr_text_area", on_change=_clear_review)
try:
    check_text(correct_text)
    check_text(ocr_text)
except ValueError as exc:
    st.error(str(exc))
    st.stop()

verified = True
if uploaded_file and ocr_text.strip():
    if weak_overlap(ocr_text, correct_text):
        st.warning("The transcription and reference share few words in order. Check the exercise, "
                   "remove any title outside the dictation and fix misread words before grading. "
                   "If necessary, replace the transcription manually.")
    verified = st.checkbox(
        "I checked the text against the original and kept the student's mistakes.",
        key="transcription_verified",
    )

if verified and provider != "local" and ocr_text.strip() and not correct_text.strip():
    st.warning("AI can guess a reference but may hide real mistakes.")
    if st.button("Generate reference from student text"):
        try:
            guess = reconstruct_reference(ocr_text, provider)
            check_text(guess)
            st.session_state["_pending_reference"] = guess
            st.rerun()
        except Exception:
            st.warning("Reference unavailable. Paste the original text instead.")

st.divider()
run_disabled = not (verified and ocr_text.strip() and correct_text.strip())
if st.button("✅  Analyze Dictation", disabled=run_disabled,
             use_container_width=True, type="primary"):
    with st.spinner("Comparing texts…"):
        try:
            correction = correct_dictation(ocr_text, correct_text, provider)
        except Exception:
            st.warning("Analysis unavailable. Using local comparison.")
            try:
                correction = correct_dictation(ocr_text, correct_text, "local")
            except ValueError as exc:
                st.error(str(exc))
                st.stop()

    records.insert(0, CorrectionRecord(
        id=records[0].id + 1 if records else 1, student_name=student_name,
        exercise_name=exercise_name, correct_text=correct_text, student_text=ocr_text,
        score=correction.score, error_count=correction.error_count,
        total_words=correction.total_words,
        errors_json=json.dumps([asdict(e) for e in correction.errors]),
        created_at=datetime.now().isoformat(timespec="seconds"),
    ))
    del records[20:]

    st.markdown("""
    <div class="step-header">
        <span class="step-badge" style="background:#10b981">3</span>
        <span class="step-title">Error Report</span>
    </div>
    """, unsafe_allow_html=True)
    _render_report(correction, student_name, correct_text, ocr_text, uploaded_file)
