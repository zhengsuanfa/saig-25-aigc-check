"""Explicit-label detection from actual pixels.

Pipeline (all passes are OCR on pixels; file names, hashes, metadata and answer
tables are never consulted):
  1. full image
  2. each corner region (35% x 30%), upscaled x2  -> small corner labels
  3. contrast-normalised full image (CLAHE on luminance) -> faint / semi-transparent labels
  4. contrast-normalised corners x2.5             (only if nothing strong yet)
Recognised lines are mapped back to original coordinates, merged with
neighbours on the same baseline, matched against the label lexicon and
de-duplicated. Decision:
  detected     : strong wording, OCR confidence >= 0.70
  review       : strong wording with low confidence, or weak/confusable wording
  not_detected : no candidate. This never means "not AI-generated".
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field

import cv2
import numpy as np
from PIL import Image

from . import ocr
from .lexicon import location_name, match_text

DETECT_CONF = 0.70
REVIEW_CONF = 0.40


@dataclass
class Candidate:
    text: str
    phrase: str
    kind: str
    ocr_conf: float
    lexical: float
    confidence: float
    bbox: dict  # normalized x, y, w, h (0..1)
    location: str
    passes: list[str] = field(default_factory=list)
    reason: str = ""


@dataclass
class DetectionResult:
    status: str
    location: str | None
    top_confidence: float | None
    reason: str
    candidates: list[dict]
    lines: list[dict]
    passes: list[dict]
    elapsed_ms: int
    engine: str = "rapidocr"
    engine_version: str = ""


def _clahe(rgb: np.ndarray) -> np.ndarray:
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    l_ch, a, b = cv2.split(lab)
    cl = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(l_ch)
    return cv2.cvtColor(cv2.merge((cl, a, b)), cv2.COLOR_LAB2RGB)


def _local_contrast(rgb: np.ndarray) -> np.ndarray:
    """Stretch local contrast strongly: helps semi-transparent overlays."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    blur = cv2.GaussianBlur(gray, (0, 0), sigmaX=max(3.0, min(gray.shape) / 60))
    detail = gray - blur
    sd = np.sqrt(cv2.GaussianBlur(detail * detail, (0, 0), sigmaX=max(3.0, min(gray.shape) / 60))) + 2.0
    norm = np.clip(128 + 64 * detail / sd, 0, 255).astype(np.uint8)
    return cv2.cvtColor(norm, cv2.COLOR_GRAY2RGB)


def _regions(w: int, h: int) -> dict[str, tuple[int, int, int, int]]:
    cw, ch = int(w * 0.38), int(h * 0.32)
    return {
        "corner_tl": (0, 0, cw, ch),
        "corner_tr": (w - cw, 0, w, ch),
        "corner_bl": (0, h - ch, cw, h),
        "corner_br": (w - cw, h - ch, w, h),
    }


def _bbox_of(points: list[list[float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _run_pass(name: str, arr: np.ndarray, offset: tuple[int, int], scale: float, lines: list[dict], passes: list[dict]) -> None:
    t0 = time.perf_counter()
    try:
        found = ocr.ocr_array(arr)
    except Exception as exc:  # recorded, not swallowed: surfaces in passes[]
        passes.append({"name": name, "lines": 0, "ms": int((time.perf_counter() - t0) * 1000), "error": f"{type(exc).__name__}: {exc}"})
        raise
    for ln in found:
        x0, y0, x1, y1 = _bbox_of(ln.box)
        lines.append({
            "text": ln.text,
            "conf": round(ln.conf, 4),
            "x0": x0 / scale + offset[0],
            "y0": y0 / scale + offset[1],
            "x1": x1 / scale + offset[0],
            "y1": y1 / scale + offset[1],
            "pass": name,
        })
    passes.append({"name": name, "lines": len(found), "ms": int((time.perf_counter() - t0) * 1000)})


def _merge_neighbours(lines: list[dict]) -> list[dict]:
    """Join horizontally adjacent lines on the same baseline (e.g. 'AI' + '生成')."""
    merged: list[dict] = []
    by_pass: dict[str, list[dict]] = {}
    for ln in lines:
        by_pass.setdefault(ln["pass"], []).append(ln)
    for group in by_pass.values():
        group = sorted(group, key=lambda d: (round(d["y0"] / 8), d["x0"]))
        for a in group:
            for b in group:
                if a is b:
                    continue
                ha, hb = a["y1"] - a["y0"], b["y1"] - b["y0"]
                hmax = max(ha, hb, 1)
                same_row = abs((a["y0"] + a["y1"]) / 2 - (b["y0"] + b["y1"]) / 2) < 0.5 * hmax and min(ha, hb) / hmax > 0.5
                gap = b["x0"] - a["x1"]
                if same_row and -0.2 * hmax <= gap <= 1.5 * hmax:
                    merged.append({
                        "text": a["text"] + b["text"],
                        "conf": min(a["conf"], b["conf"]),
                        "x0": min(a["x0"], b["x0"]), "y0": min(a["y0"], b["y0"]),
                        "x1": max(a["x1"], b["x1"]), "y1": max(a["y1"], b["y1"]),
                        "pass": a["pass"] + "+merge",
                    })
    return merged


def _iou(a: dict, b: dict) -> float:
    ix0, iy0 = max(a["x"], b["x"]), max(a["y"], b["y"])
    ix1, iy1 = min(a["x"] + a["w"], b["x"] + b["w"]), min(a["y"] + a["h"], b["y"] + b["h"])
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    union = a["w"] * a["h"] + b["w"] * b["h"] - inter
    return inter / union if union > 0 else 0.0


def _candidates(lines: list[dict], w: int, h: int) -> list[Candidate]:
    cands: list[Candidate] = []
    for ln in lines + _merge_neighbours(lines):
        m = match_text(ln["text"])
        if m is None:
            continue
        x0, y0 = max(0.0, ln["x0"]), max(0.0, ln["y0"])
        x1, y1 = min(float(w), ln["x1"]), min(float(h), ln["y1"])
        bbox = {"x": x0 / w, "y": y0 / h, "w": max(0.0, x1 - x0) / w, "h": max(0.0, y1 - y0) / h}
        conf = ln["conf"] * m.score
        cands.append(Candidate(
            text=ln["text"], phrase=m.phrase, kind=m.kind, ocr_conf=ln["conf"], lexical=m.score,
            confidence=round(conf, 4), bbox={k: round(v, 5) for k, v in bbox.items()},
            location=location_name(bbox["x"] + bbox["w"] / 2, bbox["y"] + bbox["h"] / 2),
            passes=[ln["pass"]], reason=m.reason,
        ))
    # de-duplicate overlapping candidates from different passes, keep the best
    cands.sort(key=lambda c: (c.kind != "strong", -c.confidence))
    kept: list[Candidate] = []
    for c in cands:
        dup = next((k for k in kept if _iou(k.bbox, c.bbox) > 0.3 or (
            abs(k.bbox["x"] + k.bbox["w"] / 2 - c.bbox["x"] - c.bbox["w"] / 2) < 0.04 and
            abs(k.bbox["y"] + k.bbox["h"] / 2 - c.bbox["y"] - c.bbox["h"] / 2) < 0.04)), None)
        if dup:
            for p in c.passes:
                if p not in dup.passes:
                    dup.passes.append(p)
        else:
            kept.append(c)
    return kept


def _decide(cands: list[Candidate]) -> tuple[str, str]:
    strong = [c for c in cands if c.kind == "strong"]
    if any(c.ocr_conf >= DETECT_CONF for c in strong):
        return "detected", "像素 OCR 识别到明确的 AI 生成标识措辞"
    if strong:
        return "review", "识别到标识措辞但 OCR 置信度偏低，需人工复核"
    if any(c.ocr_conf >= REVIEW_CONF for c in cands):
        return "review", "识别到相近或易混淆的措辞（如 A1/AI、错字），需人工复核"
    return "not_detected", "未从像素中识别到显式标识措辞；未检出不代表非 AI 生成"


def detect_image(img: Image.Image) -> DetectionResult:
    t0 = time.perf_counter()
    rgb = np.asarray(img.convert("RGB"))
    h, w = rgb.shape[:2]
    lines: list[dict] = []
    passes: list[dict] = []

    _run_pass("full", rgb, (0, 0), 1.0, lines, passes)
    for name, (x0, y0, x1, y1) in _regions(w, h).items():
        crop = rgb[y0:y1, x0:x1]
        scale = 2.0 if max(crop.shape[:2]) < 1200 else 1.0
        if scale != 1.0:
            crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        _run_pass(name, crop, (x0, y0), scale, lines, passes)

    def strong_hit() -> bool:
        return any(c.kind == "strong" and c.ocr_conf >= DETECT_CONF for c in _candidates(lines, w, h))

    if not strong_hit():
        _run_pass("clahe_full", _clahe(rgb), (0, 0), 1.0, lines, passes)
    if not strong_hit():
        enhanced = _local_contrast(rgb)
        for name, (x0, y0, x1, y1) in _regions(w, h).items():
            crop = enhanced[y0:y1, x0:x1]
            scale = 2.5 if max(crop.shape[:2]) < 1000 else 1.25
            crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
            _run_pass("contrast_" + name, crop, (x0, y0), scale, lines, passes)

    cands = _candidates(lines, w, h)
    status, reason = _decide(cands)
    top = max((c.confidence for c in cands), default=None)
    primary = next((c for c in cands if c.kind == "strong"), cands[0] if cands else None)
    out_lines = [
        {"text": ln["text"], "conf": ln["conf"], "pass": ln["pass"],
         "bbox": {"x": round(max(0, ln["x0"]) / w, 5), "y": round(max(0, ln["y0"]) / h, 5),
                  "w": round((ln["x1"] - ln["x0"]) / w, 5), "h": round((ln["y1"] - ln["y0"]) / h, 5)}}
        for ln in lines
    ]
    return DetectionResult(
        status=status,
        location=primary.location if primary and status != "not_detected" else None,
        top_confidence=round(top, 4) if top is not None else None,
        reason=reason,
        candidates=[asdict(c) for c in cands],
        lines=out_lines,
        passes=passes,
        elapsed_ms=int((time.perf_counter() - t0) * 1000),
        engine="rapidocr",
        engine_version=ocr.engine_version(),
    )
