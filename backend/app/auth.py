"""Roles and workspace ownership.

* public   : no token. Health, readiness, judge overview, public fixtures only.
* operator : product user. Owns one workspace; all reads/writes are scoped to it.
* judge    : demo session. Owns an isolated demo workspace; may reset only it.
* admin    : YINHE_ADMIN_TOKEN from env. Maintenance endpoints; never exposed in the UI.

Tokens are random 32-byte values returned once; only their SHA-256 is stored.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass

from fastapi import Depends, Request

from .config import get_settings
from .db import one
from .errors import ApiError
from .util import new_id, now_iso


@dataclass
class Principal:
    role: str
    workspace_id: str | None
    token_id: str | None
    workspace_kind: str | None = None
    demo_code: str | None = None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(conn: sqlite3.Connection, role: str, name: str) -> dict:
    assert role in ("operator", "judge")
    ws_id = new_id("ws")
    kind = "operator" if role == "operator" else "demo"
    demo_code = ("D-" + secrets.token_hex(3).upper()) if kind == "demo" else None
    token = secrets.token_urlsafe(32)
    ts = now_iso()
    conn.execute("INSERT INTO workspaces (id, name, kind, demo_code, created_at) VALUES (?,?,?,?,?)", (ws_id, name, kind, demo_code, ts))
    conn.execute(
        "INSERT INTO tokens (id, token_hash, role, workspace_id, label, created_at) VALUES (?,?,?,?,?,?)",
        (new_id("tok"), hash_token(token), role, ws_id, name, ts),
    )
    return {"token": token, "role": role, "workspaceId": ws_id, "workspaceName": name, "workspaceKind": kind, "demoCode": demo_code}


def principal_from_request(request: Request) -> Principal:
    header = request.headers.get("authorization", "")
    if not header:
        return Principal("public", None, None)
    if not header.lower().startswith("bearer "):
        raise ApiError("UNAUTHENTICATED", "Authorization 头格式应为 Bearer <token>")
    token = header[7:].strip()
    s = get_settings()
    if s.admin_token and hmac.compare_digest(token, s.admin_token):
        return Principal("admin", None, None)
    conn = request.state.db
    row = one(
        conn,
        "SELECT t.id, t.role, t.workspace_id, t.expires_at, w.kind, w.demo_code FROM tokens t JOIN workspaces w ON w.id = t.workspace_id WHERE t.token_hash = ?",
        (hash_token(token),),
    )
    if row is None:
        raise ApiError("UNAUTHENTICATED", "令牌无效或所属演示空间已被重置")
    if row["expires_at"] and row["expires_at"] < now_iso():
        raise ApiError("UNAUTHENTICATED", "令牌已过期")
    return Principal(row["role"], row["workspace_id"], row["id"], row["kind"], row["demo_code"])


def current(request: Request) -> Principal:
    p = getattr(request.state, "principal", None)
    if p is None:
        p = principal_from_request(request)
        request.state.principal = p
    return p


def require_member(p: Principal = Depends(current)) -> Principal:
    """Operator or judge with a workspace: may read/write inside it."""
    if p.role == "public":
        raise ApiError("UNAUTHENTICATED", "此操作需要会话令牌（产品会话或评委演示会话）")
    if p.role == "admin" or p.workspace_id is None:
        raise ApiError("FORBIDDEN", "管理令牌不能代替工作区成员执行业务写入")
    return p


def require_judge(p: Principal = Depends(require_member)) -> Principal:
    if p.role != "judge":
        raise ApiError("FORBIDDEN", "仅评委演示会话可执行此操作")
    return p


def require_admin(p: Principal = Depends(current)) -> Principal:
    if p.role == "public":
        raise ApiError("UNAUTHENTICATED", "需要管理令牌")
    if p.role != "admin":
        raise ApiError("FORBIDDEN", "需要管理令牌")
    return p


def owned(conn: sqlite3.Connection, table: str, obj_id: str, p: Principal) -> dict:
    """Fetch a row by id that must belong to the principal's workspace, else 404 (no existence leak)."""
    assert table in {"works", "batches", "jobs", "detections", "reviews", "artifacts", "metadata_readbacks", "sources", "evidence", "exports", "seals", "scores", "case_runs", "assist_threads", "second_opinions"}
    row = one(conn, f"SELECT * FROM {table} WHERE id = ?", (obj_id,))
    if row is None or row["workspace_id"] != p.workspace_id:
        raise ApiError("NOT_FOUND", details={"resource": table, "id": obj_id})
    return row


class RateLimiter:
    """Fixed-window in-memory limiter keyed by (bucket, client)."""

    def __init__(self) -> None:
        self._hits: dict[tuple[str, str], list[float]] = {}
        self._lock = threading.Lock()

    def check(self, bucket: str, client: str, limit: int, window: float = 60.0) -> None:
        now = time.monotonic()
        with self._lock:
            hits = [t for t in self._hits.get((bucket, client), []) if now - t < window]
            if len(hits) >= limit:
                retry = int(window - (now - hits[0])) + 1
                raise ApiError("RATE_LIMITED", details={"bucket": bucket, "retryAfterSeconds": retry})
            hits.append(now)
            self._hits[(bucket, client)] = hits

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = RateLimiter()
