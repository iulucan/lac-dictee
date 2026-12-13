"""Shared transcription rules and result type."""

from dataclasses import dataclass
import unicodedata as _unicodedata

VISION_TOKENS = 1024
CORRECTION_TOKENS = 2048
REFERENCE_TOKENS = 1024


@dataclass
class OCRResult:
    text: str
    confidence: float  # 0.0 – 1.0
    warning: str = ""


_VISION_PROMPT = """\
You are transcribing a student's handwritten French dictation from a photo or scanned document.

Rules:
- Transcribe EXACTLY what the student wrote, including spelling mistakes and missing accents
- Do not correct any errors — the teacher needs to see the student's actual mistakes
- IGNORE all teacher marks: checkmarks (✓), crosses (✗ ×), underlines, circles, grades, and red/green ink
- IGNORE any text written by the teacher: margin notes, inline corrections, words added above/below student lines
- IGNORE lined paper, pencil guidelines, and watermarks
- If a word is illegible, write [?] in its place
- Output ONLY the student's original text, nothing else\
"""


def _is_annotation_char(c: str) -> bool:
    """True if a character looks like a teacher mark (checkmark, cross, ballot)."""
    cp = ord(c)
    if cp in (0xFE0F, 0xFE0E):  # variation selectors
        return True
    if 0x2700 <= cp <= 0x27BF:  # Dingbats block (covers ✓✔✗✘ and many more)
        return True
    if cp in (0x2705, 0x274C, 0x274E, 0x2612, 0x2611, 0x2610, 0x00D7, 0x00F7):
        return True
    try:
        name = _unicodedata.name(c, "")
        return any(kw in name for kw in ("CHECK", "BALLOT", "CROSS MARK"))
    except Exception:
        return False


def _strip_teacher_annotations(text: str) -> str:
    """Remove teacher checkmarks and annotation-only lines from OCR output."""
    cleaned = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            cleaned.append(line)
            continue
        # Drop lines made entirely of annotation marks (e.g. "✓", "✓ et originaux")
        if _is_annotation_char(stripped[0]):
            continue
        # Strip inline annotation characters from otherwise normal lines
        cleaned_line = "".join(c for c in line if not _is_annotation_char(c))
        cleaned.append(cleaned_line)
    return "\n".join(cleaned).strip()


def transcription(text):
    text = _strip_teacher_annotations(text.strip())
    if not text:
        raise ValueError("No text returned.")
    count = text.count("[?]")
    confidence = max(0.0, 1 - count / len(text.split()))
    warning = f"{count} illegible word(s) marked as [?]." if count else ""
    return OCRResult(text, confidence, warning)
