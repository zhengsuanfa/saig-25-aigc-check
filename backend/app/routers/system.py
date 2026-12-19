from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from .. import storage
from ..auth import Principal, create_session, current, limiter, require_admin
from ..common import audit
from ..config import VERSION, get_settings
from ..db import one, pending_migrations, rows, schema_version, tx
from ..detect import ocr
from ..errors import ERROR_CODES
from ..metadata import exiftool
from ..util import now_iso, parse_iso, now

router = APIRouter(tags=["system"])


@router.get("/health", summary="存活检查")
def health():
    return {"status": "ok", "service": "yinhe-api", "version": VERSION, "time": now_iso()}


_ocr_cache: dict = {}


def component_status(request: Request, warm_ocr: bool = False) -> dict:
    s = get_settings()
    conn = request.state.db
    comps: dict[str, dict] = {}
    pend = pending_migrations(conn)
    comps["database"] = {"state": "ready" if not pend else "not_ready", "kind": "SQLite (WAL) + SQL migrations",
                         "schemaVersion": schema_version(conn), "pendingMigrations": pend, "env": s.env}
    try:
        s.store_dir.mkdir(parents=True, exist_ok=True)
        probe = s.store_dir / ".probe"
        probe.write_text("ok")
        probe.unlink()
        comps["storage"] = {"state": "ready", "path": "YINHE_DATA_DIR/files"}
    except OSError as exc:
        comps["storage"] = {"state": "not_ready", "error": str(exc)}
    if warm_ocr or _ocr_cache:
        if not _ocr_cache:
            ok, info = ocr.model_ready()
            _ocr_cache.update({"ok": ok, "info": info})
        comps["ocr"] = {"state": "real" if _ocr_cache["ok"] else "not_ready", "engine": _ocr_cache["info"], "mode": "local inference, no upload"}
    else:
        comps["ocr"] = {"state": "real", "engine": ocr.engine_version(), "mode": "local inference, no upload", "loaded": False}
    ok, info = exiftool.available()
    comps["metadataReader"] = {"state": "real" if ok else "unconfigured", "reader": info, "process": "separate Perl process"}
    hb = one(conn, "SELECT worker_id, seen_at FROM worker_heartbeats ORDER BY seen_at DESC LIMIT 1")
    fresh = hb is not None and (now() - parse_iso(hb["seen_at"])).total_seconds() < 15
    comps["worker"] = {"state": "ready" if fresh else "not_running", "lastSeen": hb["seen_at"] if hb else None}
    q = one(conn, "SELECT SUM(status='queued') AS queued, SUM(status='running') AS running, SUM(status='failed') AS failed FROM jobs")
    comps["queue"] = {"queued": q["queued"] or 0, "running": q["running"] or 0, "failed": q["failed"] or 0}
    from ..llm import service as llm_service

    # unbilled GET /models, cached 60 s, 5 s timeout; skipped entirely when SAIG is not configured
    llm = llm_service.status(conn, probe=True)
    comps["llm"] = llm
    comps["externalServices"] = {
        "state": llm["state"], "label": llm["label"],
        "note": "SAIG 大模型（可选）：显式检测、补标、隐式标识写入与读回全部本地执行；只有用户逐次确认的第二意见与说明文字会调用 SAIG 并计费。"}
    return comps


@router.get("/ready", summary="就绪检查（数据库迁移、存储、OCR 模型、独立读取器、worker）")
def ready(request: Request, warm: bool = False):
    comps = component_status(request, warm_ocr=warm)
    required = [comps["database"]["state"] == "ready", comps["storage"]["state"] == "ready",
                comps["metadataReader"]["state"] == "real", comps["ocr"]["state"] == "real"]
    ok = all(required)
    from fastapi.responses import JSONResponse

    return JSONResponse({"ready": ok, "workerRunning": comps["worker"]["state"] == "ready", "components": comps, "time": now_iso()},
                        status_code=200 if ok else 503)


@router.get("/errors", summary="错误码清单")
def errors():
    return {"errors": [{"code": c, "httpStatus": s, "message": m} for c, (s, m) in ERROR_CODES.items()]}


class SessionIn(BaseModel):
    role: Literal["operator", "judge"]
    name: str = Field(default="", max_length=60)


@router.post("/sessions", status_code=201, summary="创建会话（产品工作区或隔离的评委演示空间），令牌只返回一次")
def create(body: SessionIn, request: Request):
    client = request.client.host if request.client else "unknown"
    limiter.check("sessions", client, get_settings().session_rate_per_min)
    name = body.name.strip() or ("本地作品库" if body.role == "operator" else "评委演示")
    conn = request.state.db
    with tx(conn):
        out = create_session(conn, body.role, name)
        audit(conn, request, Principal(body.role, out["workspaceId"], None), "session.create", "workspace", out["workspaceId"])
    return out


@router.get("/sessions/me", summary="当前会话")
def me(request: Request, p: Principal = Depends(current)):
    if p.role == "public":
        return {"role": "public", "workspaceId": None}
    if p.role == "admin":
        return {"role": "admin", "workspaceId": None}
    ws = one(request.state.db, "SELECT * FROM workspaces WHERE id=?", (p.workspace_id,))
    return {"role": p.role, "workspaceId": p.workspace_id, "workspaceName": ws["name"], "workspaceKind": ws["kind"], "demoCode": ws["demo_code"]}


@router.post("/admin/purge-temp", summary="清理过期临时文件（管理令牌）")
def purge(request: Request, p: Principal = Depends(require_admin)):
    n = storage.purge_temp()
    audit(request.state.db, request, p, "admin.purge_temp", detail={"removed": n})
    return {"removed": n}


@router.get("/admin/workspaces", summary="工作区列表（管理令牌）")
def workspaces(request: Request, p: Principal = Depends(require_admin)):
    return {"items": rows(request.state.db, "SELECT w.id, w.name, w.kind, w.demo_code, w.created_at, (SELECT COUNT(*) FROM works x WHERE x.workspace_id=w.id) AS works FROM workspaces w ORDER BY created_at DESC")}
