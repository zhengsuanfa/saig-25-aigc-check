"""Detection worker: a separate process that drains the jobs table.

    python -m app.worker            # loop until SIGTERM
    python -m app.worker --once     # drain the queue then exit

Recoverable: on start and periodically, jobs whose lease expired (worker crash)
are re-queued; retries use exponential backoff; cancellation is honoured
between OCR passes and before results are stored.
"""
from __future__ import annotations

import json
import os
import signal
import socket
import sqlite3
import sys
import threading
import time

from . import jobs, storage
from .config import get_settings
from .db import connect, migrate, one
from .detect.detector import detect_image
from .imaging import open_rgb
from .util import new_id, now_iso, sha256_bytes

_stop = threading.Event()
_fault_lock = threading.Lock()


class Cancelled(Exception):
    pass


def _maybe_inject_fault() -> None:
    """Test-only fault injection (YINHE_ENV=test): YINHE_TEST_FAULTS=ocr_error:N fails the next N OCR runs."""
    s = get_settings()
    spec = os.environ.get("YINHE_TEST_FAULTS", "")
    if s.env != "test" or not spec.startswith("ocr_error:"):
        return
    with _fault_lock:
        n = int(spec.split(":", 1)[1] or 0)
        if n > 0:
            os.environ["YINHE_TEST_FAULTS"] = f"ocr_error:{n - 1}"
            raise RuntimeError("injected OCR failure (test environment only)")


def process_detect(conn: sqlite3.Connection, job: dict) -> str:
    work = one(conn, "SELECT * FROM works WHERE id=?", (job["work_id"],))
    if work is None:
        jobs.fail(conn, job, "NOT_FOUND", "work deleted", retryable=False)
        return "failed"
    path = storage.absolute(work["storage_path"])
    try:
        data = path.read_bytes()
    except OSError as exc:
        jobs.fail(conn, job, "STORAGE_ERROR", str(exc), retryable=True)
        return "failed"
    if sha256_bytes(data) != work["sha256"]:
        jobs.fail(conn, job, "INTEGRITY_ERROR", "stored original no longer matches its SHA-256", retryable=False)
        return "failed"
    try:
        img = open_rgb(data)
    except Exception as exc:
        jobs.fail(conn, job, "DECODE_FAILED", f"{type(exc).__name__}: {exc}", retryable=False)
        return "failed"

    stop_hb = threading.Event()
    cancelled = threading.Event()

    def beat() -> None:
        hb_conn = connect()
        try:
            while not stop_hb.wait(2.0):
                if not jobs.heartbeat(hb_conn, job["id"]):
                    cancelled.set()
        finally:
            hb_conn.close()

    hb = threading.Thread(target=beat, daemon=True)
    hb.start()
    try:
        _maybe_inject_fault()
        result = detect_image(img)
    except Exception as exc:
        stop_hb.set()
        status = jobs.fail(conn, job, "UPSTREAM_FAILED", f"OCR engine error: {type(exc).__name__}: {exc}", retryable=True)
        return status
    finally:
        stop_hb.set()
        hb.join(timeout=5)
    row = one(conn, "SELECT cancel_requested FROM jobs WHERE id=?", (job["id"],))
    if cancelled.is_set() or (row and row["cancel_requested"]):
        conn.execute("UPDATE jobs SET status='cancelled', finished_at=? WHERE id=?", (now_iso(), job["id"]))
        return "cancelled"
    det_id = new_id("det")
    conn.execute(
        "INSERT INTO detections (id, workspace_id, work_id, job_id, image_sha256, engine, engine_version, status, location, top_confidence, reason, candidates_json, lines_json, passes_json, elapsed_ms, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (det_id, work["workspace_id"], work["id"], job["id"], work["sha256"], result.engine, result.engine_version,
         result.status, result.location, result.top_confidence, result.reason,
         json.dumps(result.candidates, ensure_ascii=False), json.dumps(result.lines, ensure_ascii=False),
         json.dumps(result.passes), result.elapsed_ms, now_iso()),
    )
    jobs.succeed(conn, job["id"], det_id)
    return "succeeded"


def run_one(conn: sqlite3.Connection, worker_id: str) -> bool:
    job = jobs.claim(conn, worker_id)
    if job is None:
        return False
    if job["kind"] == "detect":
        process_detect(conn, job)
    else:  # unknown kinds fail loudly
        jobs.fail(conn, job, "UNKNOWN_KIND", job["kind"], retryable=False)
    return True


def drain(conn: sqlite3.Connection, worker_id: str = "inline", max_jobs: int = 10_000, wait_backoff: bool = True) -> int:
    """Process until the queue is empty (used by tests and --once). Waits out retry backoff."""
    n = 0
    while n < max_jobs:
        if run_one(conn, worker_id):
            n += 1
            continue
        pending = one(conn, "SELECT MIN(next_run_at) AS t FROM jobs WHERE status='queued' AND cancel_requested=0")
        if wait_backoff and pending and pending["t"]:
            time.sleep(0.25)
            continue
        break
    return n


def main() -> None:
    s = get_settings()
    conn = connect()
    migrate(conn)
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    conn.execute(
        "INSERT OR REPLACE INTO worker_heartbeats (worker_id, pid, started_at, seen_at) VALUES (?,?,?,?)",
        (worker_id, os.getpid(), now_iso(), now_iso()),
    )
    from .detect import ocr

    ocr.get_engine()  # warm model before taking jobs
    signal.signal(signal.SIGTERM, lambda *_: _stop.set())
    signal.signal(signal.SIGINT, lambda *_: _stop.set())
    once = "--once" in sys.argv
    print(f"[worker] {worker_id} env={s.env} db={s.db_path}", flush=True)
    last_maint = 0.0
    while not _stop.is_set():
        conn.execute("UPDATE worker_heartbeats SET seen_at=? WHERE worker_id=?", (now_iso(), worker_id))
        if time.monotonic() - last_maint > 10:
            recovered = jobs.recover_expired(conn, s.job_lease_seconds)
            if recovered:
                print(f"[worker] re-queued {recovered} job(s) with expired lease", flush=True)
            storage.purge_temp()
            last_maint = time.monotonic()
        did = run_one(conn, worker_id)
        if not did:
            if once:
                break
            _stop.wait(0.3)
    conn.execute("DELETE FROM worker_heartbeats WHERE worker_id=?", (worker_id,))
    print("[worker] stopped", flush=True)


if __name__ == "__main__":
    main()
