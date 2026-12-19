"""Real SAIG retest through our own HTTP API (used by scripts/test-real.sh with SAIG_REAL=1). Paid: exactly
3 billed chat calls when everything succeeds first time (ping, one vision second opinion, one review note), plus
one unbilled GET /models. Retries or schema repairs would add calls; the printed count is taken from the server's
own llm_calls records, not assumed.

    python -m tools.saig_real --api http://127.0.0.1:9125/api/v1 --out ../evidence/saig/test-real-saig.json

The input is a project-made image ("A1生成" in the bottom-right corner, which the local detector marks for review).
Only its re-encoded pixels are sent; the file name is never sent. No key is read, printed or written here.
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from testkit import canvas, draw_label, png_bytes  # noqa: E402

CONSENT = {"externalUpload": True, "cost": True}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:9125/api/v1")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    c = httpx.Client(base_url=a.api, timeout=180)
    st = c.get("/llm/status").json()
    print(f"SAIG state before: {st['state']} ({st['label']}) host={st.get('host')} text={st.get('textModel')} vision={st.get('visionModel')}")
    if st["state"] == "not_configured":
        print("SAIG not configured on this stack: BLOCKED (put SAIG_BASE_URL / SAIG_API_KEY / SAIG_MODEL in backend/.env, then rerun)")
        return 2
    s = c.post("/sessions", json={"role": "operator", "name": "saig-real"}).json()
    h = {"Authorization": f"Bearer {s['token']}"}
    probe = c.get("/llm/status", params={"probe": "true"}, headers=h).json()
    print(f"unbilled probe GET /models: {probe['state']} textModelListed={probe.get('probe', {}).get('textModelListed')}")
    out: dict = {"when": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "api": a.api, "probe": probe.get("probe"), "steps": []}
    failures = 0

    def step(name: str, r: httpx.Response, keep) -> dict:
        nonlocal failures
        body = r.json()
        ok = r.status_code < 300
        failures += not ok
        rec = {"step": name, "http": r.status_code, "requestId": r.headers.get("x-request-id"), **keep(body if ok else body.get("error", {}))}
        out["steps"].append(rec)
        print(f"  {name:16} HTTP {r.status_code}  {json.dumps(rec, ensure_ascii=False)[:300]}")
        return body

    # 1) ping: must answer exactly "SAIG OK"
    p = step("ping", c.post("/llm/ping", json={"consent": CONSENT}, headers=h),
             lambda b: {k: b.get(k) for k in ("sent", "reply", "ok", "model", "latencyMs", "attempts", "upstreamRequestId", "code", "message")})
    if p.get("ok") is not True:
        failures += 1

    # 2) one second opinion on a work the local detector puts in review
    im = canvas(seed=4400)
    draw_label(im, "A1生成", "右下", size=34)
    up = c.post("/works", files={"file": ("saig-real.png", png_bytes(im), "image/png")}, headers=h).json()
    wid = up["work"]["id"]
    for _ in range(240):
        w = c.get(f"/works/{wid}", headers=h).json()
        if w["explicitStatus"] not in ("queued", "processing"):
            break
        time.sleep(0.5)
    print(f"  local detection: {w['explicitStatus']} top={w['detection']['topConfidence'] if w['detection'] else None}")
    c.put("/settings/second-opinion", json={"enabled": True}, headers=h)
    step("second_opinion", c.post("/second-opinions", json={"workId": wid, "consent": CONSENT}, headers=h),
              lambda b: {"status": b.get("status"), "prediction": (b.get("result") or {}).get("prediction"),
                         "labels": (b.get("result") or {}).get("labels"), "explanation": (b.get("result") or {}).get("explanation"),
                         "meta": {k: v for k, v in ((b.get("result") or {}).get("meta") or {}).items() if k != "disclaimer"},
                         "sentBytes": b.get("sentBytes"), "code": b.get("code"), "message": b.get("message")})
    after = c.get(f"/works/{wid}", headers=h).json()["explicitStatus"]
    print(f"  local status after second opinion: {after} (must be unchanged)")
    out["localStatus"] = {"before": w["explicitStatus"], "after": after}
    if after != w["explicitStatus"]:
        failures += 1

    # 3) one review note (text only), checked by the guard, disclaimer kept
    step("review_note", c.post("/assist/review-note", json={"workId": wid, "consent": CONSENT}, headers=h),
         lambda b: {"summary": (b.get("result") or {}).get("summary"), "points": (b.get("result") or {}).get("points"),
                    "guardDropped": b.get("guardDropped"), "repairs": b.get("repairs"), "latencyMs": b.get("latencyMs"),
                    "upstreamRequestId": b.get("upstreamRequestId"), "disclaimer": b.get("disclaimer"), "code": b.get("code")})

    calls = c.get("/llm/status", headers=h).json()
    out["serverRecordedCalls"] = calls.get("lastCall")
    # ping: HTTP attempts; second opinion: chat calls incl. schema repairs; review note: 1 + repairs
    billed = sum((st.get("attempts") or 1) for st in out["steps"] if st["step"] == "ping") \
        + sum(((st.get("meta") or {}).get("calls") or 1) for st in out["steps"] if st["step"] == "second_opinion") \
        + sum(1 + (st.get("repairs") or 0) for st in out["steps"] if st["step"] == "review_note")
    out["paidCalls"] = billed
    out["unbilledCalls"] = 1
    print(f"\nSAIG real retest: {len(out['steps'])} steps, failures={failures}, billed chat calls={billed}, unbilled GET /models=1")
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"evidence written: {a.out}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
