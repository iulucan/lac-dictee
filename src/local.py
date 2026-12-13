"""Reference-based grading without network or model dependencies."""

import re
import unicodedata
from itertools import zip_longest
from difflib import SequenceMatcher

from src.uploads import check_text


def _words(text):
    normalized = unicodedata.normalize("NFC", text).replace("’", "'")
    return re.findall(r"\w+(?:['-]\w+)*", normalized)


def _plain(word):
    return "".join(
        c for c in unicodedata.normalize("NFD", word) if not unicodedata.combining(c)
    )


def weak_overlap(student, reference):
    """Flag mismatches for review without changing the transcription or grade."""
    actual = _words(student.casefold())
    expected = _words(reference.casefold())
    return (
        bool(expected)
        and SequenceMatcher(None, actual, expected, autojunk=False).ratio() < 0.5
    )


def compare(student, reference):
    from src.correction import CorrectionResult, DictationError

    check_text(student)
    check_text(reference)
    actual, expected = _words(student), _words(reference)
    if not actual or not expected:
        raise ValueError("Both texts must contain words.")
    errors = []
    for op, a, b, c, d in SequenceMatcher(
        None, actual, expected, autojunk=False
    ).get_opcodes():
        if op == "equal":
            continue
        for wrong, right in zip_longest(actual[a:b], expected[c:d], fillvalue=""):
            if not wrong:
                kind, reason = (
                    "missing_word",
                    "This word is missing from the dictation.",
                )
            elif not right:
                kind, reason = "extra_word", "This word is absent from the reference."
            elif _plain(wrong) == _plain(right):
                kind, reason = "accent", "Check the accents against the reference."
            else:
                kind, reason = (
                    "spelling",
                    "The spelling or capitalization differs from the reference.",
                )
            errors.append(DictationError(wrong, right, kind, reason))
    score = max(0, round(100 - 100 * len(errors) / len(expected)))
    return CorrectionResult(score, len(expected), errors)
