"""Shared request helpers: audit log, idempotency, serialisers."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any, Callable

from fastapi import Request
from fastapi.responses import JSONResponse

from .auth import Principal
from .db import one, rows
from .errors import ApiError
from .util import now_iso

SENSITIVE_KEYS = {"token", "authorization", "contact", "password"}


def redact(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: ("***" if k.lower() in SENSITIVE_KEYS else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact(x) for x in obj]
    return obj


def audit(conn: sqlite3.Connection, request: Request | None, p: Principal | None, action: str, target_type: str | None = None, target_id: str | None = None, detail: dict | None = None) -> None:
    conn.execute(
        "INSERT INTO audit (workspace_id, role, action, target_type, target_id, request_id, detail_json, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (p.workspace_id if p else None, p.role if p else None, action, target_type, target_id,
         getattr(request.state, "request_id", None) if request else None,
         json.dumps(redact(detail or {}), ensure_ascii=False), now_iso()),
    )


def idempotent(conn: sqlite3.Connection, request: Request, p: Principal, endpoint: str, body_digest: str, fn: Callable[[], tuple[int, dict]]) -> JSONResponse:
    key = request.headers.get("idempotency-key")
    if not key:
        status, body = fn()
        return JSONResponse(body, status_code=status)
    if len(key) > 128:
        raise ApiError("VALIDATION_ERROR", "Idempotency-Key 过长")
    scoped = f"{key}:{body_digest}"
    prev = one(conn, "SELECT * FROM idempotency_keys WHERE workspace_id=? AND key=? AND endpoint=?", (p.workspace_id, key, endpoint))
    if prev:
        stored = prev["response"]
        if stored.get("_digest") != body_digest:
            raise ApiError("IDEMPOTENCY_MISMATCH", details={"key": key})
        body = {k: v for k, v in stored.items() if k != "_digest"}
        resp = JSONResponse(body, status_code=prev["status_code"])
        resp.headers["Idempotent-Replay"] = "true"
        return resp
    status, body = fn()
    if status < 400:
        conn.execute(
            "INSERT OR IGNORE INTO idempotency_keys (workspace_id, key, endpoint, status_code, response_json, created_at) VALUES (?,?,?,?,?,?)",
            (p.workspace_id, key, endpoint, status, json.dumps({**body, "_digest": body_digest}, ensure_ascii=False), now_iso()),
        )
    del scoped
    return JSONResponse(body, status_code=status)


def digest(*parts: bytes | str) -> str:
    h = hashlib.sha256()
    for part in parts:
        h.update(part if isinstance(part, bytes) else part.encode())
        h.update(b"\x00")
    return h.hexdigest()


# ---------- serialisers ----------

def detection_out(d: dict | None, with_lines: bool = False) -> dict | None:
    if d is None:
        return None
    out = {
        "id": d["id"], "workId": d["work_id"], "jobId": d["job_id"], "imageSha256": d["image_sha256"],
        "engine": d["engine"], "engineVersion": d["engine_version"], "status": d["status"],
        "location": d["location"], "topConfidence": d["top_confidence"], "reason": d["reason"],
        "candidates": d["candidates"], "passes": d["passes"], "elapsedMs": d["elapsed_ms"], "createdAt": d["created_at"],
    }
    if with_lines:
        out["lines"] = d["lines"]
    return out


def review_out(r: dict | None) -> dict | None:
    if r is None:
        return None
    return {"id": r["id"], "workId": r["work_id"], "detectionId": r["detection_id"], "decision": r["decision"],
            "bbox": r["bbox"], "text": r["text"], "location": r["location"], "reviewer": r["reviewer"],
            "note": r["note"], "createdAt": r["created_at"]}


def job_out(j: dict | None) -> dict | None:
    if j is None:
        return None
    return {"id": j["id"], "kind": j["kind"], "workId": j["work_id"], "batchId": j["batch_id"], "status": j["status"],
            "attempts": j["attempts"], "maxAttempts": j["max_attempts"], "nextRunAt": j["next_run_at"],
            "cancelRequested": bool(j["cancel_requested"]), "errorCode": j["error_code"], "errorMessage": j["error_message"],
            "resultId": j["result_id"], "createdAt": j["created_at"], "startedAt": j["started_at"], "finishedAt": j["finished_at"]}


def effective_status(det: dict | None, rev: dict | None, job: dict | None) -> str:
    if rev is not None and (det is None or rev["created_at"] >= det["created_at"]):
        return {"present": "confirmed_present", "absent": "confirmed_absent", "uncertain": "review"}[rev["decision"]]
    if job is not None and (det is None or job["created_at"] > det["created_at"]):
        if job["status"] in ("queued", "running"):
            return "queued" if job["status"] == "queued" else "processing"
        if job["status"] == "failed":
            return "failed"
        if job["status"] == "cancelled":
            return "cancelled"
    if det is not None:
        return det["status"]
    return "queued"


def work_out(conn: sqlite3.Connection, w: dict, detail: bool = False) -> dict:
    det = one(conn, "SELECT * FROM detections WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
    rev = one(conn, "SELECT * FROM reviews WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
    job = one(conn, "SELECT * FROM jobs WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
    src = one(conn, "SELECT id, source_category, registrant, registered_on FROM sources WHERE work_id=?", (w["id"],))
    arts = one(conn, "SELECT COUNT(*) AS n FROM artifacts WHERE work_id=?", (w["id"],))
    status = effective_status(det, rev, job)
    out = {
        "id": w["id"], "code": w["code"], "originalName": w["original_name"], "sha256": w["sha256"], "mime": w["mime"],
        "format": w["format"], "width": w["width"], "height": w["height"], "sizeBytes": w["size_bytes"],
        "createdAt": w["created_at"], "implicit": w["implicit"],
        "explicitStatus": status,
        "detection": detection_out(det),
        "review": review_out(rev),
        "job": job_out(job),
        "source": ({"id": src["id"], "sourceCategory": src["source_category"], "registrant": src["registrant"], "registeredOn": src["registered_on"]} if src else None),
        "artifactCount": arts["n"] if arts else 0,
        "fileUrl": f"/api/v1/works/{w['id']}/file",
    }
    if detail:
        out["detections"] = [detection_out(d) for d in rows(conn, "SELECT * FROM detections WHERE work_id=? ORDER BY created_at DESC LIMIT 10", (w["id"],))]
        out["reviews"] = [review_out(r) for r in rows(conn, "SELECT * FROM reviews WHERE work_id=? ORDER BY created_at DESC", (w["id"],))]
        out["detection"] = detection_out(det, with_lines=True)
    return out


def artifact_out(a: dict) -> dict:
    return {"id": a["id"], "workId": a["work_id"], "parentArtifactId": a["parent_artifact_id"], "kind": a["kind"],
            "filename": a["filename"], "mime": a["mime"], "sha256": a["sha256"], "sourceSha256": a["source_sha256"],
            "sizeBytes": a["size_bytes"], "params": a["params"], "authorization": a["authorization"],
            "createdAt": a["created_at"], "downloadUrl": f"/api/v1/artifacts/{a['id']}/download"}
