"""Optional on-device French handwriting recognition on macOS."""
import io
import sys
from importlib.util import find_spec


def available():
    return sys.platform == "darwin" and find_spec("Vision") is not None


def recognize(image):
    import Vision
    from Foundation import NSData
    from .common import OCRResult

    buffer = io.BytesIO()
    if image.mode == "L":
        image.save(buffer, format="PNG")
    else:
        image.convert("RGB").save(buffer, format="JPEG", quality=95)
    raw = buffer.getvalue()
    data = NSData.dataWithBytes_length_(raw, len(raw))
    request = Vision.VNRecognizeTextRequest.alloc().init()
    request.setRecognitionLanguages_(["fr-FR"])
    request.setUsesLanguageCorrection_(False)
    request.setRecognitionLevel_(Vision.VNRequestTextRecognitionLevelAccurate)
    handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(data, {})
    ok, error = handler.performRequests_error_([request], None)
    if not ok:
        raise RuntimeError(f"Vision failed: {error}")

    lines = [line for obs in request.results() for line in obs.topCandidates_(1)]
    confidence = sum(line.confidence() for line in lines) / max(1, len(lines))
    return OCRResult("\n".join(line.string() for line in lines), confidence)
