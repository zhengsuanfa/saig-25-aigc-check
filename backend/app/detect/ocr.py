"""Local open-source OCR engine (RapidOCR = PaddleOCR PP-OCRv4 models on ONNX Runtime).

Runs fully on this machine; no image leaves the host.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from importlib import metadata

import numpy as np

_engine = None
_lock = threading.Lock()


@dataclass
class OcrLine:
    text: str
    conf: float
    box: list[list[float]]  # 4 points in the analysed image's pixel coords


def engine_version() -> str:
    try:
        return "rapidocr-onnxruntime " + metadata.version("rapidocr-onnxruntime") + " / PP-OCRv4 det+rec (ch)"
    except metadata.PackageNotFoundError:
        return "rapidocr-onnxruntime (unknown)"


def get_engine():
    global _engine
    with _lock:
        if _engine is None:
            from rapidocr_onnxruntime import RapidOCR  # heavy import

            _engine = RapidOCR(
                text_score=0.3,
                intra_op_num_threads=2,
                inter_op_num_threads=1,
            )
    return _engine


def ocr_array(img_rgb: np.ndarray, box_thresh: float = 0.45, unclip_ratio: float = 1.6) -> list[OcrLine]:
    eng = get_engine()
    bgr = np.ascontiguousarray(img_rgb[:, :, ::-1])
    with _lock:
        res, _ = eng(bgr, box_thresh=box_thresh, unclip_ratio=unclip_ratio, text_score=0.3)
    out: list[OcrLine] = []
    for item in res or []:
        box, text, conf = item[0], item[1], float(item[2])
        out.append(OcrLine(text=str(text), conf=conf, box=[[float(p[0]), float(p[1])] for p in box]))
    return out


def model_ready() -> tuple[bool, str]:
    try:
        get_engine()
        return True, engine_version()
    except Exception as exc:  # pragma: no cover - environment specific
        return False, f"{type(exc).__name__}: {exc}"
