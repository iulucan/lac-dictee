"""Grading and reference reconstruction with explicit web provider selection."""

import json
import os
from dataclasses import dataclass, field
from typing import List

from .local import compare
from .providers import claude, groq, ollama
from .providers.common import CORRECTION_TOKENS, REFERENCE_TOKENS
from .providers.huggingface import _gemma_chat
from .uploads import check_text


@dataclass
class DictationError:
    wrong: str
    correct: str
    type: str  # spelling | grammar | accent | missing_word | extra_word
    explanation: str


@dataclass
class CorrectionResult:
    score: int  # 0–100
    total_words: int
    errors: List[DictationError] = field(default_factory=list)

    @property
    def error_count(self) -> int:
        return len(self.errors)

    @property
    def errors_by_type(self) -> dict:
        counts: dict = {}
        for e in self.errors:
            counts[e.type] = counts.get(e.type, 0) + 1
        return counts


_SYSTEM_PROMPT = """\
You are an expert French language teacher and proofreader.

You receive:
1. STUDENT TEXT — extracted via OCR from a student's handwriting (may have OCR artifacts)
2. CORRECT TEXT — the original reference dictation

Your task: compare them word by word and identify every error the student made.

Respond ONLY with valid JSON in this exact schema (no markdown, no explanation outside the JSON):
{
  "score": <integer 0-100>,
  "total_words": <integer — count of words in CORRECT TEXT>,
  "errors": [
    {
      "wrong": "<exact word or phrase the student wrote>",
      "correct": "<what it should be>",
      "type": "<spelling|grammar|accent|missing_word|extra_word>",
      "explanation": "<one-sentence explanation in English>"
    }
  ]
}

Error type definitions:
- spelling:      wrong letters (e.g. "maision" instead of "maison")
- grammar:       wrong verb form, wrong gender/number agreement
- accent:        correct letters but wrong or missing accent (e.g. "eleve" instead of "élève")
- missing_word:  student skipped a word entirely
- extra_word:    student added a word not in the original

Score formula: score = max(0, round(100 - (error_count / total_words * 100)))

Important:
- Ignore minor OCR artifacts (stray characters, punctuation noise) that are clearly not student errors
- Be strict about French accents — they are graded separately
- Do not add any text, explanation, or markdown outside the JSON object\
"""

_RECONSTRUCT_PROMPT = """\
You are a French language expert. You receive OCR-extracted text from a student's
handwritten French dictation. The OCR may have introduced errors (wrong characters,
missing accents, garbled words).

Your task: reconstruct the most likely ORIGINAL correct French dictation text.
- Fix obvious OCR artifacts (stray characters, broken words, wrong symbols)
- Restore French accents where clearly missing (é, è, ê, à, â, ù, û, ï, ô, œ, æ, ç)
- Do NOT invent new content — only clean what is clearly an OCR error
- Return ONLY the reconstructed text, no explanation, no commentary\
"""


def _parse_correction_json(raw: str) -> CorrectionResult:
    raw = raw.strip()
    if raw.startswith("```"):
        lines = raw.split("\n")
        raw = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    brace = raw.find("{")
    if brace > 0:
        raw = raw[brace:]
    data = json.loads(raw)
    score, total = int(data["score"]), int(data["total_words"])
    if not 0 <= score <= 100 or total <= 0 or not isinstance(data["errors"], list):
        raise ValueError("Invalid grading result.")
    errors = []
    for err in data["errors"]:
        fields = [err[key] for key in ("wrong", "correct", "type", "explanation")]
        if not all(isinstance(value, str) for value in fields):
            raise ValueError("Invalid grading error.")
        errors.append(DictationError(*fields))
    return CorrectionResult(score, total, errors)


def _user_message(student_text: str, correct_text: str) -> str:
    return f"STUDENT TEXT:\n{student_text}\n\nCORRECT TEXT:\n{correct_text}"


def _grade(chat, student, reference):
    return _parse_correction_json(
        chat(_SYSTEM_PROMPT, _user_message(student, reference), CORRECTION_TOKENS)
    )


def _claude_correct(student, reference):
    return _grade(claude.chat, student, reference)


def _gemma_correct(student, reference):
    prompt = f"{_SYSTEM_PROMPT}\n\n{_user_message(student, reference)}"
    return _parse_correction_json(_gemma_chat(prompt, CORRECTION_TOKENS))


def _configured():
    if os.getenv("ANTHROPIC_API_KEY"):
        yield "claude"
    if os.getenv("GROQ_API_KEY"):
        yield "groq"
    if ollama.available():
        yield "ollama"


def correct_dictation(
    student_text: str, correct_text: str, provider="auto"
) -> CorrectionResult:
    check_text(student_text)
    check_text(correct_text)
    if provider in ("local", "ollama"):
        result = compare(student_text, correct_text)
        if provider == "ollama":
            ollama.explain(result.errors)
        return result
    if provider == "claude":
        return _claude_correct(student_text, correct_text)
    if provider == "groq":
        return _grade(groq.chat, student_text, correct_text)
    if provider != "auto":
        raise ValueError("Unknown grading provider.")
    for name in _configured():
        try:
            return correct_dictation(student_text, correct_text, name)
        except Exception:
            continue
    try:
        return _gemma_correct(student_text, correct_text)
    except Exception:
        return compare(student_text, correct_text)


def reconstruct_reference(ocr_text: str, provider="auto") -> str:
    check_text(ocr_text)
    prompt = f"OCR TEXT:\n{ocr_text}"
    if provider != "auto":
        chat = {"claude": claude.chat, "groq": groq.chat, "ollama": ollama.chat}[
            provider
        ]
        return chat(_RECONSTRUCT_PROMPT, prompt, REFERENCE_TOKENS).strip()
    for name in _configured():
        try:
            return reconstruct_reference(ocr_text, name)
        except Exception:
            continue
    return _gemma_chat(f"{_RECONSTRUCT_PROMPT}\n\n{prompt}", REFERENCE_TOKENS).strip()
