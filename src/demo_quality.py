"""Measure OCR against the fixed manual transcript, never the answer key."""

import hashlib
import json
from pathlib import Path

from .local import _words


def saved_apple_text(filename, raw):
    path = Path(__file__).resolve().parents[1] / "data/demo/quick/apple.json"
    record = json.loads(path.read_text(encoding="utf-8")).get(filename)
    if record and hashlib.sha256(raw).hexdigest() == record["sha256"]:
        return record["text"]
    return None


def word_edits(reading, manual):
    """Count word insertions, deletions and substitutions with unit cost."""
    expected = _words(manual.casefold())
    words = _words(reading.casefold())
    previous = list(range(len(expected) + 1))
    for i, word in enumerate(words, 1):
        current = [i]
        for j, target in enumerate(expected, 1):
            current.append(
                min(
                    current[-1] + 1, previous[j] + 1, previous[j - 1] + (word != target)
                )
            )
        previous = current
    return previous[-1], len(expected)
