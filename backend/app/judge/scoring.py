"""Isolated scoring logic. THIS is the only module that opens an answer key.

It is imported only by the judge router after predictions are sealed; the
detector, worker and business routers never import it (enforced by
tests/test_isolation.py). Matching between sealed predictions and answer rows
is by the SHA-256 of the original file bytes, so renaming files changes nothing.
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

from ..config import get_settings
from ..util import sha256_bytes

CORNERS = {"左上", "右上", "左下", "右下"}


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
    if pred == "pending":
        return "pending"
    if pred == "failed":
        return "failed"
    if pred == "visible":
        return "TP" if truth else "FP"
    return "FN" if truth else "TN"


def score(sealed_items: list[dict], answers: list[dict], which: str) -> dict:
    """which = 'machine' (sealed detector output) or 'human' (after manual correction, sealed too)."""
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
            pred, loc = item[which]["prediction"], item[which].get("location")
            note = ""
        v = _verdict(pred, a["visible"])
        counts[v] += 1
        loc_match = None
        if v == "TP" and a["location"]:
            loc_n += 1
            loc_match = loc == a["location"]
            loc_ok += int(bool(loc_match))
        rows.append({"answerId": a["id"], "sha256": a["sha256"], "uploadName": item["uploadName"] if item else None,
                     "truthVisible": a["visible"], "truthLocation": a["location"] or None,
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
        "threshold": {"brief": "≥18/20 为题面得分条件（底线），工程目标 20/20", "meetsBrief": n == 20 and correct >= 18},
    }
