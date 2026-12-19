"""Real-engine retest through the public HTTP API (used by scripts/test-real.sh).

Creates an isolated judge demo space, runs every automatable case of cases.json for real, loads blind-20,
waits for detection, seals predictions + original hashes, then lets the isolated scorer open the answer key.
Prints per-case verdicts and the blind score; exit code 1 if any automatable case is not 'pass'.

    python -m tools.real_retest --api http://127.0.0.1:9125/api/v1
"""
from __future__ import annotations

import argparse
import sys
import time

import httpx


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:9125/api/v1")
    a = ap.parse_args()
    c = httpx.Client(base_url=a.api, timeout=600)
    ready = c.get("/ready", params={"warm": "true"}).json()
    comps = ready["components"]
    print(f"ready={ready['ready']} ocr={comps['ocr']['state']} ({comps['ocr']['engine']}) reader={comps['metadataReader']['state']} "
          f"({comps['metadataReader'].get('reader')}) worker={comps['worker']['state']} external={comps['externalServices']['state']}")
    s = c.post("/sessions", json={"role": "judge", "name": "real-retest"}).json()
    h = {"Authorization": f"Bearer {s['token']}"}
    print(f"demo space {s['demoCode']}")

    t0 = time.time()
    res = c.post("/judge/cases/run-all", headers=h).json()
    print(f"\ncases.json automatable run ({time.time() - t0:.1f}s): {res['summary']}")
    bad = 0
    for r in res["items"]:
        mark = "PASS" if r["verdict"] == "pass" else r["verdict"].upper()
        bad += r["verdict"] != "pass"
        print(f"  {r['caseId']:6} {mark:12} {r['durationMs']:>6} ms  {r['basis'][:110]}")

    load = c.post("/judge/demo/load", headers=h).json()
    bid = load["blindBatch"]["id"]
    for _ in range(600):
        b = c.get(f"/batches/{bid}", headers=h).json()
        if b["progress"]["finished"]:
            break
        time.sleep(1)
    seal = c.post(f"/judge/blind/{bid}/seal", headers=h).json()
    sc = c.post(f"/judge/seals/{seal['id']}/score", headers=h).json()
    m, hu = sc["report"]["machine"], sc["report"]["human"]
    print(f"\nblind-20 sealed {seal['payloadSha256'][:16]}…; answer {sc['answerSource']}")
    for name, x in (("machine (pre-review)", m), ("human (post-review)", hu)):
        k = x["counts"]
        print(f"  {name:22} {x['correct']}/{x['denominator']}  TP={k['TP']} TN={k['TN']} FP={k['FP']} FN={k['FN']} "
              f"pending={k['pending']} failed={k['failed']}  location {x['locationCorrect']}/{x['locationChecked']}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
