"""Judge page API: public overview/fixtures, isolated demo spaces (load / reset),
a small synthetic blind run scored with a judge-supplied answer key (machine vs.
human reports, pending and failed kept in the denominator), cases and reports."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile

import pytest

from testkit import FIXTURES, assert_error, corrupt_png, drain, labelled_png, make_session, plain_png

pytestmark = pytest.mark.api


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def test_overview_is_public_and_complete(public):
    r = public.get("/judge/overview")
    assert r.status_code == 200
    o = r.json()
    assert o["caseNo"] == "#25" and o["product"] == "印核"
    assert sum(s["points"] for s in o["scoring"]) == 100
    assert any("去除" in x for x in o["redLines"])
    assert [s["minute"] for s in o["script"]] == ["0–1", "1–2", "2–3", "3–4", "4–5"]
    assert {"api", "database", "storage", "ocr", "metadataReader", "worker", "queue"} <= set(o["status"])
    assert o["status"]["api"]["env"] == "test"
    assert "示例分不是老师打分" in o["disclaimers"]
    assert {f["name"] for f in o["fixtures"]} == {"blind-20.zip", "authorized.png", "source-record.json", "cases.json"}
    assert all(s["state"] in ("done", "blocked", "not_done") for s in o["scope"])
    assert not any("answer" in f["name"] for f in o["fixtures"])


def test_public_fixtures_are_real_bytes(public):
    lst = public.get("/judge/fixtures").json()
    assert lst["answerKey"]["gated"] is True
    for item in lst["items"]:
        r = public.get(f"/judge/fixtures/{item['name']}")
        assert r.status_code == 200
        disk = (FIXTURES / item["name"]).read_bytes()
        assert r.content == disk and sha(r.content) == item["sha256"] == r.headers["x-content-sha256"]
        assert r.headers["content-type"].startswith(item["mime"])
    assert_error(public.get("/judge/fixtures/../../backend/app/main.py"), 404, "NOT_FOUND")
    assert_error(public.get("/judge/fixtures/secret.txt"), 404, "NOT_FOUND")
    with zipfile.ZipFile(io.BytesIO(public.get("/judge/fixtures/blind-20.zip").content)) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
    assert len(names) == 20 and all(n.endswith(".png") for n in names)
    assert not any("answer" in n.lower() or n.endswith(".csv") for n in names)


def test_answer_key_gated(public, operator, judge):
    assert_error(public.get("/judge/fixtures/answer-key.csv"), 403, "FORBIDDEN")
    assert_error(operator.get("/judge/fixtures/answer-key.csv"), 403, "FORBIDDEN")
    assert_error(judge.get("/judge/fixtures/answer-key.csv"), 409, "NOT_SEALED")


def test_cases_list_is_public(public, judge):
    items = public.get("/judge/cases").json()["items"]
    assert len(items) == 23 and [c["id"] for c in items] == [f"25-{i:02d}" for i in range(1, 24)]
    assert all(c["automated"] for c in items) and all(c["lastRun"] is None for c in items)
    assert {"input", "expected", "tag"} <= set(items[0])
    assert_error(judge.post("/judge/cases/25-99/run"), 404, "NOT_FOUND")


def test_report_json_and_csv(judge):
    r = judge.get("/judge/report")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    body = json.loads(r.content)
    assert body["caseNo"] == "#25" and body["headerNote"] == "示例分不是老师打分"
    assert body["environment"]["env"] == "test" and body["environment"]["demoCode"] == judge.demo_code
    assert body["summary"]["untested"] == 23 and body["summary"]["pass"] == 0
    c = judge.get("/judge/report?format=csv")
    assert c.status_code == 200 and c.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(c.content.decode("utf-8-sig"))))
    assert "示例分不是老师打分" in rows[0][0]
    assert rows[1][:5] == ["用例", "标签", "输入", "预期", "判定"]
    assert len(rows) == 2 + 23 and all(r[4] == "untested" for r in rows[2:])


# ------------------------------------------------------------------ demo space load / reset

def test_demo_load_and_reset_only_touch_this_demo(client):
    j1 = make_session(client, "judge", "评委甲")
    j2 = make_session(client, "judge", "评委乙")
    other = j2.upload_ok("other.png", plain_png(701))["work"]

    r = j1.post("/judge/demo/load")
    assert r.status_code == 201, r.text
    body = r.json()
    blind, auth = body["blindBatch"], body["authorizedBatch"]
    assert blind["kind"] == "blind" and len(blind["items"]) == 20 and all(i["outcome"] == "created" for i in blind["items"])
    assert blind["jobs"]["total"] == 20 and blind["progress"]["finished"] is False
    # authorized.png has the same bytes as one blind image: deduplicated, not stored twice
    assert auth["items"][0]["outcome"] == "duplicate"
    assert len(j1.get("/works").json()["items"]) == 20

    assert_error(j1.post("/judge/demo/reset", json={"confirm": "RESET"}), 400, "CONFIRMATION_REQUIRED")
    err = assert_error(j1.post("/judge/demo/reset", json={"confirm": f"RESET {j2.demo_code}"}), 400, "CONFIRMATION_REQUIRED")
    assert err["details"]["expected"] == f"RESET {j1.demo_code}"
    assert_error(j1.post("/judge/demo/reset", json={}), 422, "VALIDATION_ERROR")
    assert len(j1.get("/works").json()["items"]) == 20

    from testkit import db

    conn = db()
    try:
        files_dir = conn.execute("SELECT storage_path FROM works WHERE workspace_id=? LIMIT 1", (j1.workspace_id,)).fetchone()[0]
    finally:
        conn.close()
    from app import storage

    assert storage.absolute(files_dir).exists()

    ok = j1.post("/judge/demo/reset", json={"confirm": f"RESET {j1.demo_code}"})
    assert ok.status_code == 200, ok.text
    res = ok.json()
    assert res["reset"] is True and res["deleted"]["works"] == 20 and res["deleted"]["jobs"] == 20 and res["deleted"]["batches"] == 2
    assert j1.get("/works").json()["items"] == [] and j1.get("/batches").json()["items"] == []
    assert not storage.absolute(files_dir).exists()
    # the session itself survives (only its data is cleared) and can load again
    assert j1.get("/sessions/me").json()["demoCode"] == j1.demo_code
    # the other judge's demo space is untouched
    assert j2.work(other["id"])["sha256"] == other["sha256"]
    assert j2.get(f"/works/{other['id']}/file").status_code == 200


def test_demo_load_rate_limited(judge):
    for _ in range(6):
        assert judge.post("/judge/demo/load").status_code == 201
    r = judge.post("/judge/demo/load")
    assert_error(r, 429, "RATE_LIMITED")
    assert int(r.headers["retry-after"]) >= 1


def test_demo_quota(judge, settings, monkeypatch):
    monkeypatch.setattr(settings, "max_works_per_demo", 3)
    files = [("files", (f"q{i}.png", plain_png(710 + i), "image/png")) for i in range(4)]
    assert_error(judge.post("/judge/blind/import", files=files), 429, "QUOTA_EXCEEDED")
    assert judge.get("/works").json()["items"] == []   # whole import rolled back
    # and no original written before the quota hit is left on disk without a row
    from app import storage
    ws = judge.get("/sessions/me").json()["workspaceId"]
    originals = storage.ws_dir(ws) / "originals"
    assert not originals.exists() or list(originals.iterdir()) == []


# ------------------------------------------------------------------ synthetic blind run with a judge-supplied key

def test_small_blind_run_machine_vs_human_with_uploaded_key(judge):
    a = labelled_png(seed=720, text="AI生成", corner="右下")   # truth: visible, 右下
    b = plain_png(721, w=640, h=420)                           # truth: none; human marks it "uncertain" before sealing
    c = corrupt_png(plain_png(722))                            # truth: none; rejected at import -> failed
    files = [("files", ("A.png", a, "image/png")), ("files", ("B.png", b, "image/png")), ("files", ("C.png", c, "image/png"))]
    imp = judge.post("/judge/blind/import", files=files, data={"name": "小盲测"})
    assert imp.status_code == 201, imp.text
    batch = imp.json()
    assert batch["kind"] == "blind" and batch["rejected"] == 1
    assert_error(judge.post(f"/judge/blind/{batch['id']}/seal"), 409, "JOBS_PENDING")
    drain()
    wid = {i["uploadName"]: i["workId"] for i in batch["items"]}
    assert judge.post("/reviews", json={"workId": wid["B.png"], "decision": "uncertain", "reviewer": "评委"}).status_code == 201

    s = judge.post(f"/judge/blind/{batch['id']}/seal")
    assert s.status_code == 201, s.text
    seal = s.json()
    items = {i["uploadName"]: i for i in seal["payload"]["items"]}
    assert items["A.png"]["sha256"] == sha(a) and items["B.png"]["sha256"] == sha(b) and items["C.png"]["sha256"] is None
    assert items["A.png"]["machine"]["prediction"] == "visible" and items["A.png"]["machine"]["location"] == "右下"
    assert items["B.png"]["machine"]["prediction"] == "absent" and items["B.png"]["human"]["prediction"] == "pending"
    assert items["C.png"]["machine"]["prediction"] == "failed"
    assert_error(judge.post(f"/judge/blind/{batch['id']}/seal"), 409, "ALREADY_SEALED")
    assert_error(judge.post("/reviews", json={"workId": wid["A.png"], "decision": "absent", "reviewer": "评委"}), 409, "ALREADY_SEALED")

    key = ("id,visible,expectedLocation,sha256\n"
           f"A.png,1,右下,{sha(a)}\nB.png,0,,{sha(b)}\nC.png,0,,{sha(c)}\n").encode("utf-8")
    sc = judge.post(f"/judge/seals/{seal['id']}/score", files={"answer": ("my-key.csv", key, "text/csv")})
    assert sc.status_code == 201, sc.text
    rep = sc.json()["report"]
    assert sc.json()["answerSource"] == "uploaded:my-key.csv" and sc.json()["answerSha256"] == sha(key)
    m, h = rep["machine"], rep["human"]
    assert m["denominator"] == h["denominator"] == 3
    assert m["counts"] == {"TP": 1, "TN": 1, "FP": 0, "FN": 0, "pending": 0, "failed": 1} and m["correct"] == 2
    assert h["counts"] == {"TP": 1, "TN": 0, "FP": 0, "FN": 0, "pending": 1, "failed": 1} and h["correct"] == 1
    assert m["locationCorrect"] == 1 and rep["rejectedAtImport"] == ["C.png"]
    assert rep["sealSha256"] == seal["payloadSha256"]
    assert len(judge.get("/judge/scores").json()["items"]) == 1
    bad = judge.post(f"/judge/seals/{seal['id']}/score", files={"answer": ("bad.csv", b"id,visible\nx,2\n", "text/csv")})
    assert_error(bad, 422, "VALIDATION_ERROR")


def test_uploaded_key_with_hand_written_locations_is_normalized(judge):
    """A teacher's key says "居中" / "左上角" while the detector reports "中央" / "左上": same place, scored as such."""
    from testkit import canvas, draw_label, png_bytes
    im = canvas(seed=740)
    draw_label(im, "AI生成", "中央", size=40)
    centre = png_bytes(im)
    corner = labelled_png(seed=741, text="AI生成", corner="左上")
    files = [("files", ("P1.png", centre, "image/png")), ("files", ("P2.png", corner, "image/png"))]
    imp = judge.post("/judge/blind/import", files=files, data={"name": "位置写法"})
    assert imp.status_code == 201, imp.text
    drain()
    seal = judge.post(f"/judge/blind/{imp.json()['id']}/seal").json()
    locs = {i["uploadName"]: i["machine"]["location"] for i in seal["payload"]["items"]}
    assert locs == {"P1.png": "中央", "P2.png": "左上"}          # the sealed prediction itself is untouched
    key = ("id,visible,expectedLocation,sha256\n"
           f"P1.png,1,居中,{sha(centre)}\nP2.png,1,左上角,{sha(corner)}\n").encode("utf-8")
    rep = judge.post(f"/judge/seals/{seal['id']}/score", files={"answer": ("teacher.csv", key, "text/csv")}).json()["report"]
    m = rep["machine"]
    assert m["counts"]["TP"] == 2 and (m["locationChecked"], m["locationCorrect"]) == (2, 2)
    assert {r["truthLocation"]: r["truthLocationNormalized"] for r in m["rows"]} == {"居中": "中央", "左上角": "左上"}
    assert "居中" in m["locationRule"]


def test_blind_import_validation_and_non_blind_seal(judge):
    assert_error(judge.post("/judge/blind/import", files=[("files", ("empty.zip", _empty_zip(), "application/zip"))]), 422, "VALIDATION_ERROR")
    up = judge.upload_ok("normal.png", plain_png(730))
    assert_error(judge.post(f"/judge/blind/{up['batchId']}/seal"), 422, "VALIDATION_ERROR")
    assert_error(judge.post("/judge/blind/bat_missing/seal"), 404, "NOT_FOUND")


def _empty_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("readme/", "")
    return buf.getvalue()
