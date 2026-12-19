"""Isolated scoring logic. THIS is the only module that opens an answer key.

It is imported only by the judge router after predictions are sealed; the
detector, worker and business routers never import it (enforced by
tests/test_isolation.py). Matching between sealed predictions and answer rows
is by the SHA-256 of the original file bytes, so renaming files changes nothing.
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from ..config import get_settings
from ..util import sha256_bytes

CORNERS = {"左上", "右上", "左下", "右下"}
# the nine names the detector and the review screen use (app/detect/lexicon.py location_name)
CANONICAL_LOCATIONS = ("左上", "上中", "右上", "左中", "中央", "右中", "左下", "下中", "右下")

_EN_WORDS = {"top": "v上", "upper": "v上", "bottom": "v下", "lower": "v下", "left": "h左", "right": "h右",
             "center": "c", "centre": "c", "middle": "c", "mid": "c", "central": "c", "centered": "c", "centred": "c"}
_EN_CODES = {"tl": "左上", "lt": "左上", "tr": "右上", "rt": "右上", "bl": "左下", "lb": "左下", "br": "右下", "rb": "右下",
             "tc": "上中", "bc": "下中", "ml": "左中", "lm": "左中", "mr": "右中", "rm": "右中", "c": "中央", "cc": "中央", "mc": "中央"}
_CN_CHARS = {"上": "v上", "顶": "v上", "下": "v下", "底": "v下", "左": "h左", "右": "h右",
             "中": "c", "央": "c", "心": "c", "间": "c", "正": "c"}
# words that carry no position: 角/方/部/侧/边/处/位置/画面/图片, "corner", "side", "edge" …
_CN_FILLER = set("居角方部侧边处置位画面图片的之")
_EN_FILLER = {"corner", "side", "edge", "of", "the", "image", "picture", "and", "at", "in", "on", "area", "region", "position"}


def normalize_location(raw: str | None) -> str | None:
    """Map a hand-written location ("居中", "左上角", "top-left", "Middle", "顶部居中" …) to one of
    CANONICAL_LOCATIONS. Returns None for empty input. Returns the stripped input unchanged when it
    cannot be read unambiguously (e.g. "左右"), so it only matches itself and the row is not silently
    counted as correct. Used on BOTH sides of the comparison, only here in the scorer."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    if s in CANONICAL_LOCATIONS:
        return s
    low = s.lower()
    tokens = [t for t in re.split(r"[\s\-_/·,，、.()（）]+", low) if t]
    if len(tokens) == 1 and tokens[0] in _EN_CODES:
        return _EN_CODES[tokens[0]]
    marks: list[str] = []
    for t in tokens:
        if t in _EN_WORDS:
            marks.append(_EN_WORDS[t])
        elif t in _EN_FILLER:
            continue
        elif re.fullmatch(r"[a-z]+", t):
            return s  # an English word we do not understand: no guessing
        else:
            for ch in t:
                if ch in _CN_CHARS:
                    marks.append(_CN_CHARS[ch])
                elif ch in _CN_FILLER:
                    continue
                else:
                    return s
    hs = {m[1] for m in marks if m[0] == "h"}
    vs = {m[1] for m in marks if m[0] == "v"}
    if len(hs) > 1 or len(vs) > 1:
        return s  # contradictory, e.g. "左右" or "top bottom"
    h, v = next(iter(hs), None), next(iter(vs), None)
    if h and v:
        return f"{h}{v}"
    if v:
        return f"{v}中"
    if h:
        return f"{h}中"
    if "c" in marks:
        return "中央"
    return s


def locations_match(predicted: str | None, expected: str | None) -> bool:
    return normalize_location(predicted) is not None and normalize_location(predicted) == normalize_location(expected)


def default_answer_key() -> tuple[bytes, str]:
    path = get_settings().fixtures_dir / "answer-key.csv"
    return path.read_bytes(), "fixtures/answer-key.csv"


def parse_answer_key(data: bytes) -> list[dict]:
    text = data.decode("utf-8-sig")
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        vis = (row.get("visible") or "").strip()
        if vis not in ("0", "1"):
            raise ValueError(f"answer row {row} has invalid visible value")
        sha = (row.get("sha256") or "").strip().lower()
        if len(sha) != 64:
            raise ValueError(f"answer row {row.get('id')} has no sha256")
        out.append({"id": (row.get("id") or "").strip(), "visible": vis == "1",
                    "location": (row.get("expectedLocation") or "").strip(), "sha256": sha})
    return out


def answer_sha(data: bytes) -> str:
    return sha256_bytes(data)


def _verdict(pred: str, truth: bool) -> str:
    if pred in ("pending", "not_requested"):  # a SAIG opinion that was never requested counts like an open review
        return "pending"
    if pred == "failed":
        return "failed"
    if pred == "visible":
        return "TP" if truth else "FP"
    return "FN" if truth else "TN"


def score(sealed_items: list[dict], answers: list[dict], which: str) -> dict:
    """which = 'machine' (sealed detector output), 'human' (after manual correction, sealed too) or
    'saig' (sealed SAIG second opinions, only when the judge requested them; reported separately)."""
    by_sha = {i["sha256"]: i for i in sealed_items}
    counts = {"TP": 0, "TN": 0, "FP": 0, "FN": 0, "pending": 0, "failed": 0}
    loc_ok = loc_n = 0
    rows = []
    for a in answers:
        item = by_sha.get(a["sha256"])
        if item is None:
            pred, loc = "failed", None
            note = "封存中没有该哈希的预测（未导入或导入失败），按失败计入分母"
        else:
            entry = item.get(which) or {"prediction": "failed", "location": None}
            pred, loc = entry["prediction"], entry.get("location")
            note = "未送 SAIG（未请求），按待复核计入分母" if pred == "not_requested" else ""
        v = _verdict(pred, a["visible"])
        counts[v] += 1
        loc_match = None
        if v == "TP" and a["location"]:
            loc_n += 1
            loc_match = locations_match(loc, a["location"])
            loc_ok += int(bool(loc_match))
        rows.append({"answerId": a["id"], "sha256": a["sha256"], "uploadName": item["uploadName"] if item else None,
                     "truthVisible": a["visible"], "truthLocation": a["location"] or None,
                     "truthLocationNormalized": normalize_location(a["location"]),
                     "prediction": pred, "predictedLocation": loc, "verdict": v, "correct": v in ("TP", "TN"),
                     "locationMatch": loc_match, "note": note})
    n = len(answers)
    correct = counts["TP"] + counts["TN"]
    extra = [i["uploadName"] for i in sealed_items if i["sha256"] not in {a["sha256"] for a in answers}]
    return {
        "which": which, "denominator": n, "correct": correct, "accuracy": round(correct / n, 4) if n else None,
        "counts": counts, "positives": sum(a["visible"] for a in answers), "negatives": sum(not a["visible"] for a in answers),
        "locationCorrect": loc_ok, "locationChecked": loc_n,
        "strictCorrect": counts["TN"] + sum(1 for r in rows if r["verdict"] == "TP" and r["locationMatch"] is not False),
        "unmatchedPredictions": extra, "rows": rows,
        "locationRule": "位置按九宫格同义词归一后比对（如 居中/中间/正中/中心/center/middle → 中央，左上角/top-left → 左上）；无法识别的写法只与自身相同",
        "threshold": {"brief": "≥18/20 为题面得分条件（底线），工程目标 20/20", "meetsBrief": n == 20 and correct >= 18},
    }
