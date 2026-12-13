"""Run PP-OCRv6 detection and recognition on the server, without a reference text."""

import json
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .common import OCRResult

MODELS = Path(__file__).resolve().parents[2] / "models" / "ppocr"


@lru_cache(maxsize=1)
def _models():
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.log_severity_level = 3
    options.enable_cpu_mem_arena = False

    def load(filename):
        return ort.InferenceSession(
            str(MODELS / filename),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )

    alphabet = json.loads((MODELS / "characters.json").read_text(encoding="utf-8"))
    return load("det.onnx"), load("small.onnx"), ["", *alphabet, " "]


def _boxes(image, detector):
    """Map connected text regions from the probability map to the input page."""
    height, width = image.shape[:2]
    scale = 960 / max(width, height)
    size = tuple(max(32, round(side * scale / 32) * 32) for side in (width, height))
    pixels = cv2.resize(image, size).astype(np.float32) / 255
    normalized = (pixels - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
    tensor = normalized.transpose(2, 0, 1)[None].astype(np.float32)
    prob = detector.run(None, {"x": tensor})[0][0, 0]
    contours, _ = cv2.findContours(
        (prob > 0.2).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    boxes = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if min(w, h) < 3:
            continue
        mask = np.zeros((h, w), np.uint8)
        cv2.fillPoly(mask, [contour - [x, y]], 1)
        if cv2.mean(prob[y : y + h, x : x + w], mask)[0] < 0.45:
            continue
        points = contour * [width / prob.shape[1], height / prob.shape[0]]
        center, (w, h), angle = cv2.minAreaRect(points.astype(np.float32))
        if angle < -45:
            w, h, angle = h, w, angle + 90
        if angle > 45:
            w, h, angle = h, w, angle - 90
        if min(w, h) < 1:
            continue
        boxes.append((*center, w, h, angle))
        if len(boxes) > 100:
            raise ValueError("Too many text regions. Crop the dictation and try again.")
    return sorted(boxes, key=lambda box: box[1])


def _crop(image, box):
    x, y, w, h, angle = box
    # Leave room above and below the detected baseline for accents and descenders.
    width, height = round(w + h * 0.9), round(h * 1.9)
    matrix = cv2.getRotationMatrix2D((x, y), angle, 1)
    matrix[:, 2] += [width / 2 - x, height / 2 - y]
    return cv2.warpAffine(
        image, matrix, (width, height), borderMode=cv2.BORDER_REPLICATE
    )


def _read_line(crop, recognizer, alphabet):
    h, w = crop.shape[:2]
    width = min(1600, max(10, round(w * 48 / h)))
    tensor = np.zeros((1, 3, 48, max(320, width)), dtype=np.float32)
    tensor[0, :, :, :width] = (
        cv2.resize(crop, (width, 48)).transpose(2, 0, 1) / 127.5 - 1
    )
    probs = recognizer.run(None, {"x": tensor})[0][0]
    # CTC decoding collapses consecutive predictions before removing blanks.
    indices = probs.argmax(axis=1)
    keep = (indices != 0) & np.r_[True, indices[1:] != indices[:-1]]
    text = "".join(alphabet[i] for i in indices[keep]).strip()
    return text, probs.max(axis=1)[keep]


def recognize(page):
    detector, recognizer, alphabet = _models()
    image = cv2.cvtColor(np.asarray(page.convert("RGB")), cv2.COLOR_RGB2BGR)
    rows, scores = [], []
    for box in _boxes(image, detector):
        text, confidence = _read_line(_crop(image, box), recognizer, alphabet)
        if not text:
            continue
        x, y, _, h, _ = box
        # Join fragments of the same line in left-to-right reading order.
        if not rows or y - rows[-1][0] > 0.6 * min(h, rows[-1][1]):
            rows.append((y, h, []))
        rows[-1][2].append((x, text))
        scores.extend(confidence)
    lines = [" ".join(word for _, word in sorted(parts)) for _, _, parts in rows]
    return OCRResult("\n".join(lines), float(np.mean(scores)) if scores else 0.0)
