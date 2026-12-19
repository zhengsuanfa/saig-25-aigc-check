"""Run the detector over a generated set and print a confusion table.

Usage: python -m tools.eval_detector <dir-with-manifest.csv> [--verbose]
Pending-review and failures stay in the denominator.
"""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path

from PIL import Image

from app.detect.detector import detect_image


def main() -> None:
    d = Path(sys.argv[1])
    verbose = "--verbose" in sys.argv
    rows = list(csv.DictReader(open(d / "manifest.csv", encoding="utf-8")))
    stats = {"TP": 0, "TN": 0, "FP": 0, "FN": 0, "review": 0, "failed": 0, "loc_ok": 0, "loc_n": 0}
    t0 = time.time()
    for r in rows:
        truth = r["visible"] == "1"
        try:
            res = detect_image(Image.open(d / r["file"]))
            status = res.status
        except Exception as exc:  # counted as failure
            status, res = "failed", None
            print("FAIL", r["file"], exc)
        if status == "review":
            stats["review"] += 1
        elif status == "failed":
            stats["failed"] += 1
        elif status == "detected":
            stats["TP" if truth else "FP"] += 1
            if truth:
                stats["loc_n"] += 1
                stats["loc_ok"] += int(res.location == r["corner"])
        else:
            stats["FN" if truth else "TN"] += 1
        wrong = status == "review" or (status == "detected") != truth or (status == "detected" and truth and res.location != r["corner"])
        if verbose or wrong:
            cands = [(c["text"], c["kind"], round(c["ocr_conf"], 2), c["location"]) for c in (res.candidates if res else [])]
            print(("WRONG " if wrong else "ok    ") + r["file"], "truth=", truth, r["corner"], r["phrase"], "| got", status, res.location if res else None, cands, json.loads(r["info"]).get("style"), json.loads(r["info"]).get("size"))
    n = len(rows)
    correct = stats["TP"] + stats["TN"]
    print(json.dumps(stats), f"accuracy={correct}/{n}={correct / n:.3f}", f"time={time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
