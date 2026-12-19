"""DB-backed job queue + worker: retry with exponential backoff (test-only fault
injection), failure after max attempts, manual retry, cancellation (queued and
running), lease-expiry recovery, and persistence across an app restart."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from app import jobs, worker
from app.util import now_iso, parse_iso

from testkit import BACKEND_DIR, assert_error, db, drain, labelled_png, make_session, plain_png

pytestmark = pytest.mark.integration


def _job(conn, job_id: str) -> dict:
    row = conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(row)


def _delay_seconds(job: dict) -> float:
    return (parse_iso(job["next_run_at"]) - parse_iso(now_iso())).total_seconds()


def _make_due(conn, job_id: str) -> None:
    """Simulate the clock passing the backoff (instead of sleeping 4+ s)."""
    conn.execute("UPDATE jobs SET next_run_at=? WHERE id=?", (now_iso(-0.01), job_id))


def test_fault_injection_is_test_env_only(settings, monkeypatch):
    monkeypatch.setenv("YINHE_TEST_FAULTS", "ocr_error:1")
    monkeypatch.setattr(settings, "env", "dev")
    worker._maybe_inject_fault()               # no-op outside the test env
    assert os.environ["YINHE_TEST_FAULTS"] == "ocr_error:1"
    monkeypatch.setattr(settings, "env", "test")
    with pytest.raises(RuntimeError, match="injected"):
        worker._maybe_inject_fault()
    assert os.environ["YINHE_TEST_FAULTS"] == "ocr_error:0"


def test_retry_with_backoff_then_success(operator, monkeypatch):
    monkeypatch.setenv("YINHE_TEST_FAULTS", "ocr_error:1")
    up = operator.upload_ok("retry.png", plain_png(601))
    conn = db()
    try:
        assert worker.run_one(conn, "w-test") is True
        j = _job(conn, up["jobId"])
        assert j["status"] == "queued" and j["attempts"] == 1 and j["error_code"] == "UPSTREAM_FAILED"
        assert "injected OCR failure" in j["error_message"]
        assert 1.5 <= _delay_seconds(j) <= 2.1          # BACKOFF_BASE ** 1
        assert worker.run_one(conn, "w-test") is False  # not due yet: backoff is honoured
    finally:
        conn.close()
    assert drain() == 1                                  # the real drain loop waits the ~2 s out
    jj = operator.get(f"/jobs/{up['jobId']}").json()
    assert jj["status"] == "succeeded" and jj["attempts"] == 2 and jj["errorCode"] is None and jj["resultId"]
    assert operator.work(up["work"]["id"])["explicitStatus"] == "not_detected"


def test_exponential_backoff_failure_and_manual_retry(operator, monkeypatch):
    monkeypatch.setenv("YINHE_TEST_FAULTS", "ocr_error:3")
    up = operator.upload_ok("fail.png", labelled_png(seed=602, text="AI生成", corner="左上"))
    jid = up["jobId"]
    conn = db()
    try:
        worker.run_one(conn, "w-test")
        j1 = _job(conn, jid)
        assert (j1["status"], j1["attempts"]) == ("queued", 1) and 1.5 <= _delay_seconds(j1) <= 2.1
        _make_due(conn, jid)
        worker.run_one(conn, "w-test")
        j2 = _job(conn, jid)
        assert (j2["status"], j2["attempts"]) == ("queued", 2) and 3.5 <= _delay_seconds(j2) <= 4.1   # 2 ** 2
        _make_due(conn, jid)
        worker.run_one(conn, "w-test")
        j3 = _job(conn, jid)
        assert (j3["status"], j3["attempts"], j3["error_code"]) == ("failed", 3, "UPSTREAM_FAILED") and j3["finished_at"]
    finally:
        conn.close()
    w = operator.work(up["work"]["id"])
    assert w["explicitStatus"] == "failed" and w["detection"] is None    # failure is not "not detected"
    b = operator.get(f"/batches/{up['batchId']}").json()
    assert b["jobs"]["failed"] == 1 and b["progress"]["finished"] is True
    assert operator.get("/works?status=failed").json()["items"][0]["id"] == w["id"]

    r = operator.post(f"/jobs/{jid}/retry")
    assert r.status_code == 201
    new = r.json()
    assert new["id"] != jid and new["status"] == "queued" and new["attempts"] == 0 and new["workId"] == w["id"]
    assert os.environ["YINHE_TEST_FAULTS"] == "ocr_error:0"
    assert drain() == 1
    w2 = operator.work(w["id"])
    assert w2["explicitStatus"] == "detected" and w2["detection"]["location"] == "左上"
    assert_error(operator.post(f"/jobs/{new['id']}/retry"), 409, "JOB_NOT_RETRYABLE")


def test_cancel_queued_job_then_retry(operator):
    up = operator.upload_ok("cancel.png", plain_png(603))
    r = operator.post(f"/jobs/{up['jobId']}/cancel")
    assert r.status_code == 200 and r.json()["result"] == "cancelled" and r.json()["job"]["status"] == "cancelled"
    assert drain() == 0                                  # cancelled jobs are never claimed
    assert operator.work(up["work"]["id"])["explicitStatus"] == "cancelled"
    again = operator.post(f"/jobs/{up['jobId']}/cancel").json()
    assert again["result"] == "cancelled"
    rr = operator.post(f"/jobs/{up['jobId']}/retry")
    assert rr.status_code == 201
    assert drain() == 1
    assert operator.work(up["work"]["id"])["explicitStatus"] == "not_detected"
    assert_error(operator.get("/jobs/job_does_not_exist"), 404, "NOT_FOUND")


def test_cancel_while_running_is_honoured(operator):
    up = operator.upload_ok("running.png", plain_png(604))
    conn = db()
    try:
        job = jobs.claim(conn, "w-test")
        assert job["id"] == up["jobId"] and job["status"] == "running" and job["attempts"] == 1
        r = operator.post(f"/jobs/{job['id']}/cancel")
        assert r.json()["result"] == "cancel_requested" and r.json()["job"]["cancelRequested"] is True
        assert worker.process_detect(conn, job) == "cancelled"
        assert conn.execute("SELECT COUNT(*) FROM detections WHERE work_id=?", (up["work"]["id"],)).fetchone()[0] == 0
    finally:
        conn.close()
    assert operator.get(f"/jobs/{up['jobId']}").json()["status"] == "cancelled"


def test_lease_expiry_recovery(client):
    a = make_session(client, "operator", "lease")
    stale = a.upload_ok("stale.png", plain_png(605))
    alive = a.upload_ok("alive.png", plain_png(606))
    conn = db()
    try:
        j1 = jobs.claim(conn, "crashed-worker")
        j2 = jobs.claim(conn, "live-worker")
        assert {j1["id"], j2["id"]} == {stale["jobId"], alive["jobId"]}
        conn.execute("UPDATE jobs SET heartbeat_at=? WHERE id=?", (now_iso(-120), j1["id"]))   # worker died 2 min ago
        assert jobs.recover_expired(conn, lease_seconds=60) == 1
        r1, r2 = _job(conn, j1["id"]), _job(conn, j2["id"])
        assert r1["status"] == "queued" and r1["worker_id"] is None and r1["error_code"] == "WORKER_LOST"
        assert r2["status"] == "running" and r2["worker_id"] == "live-worker"
        assert jobs.recover_expired(conn, lease_seconds=60) == 0
        assert worker.process_detect(conn, j2) == "succeeded"
    finally:
        conn.close()
    assert drain() == 1
    for up in (stale, alive):
        j = a.get(f"/jobs/{up['jobId']}").json()
        assert j["status"] == "succeeded", j
        assert a.work(up["work"]["id"])["explicitStatus"] == "not_detected"


def test_integrity_check_refuses_tampered_original(operator, settings):
    up = operator.upload_ok("integrity.png", plain_png(607))
    path = settings.store_dir / operator.workspace_id / "originals" / f"{up['work']['sha256']}.png"
    original = path.read_bytes()
    path.chmod(0o644)
    path.write_bytes(plain_png(608))
    try:
        assert drain() == 1
        j = operator.get(f"/jobs/{up['jobId']}").json()
        assert j["status"] == "failed" and j["errorCode"] == "INTEGRITY_ERROR"
    finally:
        path.write_bytes(original)
        path.chmod(0o444)


def test_restart_persistence_in_a_new_process(client):
    """Data written through one app instance is visible to a brand-new interpreter that
    re-creates the app from the same database and file store."""
    a = make_session(client, "operator", "restart")
    up = a.upload_ok("persist.png", labelled_png(seed=609, text="AI生成", corner="右下"))
    drain()
    w = a.work(up["work"]["id"])
    art = a.post("/metadata/write-copy", json={"workId": w["id"], "Label": "1", "ContentProducer": "RESTART", "ProduceID": "R-1",
                                                "rightsConfirmed": True, "authorizationBasis": "pytest", "operator": "QA"}).json()["artifact"]
    code = r"""
import json, sys
from fastapi.testclient import TestClient
from app.db import connect, migrate
conn = connect(); applied = migrate(conn); conn.close()
from app.main import create_app
c = TestClient(create_app())
h = {"Authorization": "Bearer " + sys.argv[1]}
w = c.get("/api/v1/works/" + sys.argv[2], headers=h).json()
dl = c.get("/api/v1/artifacts/" + sys.argv[3] + "/download", headers=h)
print(json.dumps({"applied": applied, "status": w["explicitStatus"], "location": w["detection"]["location"],
                  "detId": w["detection"]["id"], "sha": w["sha256"], "artSha": dl.headers.get("x-content-sha256"),
                  "artStatus": dl.status_code, "works": len(c.get("/api/v1/works", headers=h).json()["items"])}))
"""
    env = {**os.environ, "PYTHONPATH": str(BACKEND_DIR)}
    out = subprocess.run([sys.executable, "-c", code, a.token, w["id"], art["id"]], cwd=str(BACKEND_DIR), env=env,
                         capture_output=True, text=True, timeout=180)
    assert out.returncode == 0, out.stderr[-2000:]
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert got == {"applied": [], "status": "detected", "location": "右下", "detId": w["detection"]["id"], "sha": w["sha256"],
                   "artSha": art["sha256"], "artStatus": 200, "works": 1}
