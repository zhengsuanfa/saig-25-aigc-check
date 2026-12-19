"""Database-backed job queue with leases, retries with exponential backoff,
cancellation and crash recovery (expired leases are re-queued)."""
from __future__ import annotations

import sqlite3

from .db import one, tx
from .util import new_id, now_iso

BACKOFF_BASE = 2.0  # seconds: 2, 4, 8 ...


def enqueue(conn: sqlite3.Connection, workspace_id: str, kind: str, work_id: str, batch_id: str | None = None, max_attempts: int = 3) -> str:
    job_id = new_id("job")
    ts = now_iso()
    conn.execute(
        "INSERT INTO jobs (id, workspace_id, kind, work_id, batch_id, status, attempts, max_attempts, next_run_at, created_at) VALUES (?,?,?,?,?,'queued',0,?,?,?)",
        (job_id, workspace_id, kind, work_id, batch_id, max_attempts, ts, ts),
    )
    return job_id


def recover_expired(conn: sqlite3.Connection, lease_seconds: int) -> int:
    """Re-queue jobs whose worker stopped heart-beating (crash / kill -9)."""
    cutoff = now_iso(-lease_seconds)
    with tx(conn):
        cur = conn.execute(
            "UPDATE jobs SET status='queued', worker_id=NULL, error_code='WORKER_LOST', error_message='worker lease expired; re-queued', next_run_at=? "
            "WHERE status='running' AND (heartbeat_at IS NULL OR heartbeat_at < ?)",
            (now_iso(), cutoff),
        )
    return cur.rowcount


def claim(conn: sqlite3.Connection, worker_id: str) -> dict | None:
    with tx(conn):
        row = one(
            conn,
            "SELECT * FROM jobs WHERE status='queued' AND next_run_at <= ? AND cancel_requested = 0 ORDER BY next_run_at, created_at LIMIT 1",
            (now_iso(),),
        )
        if row is None:
            return None
        ts = now_iso()
        conn.execute(
            "UPDATE jobs SET status='running', attempts=attempts+1, worker_id=?, heartbeat_at=?, started_at=COALESCE(started_at, ?) WHERE id=? AND status='queued'",
            (worker_id, ts, ts, row["id"]),
        )
    return one(conn, "SELECT * FROM jobs WHERE id=?", (row["id"],))


def heartbeat(conn: sqlite3.Connection, job_id: str) -> bool:
    """Returns False if cancellation was requested."""
    conn.execute("UPDATE jobs SET heartbeat_at=? WHERE id=? AND status='running'", (now_iso(), job_id))
    row = one(conn, "SELECT cancel_requested FROM jobs WHERE id=?", (job_id,))
    return bool(row) and not row["cancel_requested"]


def succeed(conn: sqlite3.Connection, job_id: str, result_id: str) -> None:
    conn.execute(
        "UPDATE jobs SET status='succeeded', result_id=?, finished_at=?, error_code=NULL, error_message=NULL WHERE id=?",
        (result_id, now_iso(), job_id),
    )


def fail(conn: sqlite3.Connection, job: dict, code: str, message: str, retryable: bool) -> str:
    attempts = job["attempts"]
    if retryable and attempts < job["max_attempts"]:
        delay = BACKOFF_BASE ** attempts
        conn.execute(
            "UPDATE jobs SET status='queued', worker_id=NULL, error_code=?, error_message=?, next_run_at=? WHERE id=?",
            (code, message[:500], now_iso(delay), job["id"]),
        )
        return "queued"
    conn.execute(
        "UPDATE jobs SET status='failed', error_code=?, error_message=?, finished_at=? WHERE id=?",
        (code, message[:500], now_iso(), job["id"]),
    )
    return "failed"


def cancel(conn: sqlite3.Connection, job_id: str) -> str:
    with tx(conn):
        row = one(conn, "SELECT status FROM jobs WHERE id=?", (job_id,))
        if row is None:
            return "missing"
        if row["status"] == "queued":
            conn.execute("UPDATE jobs SET status='cancelled', cancel_requested=1, finished_at=? WHERE id=?", (now_iso(), job_id))
            return "cancelled"
        if row["status"] == "running":
            conn.execute("UPDATE jobs SET cancel_requested=1 WHERE id=?", (job_id,))
            return "cancel_requested"
        return row["status"]


def retry(conn: sqlite3.Connection, job: dict) -> str:
    """Manual retry of a failed/cancelled job: creates a fresh job for the same work."""
    return enqueue(conn, job["workspace_id"], job["kind"], job["work_id"], job["batch_id"], job["max_attempts"])
