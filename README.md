<p align="center">
  <img src="docs/logo/Logo_LacDictee_transparent.png" width="300" alt="LacDictée Logo"/>
</p>
<h1 align="center">LacDictée</h1>
<p align="center"><em>AI-powered French dictation correction for teachers</em></p>
<!-- maintained by iulucan -->
<p align="center">
  <a href="https://lacdictee.streamlit.app">
    <img src="https://img.shields.io/badge/🚀_Live_Demo-lacdictee.streamlit.app-ff4b4b?style=for-the-badge" alt="Live Demo"/>
  </a>
</p>
<p align="center">
  <a href="https://github.com/iulucan/lac-dictee/actions/workflows/ci.yml">
    <img src="https://github.com/iulucan/lac-dictee/actions/workflows/ci.yml/badge.svg" alt="CI"/>
  </a>
  <img src="https://img.shields.io/badge/python-3.11+-blue.svg" alt="Python"/>
  <img src="https://img.shields.io/badge/streamlit-1.44-red.svg" alt="Streamlit"/>
  <a href="https://github.com/iulucan/lac-dictee/wiki">
    <img src="https://img.shields.io/badge/docs-wiki-8b5cf6.svg" alt="Wiki"/>
  </a>
</p>

## The Problem

French dictation (*dictée*) is a core exercise in French language education. Teachers spend **3–5 hours per week** manually correcting handwritten dictations — checking spelling, grammar, accents, and punctuation word by word. For a class of 25 students, this is unsustainable.

LacDictée helps teachers review a transcription against a reference. Always check the transcription before grading.

---

## Try It Now

[Open the photo and PDF demo](https://lacdictee.streamlit.app/?demo=1) or select **Try a demo · Photo or PDF**. Edit the prepared transcription to compare it with the reference and download a sample report. The example score uses the edited text. Select **Try OCR on this sample** to run PaddleOCR v6 or Tesseract. A separate checkbox shows a recorded Apple Vision reading. **Read sample** runs a server engine or retrieves its cached result. Both readings are compared to the fixed manual transcription, preserving student mistakes. The word edit count ignores the title, case and punctuation between words. It counts insertions, deletions and substitutions. The demo warns above one edit per three words as a review heuristic. It skips counting when the expected heading and five lines cannot be identified by line count. Demo edits stay out of class history.

The demo works without credentials. To allow hosted OCR only for the two bundled samples, set `LACDICTEE_DEMO_VISION="1"` and a server-side provider key. Keep `LACDICTEE_PRO="0"` to leave hosted processing of uploads disabled. An explicit read sends only the selected bundled document. Successful readings are cached per file and engine for one hour. This cache does not enforce a spending limit.

### Web — no installation needed

Open **[lacdictee.streamlit.app](https://lacdictee.streamlit.app)** in any browser.

### Mobile — works on any smartphone

1. Open **[lacdictee.streamlit.app](https://lacdictee.streamlit.app)** on your phone
2. Tap the file uploader → your camera opens directly
3. Photograph the student's handwritten dictation
4. Select **Read dictation**, check the transcription and select **Analyze Dictation**

**Add to home screen (optional):**
- **iPhone:** Share → "Add to Home Screen"
- **Android:** Browser menu → "Add to Home Screen"

The app icon appears on your home screen and opens full-screen, just like a native app.

---

## How it works

Enter a reference or choose a library exercise. Paste the student's text or upload a file and click **Read dictation**. Review the transcription before analysis. The browser sends files to the Streamlit server even in local mode.

| Mode | Transcription | Grading |
|---|---|---|
| Free (default) | PaddleOCR v6 on the server | Word comparison, including accents and case. Ignores punctuation. |
| Free with local AI | PaddleOCR v6 on the server | Local comparison with Mistral explanations for the first 10 spelling differences (Ollama, 512 output tokens) |
| Pro preview | Claude or Groq Vision | Selected provider |

Web history and analytics use the last 20 reports in this Streamlit session. Download PDFs before closing or refreshing. Batch scripts retain their existing SQLite and automatic provider selection, which can send data to third parties including Hugging Face.

### Reviewing handwritten work

Student uploads use [PP-OCRv6 small](models/ppocr/README.md) by default. The server runs the bundled models on CPU without sending the page to an API. Detection and recognition never receive the reference. Verify reading order, accents and similar letters before scoring. Tesseract remains selectable. Apple Vision is available on a server Mac with PyObjC Vision installed. If enhanced contrast yields no text, Tesseract retries in grayscale.

Use **Exclude first line (title)** only when the title is outside the reference. You can restore it before grading. Verify every line against the original, then confirm the transcription. A low overlap warning can also indicate the wrong reference. Changing the transcription resets confirmation.

## Optional configuration

No credentials are needed for the default mode. For local AI, install Mistral in Ollama on the same host, start Ollama and set `LACDICTEE_OLLAMA="1"`. Local AI requires adequate RAM and CPU. If AI grading fails, the app shows a warning and compares the text locally.

For a private Pro pilot, set `LACDICTEE_PRO="1"` and supply `ANTHROPIC_API_KEY` and/or `GROQ_API_KEY` as server environment variables or top-level strings in Streamlit Cloud **App settings → Secrets**. For local development use an ignored .env or .streamlit/secrets.toml. GitHub Actions secrets apply to workflows. The test workflow needs no credentials.

Pro exposes the configured providers to everyone with access to this instance. Keep it disabled on public deployments until authentication, quotas and billing controls are in place. Each explicit action can incur charges. Output limits are 1024 tokens per transcription, 2048 per analysis and 1024 per optional reference generation. These limits exclude input tokens and repeated requests.

Uploads are limited to 10 MB per file, 16 megapixels per photo and 5 PDF pages (one for Groq Vision). Local PDF OCR renders one page at a time. Each text is limited to 4000 characters, 500 words and 100 lines.

## Run Locally

```bash
# 1. Clone
git clone https://github.com/iulucan/lac-dictee.git
cd lac-dictee

# 2. Create virtualenv & install
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 3. Install Tesseract (macOS)
brew install tesseract tesseract-lang

# 4. Launch
streamlit run app.py
```

App opens at **http://localhost:8501**

---

## Project Structure

```
lac-dictee/
├── app.py                    # Main Streamlit app (mobile-responsive)
├── pages/
│   └── analytics.py          # Teacher analytics dashboard
├── src/
│   ├── ocr.py                # OCR selection and local processing
│   ├── correction.py         # Correction selection and result parsing
│   ├── providers/            # Claude, Groq, Ollama and Hugging Face
│   ├── uploads.py            # File and text validation
│   ├── local.py              # Offline reference comparison
│   ├── pdf_export.py         # PDF report generation
│   ├── storage.py            # SQLite persistence
│   └── annotation.py         # Annotated image + BB overlay
├── batch_correct.py          # Batch: correct one or more student files from the CLI
├── batch_demo.py             # Batch: demo dataset (Champignons + Renaissance) → SQLite + PDFs
├── batch_all.py              # Batch: process all remaining student files → PDF reports
├── batch_tv5monde.py         # Batch: process demo dataset → analytics JSON
├── run_all_datasets.py       # Batch: process all datasets → PDFs + JSON summary
├── warmup.py                 # Pre-demo engine check
├── packages.txt              # System dependencies for Streamlit Cloud
├── docs/
│   ├── logo/
│   ├── presentation/
│   └── architecture/
├── tests/
├── data/
│   └── testing/
├── .env.example
├── requirements.txt
└── README.md
```

---

## Wiki

Full project documentation — sprints, architecture, business model, demo guide:

**[→ github.com/iulucan/lac-dictee/wiki](https://github.com/iulucan/lac-dictee/wiki)**

---

## License

MIT

### Experimental OCRia-1 for uploaded documents

After uploading a student JPG, PNG or single-page PDF, select **OCRia-1 · experimental** under **Text recognition**, then click **Read dictation**. This sends the document to the public Hugging Face Space `hugging-apps/ocria-1`; use only material you are authorized to share. Reference text and typed edits are not sent. The result appears in **Student text** for editing and review before local grading. Selecting the engine alone does not send a request. PaddleOCR remains the default.

OCRia-1 requests are limited to one page and 512 output tokens. Long text may be truncated; GPU capacity may be unavailable. The service can correct student spelling or add Markdown, so compare every line with the image and confirm review before grading. Changing the engine clears the previous transcription. Upload results are not cached across users.
