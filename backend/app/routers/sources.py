"""Source register (登记), evidence attachments and CSV export / re-import."""
from __future__ import annotations

import json
import re
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from .. import storage
from ..auth import Principal, owned, require_member
from ..common import audit, digest, effective_status, idempotent
from ..config import get_settings
from ..csvsafe import DISCLAIMER, mask_contact, parse_csv, to_csv
from ..db import one, rows, tx
from ..errors import ApiError
from ..util import new_id, now_iso, sha256_bytes

router = APIRouter(tags=["sources"])

SOURCE_CATEGORIES = ["自有素材", "委托创作", "授权素材", "公共领域", "AI 生成（自有工具）", "AI 生成（第三方服务）", "其他"]
CREATION_METHODS = ["人工创作", "AI 辅助生成", "AI 生成", "混合创作", "不确定"]
EVIDENCE_TYPES = {b"%PDF": ("application/pdf", ".pdf"), b"\x89PNG": ("image/png", ".png"), b"\xff\xd8\xff": ("image/jpeg", ".jpg")}


class SourceIn(BaseModel):
    workId: str
    sourceCategory: str
    creationMethod: str
    licenseScope: str = Field(min_length=1, max_length=300)
    rightsHolder: Optional[str] = Field(default=None, max_length=80)
    registrant: str = Field(min_length=1, max_length=40)
    contact: Optional[str] = Field(default=None, max_length=80)
    registeredOn: str
    linkedArtifactId: Optional[str] = None
    note: Optional[str] = Field(default=None, max_length=500)

    @field_validator("sourceCategory")
    @classmethod
    def _cat(cls, v: str) -> str:
        if v not in SOURCE_CATEGORIES:
            raise ValueError("来源类别须为: " + " / ".join(SOURCE_CATEGORIES))
        return v

    @field_validator("creationMethod")
    @classmethod
    def _method(cls, v: str) -> str:
        if v not in CREATION_METHODS:
            raise ValueError("创作方式须为: " + " / ".join(CREATION_METHODS))
        return v

    @field_validator("registeredOn")
    @classmethod
    def _date(cls, v: str) -> str:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            raise ValueError("日期格式 YYYY-MM-DD")
        return v


def source_out(conn, s: dict) -> dict:
    ev = rows(conn, "SELECT * FROM evidence WHERE source_id=? ORDER BY created_at", (s["id"],))
    art = one(conn, "SELECT id, filename, sha256 FROM artifacts WHERE id=?", (s["linked_artifact_id"],)) if s["linked_artifact_id"] else None
    return {
        "id": s["id"], "workId": s["work_id"], "sourceCategory": s["source_category"], "creationMethod": s["creation_method"],
        "licenseScope": s["license_scope"], "rightsHolder": s["rights_holder"], "registrant": s["registrant"],
        "contactMasked": mask_contact(s["contact"]), "registeredOn": s["registered_on"],
        "linkedArtifact": art, "note": s["note"], "createdAt": s["created_at"], "updatedAt": s["updated_at"],
        "evidence": [{"id": e["id"], "filename": e["filename"], "mime": e["mime"], "sha256": e["sha256"], "sizeBytes": e["size_bytes"],
                      "downloadUrl": f"/api/v1/evidence/{e['id']}/download"} for e in ev],
        "disclaimer": "登记不代表权属认定",
    }


@router.get("/sources/options", summary="来源类别与创作方式选项")
def options():
    return {"sourceCategories": SOURCE_CATEGORIES, "creationMethods": CREATION_METHODS}


@router.post("/sources", status_code=201, summary="登记或更新作品的素材来源（每件作品一条，重复提交即更新）")
def upsert(body: SourceIn, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    w = owned(conn, "works", body.workId, p)
    if body.linkedArtifactId:
        a = owned(conn, "artifacts", body.linkedArtifactId, p)
        if a["work_id"] != w["id"]:
            raise ApiError("VALIDATION_ERROR", "关联副本不属于该作品")
    ts = now_iso()
    existing = one(conn, "SELECT * FROM sources WHERE work_id=? AND workspace_id=?", (w["id"], p.workspace_id))
    with tx(conn):
        if existing:
            conn.execute(
                "UPDATE sources SET source_category=?, creation_method=?, license_scope=?, rights_holder=?, registrant=?, contact=?, registered_on=?, linked_artifact_id=?, note=?, updated_at=? WHERE id=?",
                (body.sourceCategory, body.creationMethod, body.licenseScope.strip(), body.rightsHolder, body.registrant.strip(), body.contact,
                 body.registeredOn, body.linkedArtifactId, body.note, ts, existing["id"]),
            )
            sid = existing["id"]
        else:
            sid = new_id("src")
            conn.execute(
                "INSERT INTO sources (id, workspace_id, work_id, source_category, creation_method, license_scope, rights_holder, registrant, contact, registered_on, linked_artifact_id, note, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (sid, p.workspace_id, w["id"], body.sourceCategory, body.creationMethod, body.licenseScope.strip(), body.rightsHolder,
                 body.registrant.strip(), body.contact, body.registeredOn, body.linkedArtifactId, body.note, ts, ts),
            )
        audit(conn, request, p, "source.upsert", "work", w["id"], {"source": sid})
    return source_out(conn, one(conn, "SELECT * FROM sources WHERE id=?", (sid,)))


@router.get("/sources", summary="来源登记列表")
def list_sources(request: Request, p: Principal = Depends(require_member), work_id: Optional[str] = Query(default=None, alias="workId")):
    conn = request.state.db
    if work_id:
        owned(conn, "works", work_id, p)
        items = rows(conn, "SELECT * FROM sources WHERE work_id=? AND workspace_id=?", (work_id, p.workspace_id))
    else:
        items = rows(conn, "SELECT * FROM sources WHERE workspace_id=? ORDER BY updated_at DESC", (p.workspace_id,))
    return {"items": [source_out(conn, s) for s in items]}


@router.get("/sources/{source_id}")
def get_source(source_id: str, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    return source_out(conn, owned(conn, "sources", source_id, p))


@router.post("/sources/{source_id}/evidence", status_code=201, summary="上传凭据附件（PDF/PNG/JPEG，≤10MB）")
async def add_evidence(source_id: str, request: Request, file: UploadFile = File(...), p: Principal = Depends(require_member)):
    conn = request.state.db
    s = owned(conn, "sources", source_id, p)
    limit = 10 * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise ApiError("PAYLOAD_TOO_LARGE", details={"limitBytes": limit})
    kind = next((v for sig, v in EVIDENCE_TYPES.items() if data.startswith(sig)), None)
    if kind is None:
        raise ApiError("UNSUPPORTED_TYPE", details={"supported": ["pdf", "png", "jpeg"]})
    eid = new_id("ev")
    path = storage.store_blob(p.workspace_id, "evidence", eid + kind[1], data)
    name = (file.filename or "evidence").replace("/", "_")[:120]
    with tx(conn):
        conn.execute("INSERT INTO evidence (id, workspace_id, source_id, filename, mime, sha256, size_bytes, storage_path, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (eid, p.workspace_id, s["id"], name, kind[0], sha256_bytes(data), len(data), storage.rel(path), now_iso()))
        conn.execute("UPDATE sources SET updated_at=? WHERE id=?", (now_iso(), s["id"]))
        audit(conn, request, p, "evidence.add", "source", s["id"], {"evidence": eid})
    return source_out(conn, one(conn, "SELECT * FROM sources WHERE id=?", (s["id"],)))


@router.get("/evidence/{evidence_id}/download")
def download_evidence(evidence_id: str, request: Request, p: Principal = Depends(require_member)):
    e = owned(request.state.db, "evidence", evidence_id, p)
    data = storage.absolute(e["storage_path"]).read_bytes()
    return Response(data, media_type=e["mime"], headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(e['filename'])}", "X-Content-SHA256": sha256_bytes(data)})


# ---------------- exports ----------------

def register_records(conn, workspace_id: str) -> list[dict]:
    recs = []
    exported_at = now_iso()
    for w in rows(conn, "SELECT * FROM works WHERE workspace_id=? ORDER BY created_at, code", (workspace_id,)):
        det = one(conn, "SELECT * FROM detections WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
        rev = one(conn, "SELECT * FROM reviews WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
        job = one(conn, "SELECT * FROM jobs WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
        src = one(conn, "SELECT * FROM sources WHERE work_id=?", (w["id"],))
        art = one(conn, "SELECT filename, sha256 FROM artifacts WHERE id=?", (src["linked_artifact_id"],)) if src and src["linked_artifact_id"] else None
        ev = rows(conn, "SELECT filename, sha256 FROM evidence WHERE source_id=?", (src["id"],)) if src else []
        status = effective_status(det, rev, job)
        recs.append({
            "code": w["code"], "originalName": w["original_name"], "sha256": w["sha256"], "format": w["format"],
            "width": w["width"], "height": w["height"], "explicitStatus": status,
            "explicitLocation": (rev["location"] if rev and rev["decision"] == "present" else (det["location"] if det else "")) or "",
            "reviewDecision": rev["decision"] if rev else "", "reviewer": rev["reviewer"] if rev else "",
            "implicitLabel": "有" if w["implicit"].get("hasLabel") else "无",
            "sourceCategory": src["source_category"] if src else "", "creationMethod": src["creation_method"] if src else "",
            "licenseScope": src["license_scope"] if src else "", "rightsHolder": (src["rights_holder"] or "") if src else "",
            "registrant": src["registrant"] if src else "", "contact": mask_contact(src["contact"]) if src else "",
            "registeredOn": src["registered_on"] if src else "", "linkedCopyName": art["filename"] if art else "",
            "linkedCopySha256": art["sha256"] if art else "", "evidence": ";".join(f"{e['filename']}:{e['sha256']}" for e in ev),
            "note": (src["note"] or "") if src else "", "exportedAt": exported_at, "disclaimer": DISCLAIMER,
        })
    return recs


class ExportIn(BaseModel):
    format: str = "csv"
    onlyRegistered: bool = False


@router.post("/exports", status_code=201, summary="导出登记表 CSV（UTF-8 BOM、防公式注入、联系方式脱敏）")
def create_export(body: ExportIn, request: Request, p: Principal = Depends(require_member)):
    if body.format != "csv":
        raise ApiError("VALIDATION_ERROR", "目前仅支持 csv")
    conn = request.state.db

    def do():
        recs = register_records(conn, p.workspace_id)
        if body.onlyRegistered:
            recs = [r for r in recs if r["registrant"]]
        data = to_csv(recs)
        xid = new_id("exp")
        stamp = now_iso()[:19].replace(":", "").replace("-", "")
        filename = f"登记表_{stamp}.csv"
        path = storage.store_blob(p.workspace_id, "exports", xid + ".csv", data)
        with tx(conn):
            conn.execute("INSERT INTO exports (id, workspace_id, format, filename, sha256, size_bytes, row_count, storage_path, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                         (xid, p.workspace_id, "csv", filename, sha256_bytes(data), len(data), len(recs), storage.rel(path), now_iso()))
            audit(conn, request, p, "export.create", "export", xid, {"rows": len(recs)})
        missing = [{"code": r["code"], "originalName": r["originalName"]} for r in recs if not r["registrant"]]
        return 201, {"id": xid, "filename": filename, "sha256": sha256_bytes(data), "sizeBytes": len(data), "rowCount": len(recs),
                     "unregistered": missing, "downloadUrl": f"/api/v1/exports/{xid}/download", "createdAt": now_iso()}

    return idempotent(conn, request, p, "POST /exports", digest(body.model_dump_json(), str(one(conn, "SELECT MAX(updated_at) AS t FROM sources WHERE workspace_id=?", (p.workspace_id,))["t"]), str(one(conn, "SELECT COUNT(*) AS n FROM works WHERE workspace_id=?", (p.workspace_id,))["n"])), do)


@router.get("/exports", summary="导出记录")
def list_exports(request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    return {"items": [{"id": e["id"], "filename": e["filename"], "sha256": e["sha256"], "rowCount": e["row_count"], "sizeBytes": e["size_bytes"],
                       "createdAt": e["created_at"], "downloadUrl": f"/api/v1/exports/{e['id']}/download"}
                      for e in rows(conn, "SELECT * FROM exports WHERE workspace_id=? ORDER BY created_at DESC", (p.workspace_id,))]}


@router.get("/exports/{export_id}/download")
def download_export(export_id: str, request: Request, p: Principal = Depends(require_member)):
    e = owned(request.state.db, "exports", export_id, p)
    data = storage.absolute(e["storage_path"]).read_bytes()
    return Response(data, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f"attachment; filename=\"register.csv\"; filename*=UTF-8''{quote(e['filename'])}", "X-Content-SHA256": sha256_bytes(data)})


@router.post("/exports/import", summary="重新导入登记表 CSV 做校验：哈希对应、漏填定位（只校验不改库）")
async def import_csv(request: Request, file: UploadFile = File(...), p: Principal = Depends(require_member)):
    conn = request.state.db
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise ApiError("PAYLOAD_TOO_LARGE")
    recs, problems = parse_csv(data)
    matched = 0
    details = []
    for r in recs:
        w = one(conn, "SELECT id, code, original_name FROM works WHERE workspace_id=? AND sha256=?", (p.workspace_id, r.get("sha256", "")))
        if w is None:
            problems.append({"row": r["_row"], "column": "作品SHA256", "problem": "本工作区没有该哈希对应的作品"})
        elif w["code"] != r.get("code"):
            problems.append({"row": r["_row"], "column": "作品编号", "problem": f"编号与哈希不对应（库内为 {w['code']}）"})
        else:
            matched += 1
        details.append({"row": r["_row"], "code": r.get("code"), "originalName": r.get("originalName"), "sha256": r.get("sha256"),
                        "registrant": r.get("registrant"), "sourceCategory": r.get("sourceCategory"), "matched": w is not None})
    audit(conn, request, p, "export.import_check", detail={"rows": len(recs), "problems": len(problems)})
    return {"rowCount": len(recs), "matched": matched, "problems": sorted(problems, key=lambda x: (x["row"], x["column"] or "")),
            "ok": not problems, "rows": details, "fileSha256": sha256_bytes(data)}
