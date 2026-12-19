"""Works, batches, jobs, detections and reviews."""
from __future__ import annotations

import json
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .. import jobs as jobq
from .. import storage
from ..auth import Principal, owned, require_member
from ..common import audit, detection_out, digest, idempotent, job_out, review_out, work_out
from ..config import get_settings
from ..db import one, rows, tx
from ..errors import ApiError
from ..imaging import EXT, validate_image
from ..metadata import service as meta
from ..util import new_id, now_iso, sha256_bytes

router = APIRouter()


async def read_upload(f: UploadFile, limit: int) -> bytes:
    data = await f.read(limit + 1)
    return data


def _next_code(conn, workspace_id: str) -> str:
    n = one(conn, "SELECT COUNT(*) AS n FROM works WHERE workspace_id=?", (workspace_id,))["n"]
    return f"J-{n + 1:02d}"


def ingest(conn, request: Request, p: Principal, batch_id: str, uploads: list[tuple[str, bytes]], kind: str = "upload") -> list[dict]:
    """Validate and store files, dedupe by SHA-256, enqueue detection. Returns batch item dicts."""
    s = get_settings()
    items = []
    created_paths = []  # originals first written by this call
    try:
        for pos, (name, data) in enumerate(uploads):
            item_id = new_id("bi")
            safe_name = (name or "unnamed").replace("/", "_").replace("\\", "_")[:200]
            try:
                info = validate_image(data)
            except ApiError as exc:
                conn.execute(
                    "INSERT INTO batch_items (id, batch_id, work_id, upload_name, outcome, error_code, error_message, position, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (item_id, batch_id, None, safe_name, "rejected", exc.code, exc.message, pos, now_iso()),
                )
                items.append({"id": item_id, "uploadName": safe_name, "outcome": "rejected", "errorCode": exc.code, "errorMessage": exc.message, "details": exc.details})
                continue
            sha = sha256_bytes(data)
            existing = one(conn, "SELECT * FROM works WHERE workspace_id=? AND sha256=?", (p.workspace_id, sha))
            if existing:
                conn.execute(
                    "INSERT INTO batch_items (id, batch_id, work_id, upload_name, outcome, position, created_at) VALUES (?,?,?,?,?,?,?)",
                    (item_id, batch_id, existing["id"], safe_name, "duplicate", pos, now_iso()),
                )
                has_det = one(conn, "SELECT id FROM detections WHERE work_id=? LIMIT 1", (existing["id"],))
                job_id = None
                if not has_det and not one(conn, "SELECT id FROM jobs WHERE work_id=? AND status IN ('queued','running')", (existing["id"],)):
                    job_id = jobq.enqueue(conn, p.workspace_id, "detect", existing["id"], batch_id)
                items.append({"id": item_id, "uploadName": safe_name, "outcome": "duplicate", "workId": existing["id"], "sha256": sha, "jobId": job_id,
                              "duplicateOf": existing["original_name"]})
                continue
            if p.workspace_kind == "demo":
                n = one(conn, "SELECT COUNT(*) AS n FROM works WHERE workspace_id=?", (p.workspace_id,))["n"]
                if n >= s.max_works_per_demo:
                    raise ApiError("QUOTA_EXCEEDED", details={"maxWorksPerDemo": s.max_works_per_demo})
            try:
                implicit = meta.scan(data, info.format).as_dict() if info.format in ("png", "jpeg") else {"format": info.format, "supported": False}
            except ApiError as exc:
                implicit = {"format": info.format, "error": exc.message}
            path = storage.original_path(p.workspace_id, sha, EXT[info.format])
            existed = path.exists()
            storage.store_original(p.workspace_id, sha, EXT[info.format], data)
            if not existed:
                created_paths.append(path)
            work_id = new_id("wk")
            conn.execute(
                "INSERT INTO works (id, workspace_id, code, original_name, sha256, mime, format, width, height, size_bytes, storage_path, implicit_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (work_id, p.workspace_id, _next_code(conn, p.workspace_id), safe_name, sha, info.mime, info.format, info.width, info.height,
                 len(data), storage.rel(path), json.dumps(implicit, ensure_ascii=False), now_iso()),
            )
            conn.execute(
                "INSERT INTO batch_items (id, batch_id, work_id, upload_name, outcome, position, created_at) VALUES (?,?,?,?,?,?,?)",
                (item_id, batch_id, work_id, safe_name, "created", pos, now_iso()),
            )
            job_id = jobq.enqueue(conn, p.workspace_id, "detect", work_id, batch_id)
            items.append({"id": item_id, "uploadName": safe_name, "outcome": "created", "workId": work_id, "sha256": sha, "jobId": job_id})
    except BaseException:
        # the caller's transaction rolls back (e.g. QUOTA_EXCEEDED part-way); remove files no row will point to
        for pth in created_paths:
            try:
                pth.unlink()
            except OSError:
                pass
        raise
    audit(conn, request, p, f"batch.{kind}", "batch", batch_id, {"files": len(uploads), "created": sum(i["outcome"] == "created" for i in items)})
    return items


def batch_out(conn, b: dict) -> dict:
    items = rows(conn, "SELECT * FROM batch_items WHERE batch_id=? ORDER BY position", (b["id"],))
    counts = one(conn, "SELECT COUNT(*) AS total, SUM(status='queued') AS queued, SUM(status='running') AS running, SUM(status='succeeded') AS succeeded, SUM(status='failed') AS failed, SUM(status='cancelled') AS cancelled FROM jobs WHERE batch_id=?", (b["id"],))
    counts = {k: (v or 0) for k, v in counts.items()}
    done = counts["succeeded"] + counts["failed"] + counts["cancelled"]
    return {
        "id": b["id"], "name": b["name"], "kind": b["kind"], "status": b["status"], "createdAt": b["created_at"],
        "items": [{"id": i["id"], "uploadName": i["upload_name"], "outcome": i["outcome"], "workId": i["work_id"],
                   "errorCode": i["error_code"], "errorMessage": i["error_message"]} for i in items],
        "jobs": counts,
        "progress": {"done": done, "total": counts["total"], "finished": counts["total"] > 0 and done == counts["total"] or counts["total"] == 0},
        "rejected": sum(1 for i in items if i["outcome"] == "rejected"),
        "duplicates": sum(1 for i in items if i["outcome"] == "duplicate"),
    }


@router.post("/batches", status_code=201, tags=["works"], summary="上传一张或多张作品，建批次并异步检测（按原文件 SHA-256 去重）")
async def create_batch(request: Request, files: list[UploadFile] = File(...), name: str = Form(default=""), p: Principal = Depends(require_member)):
    s = get_settings()
    if len(files) > s.max_files_per_batch:
        raise ApiError("QUOTA_EXCEEDED", details={"maxFilesPerBatch": s.max_files_per_batch})
    uploads = [(f.filename or "unnamed", await read_upload(f, s.max_upload_bytes)) for f in files]
    conn = request.state.db
    body_digest = digest(name, *[d for _, d in uploads], *[n for n, _ in uploads])

    def do():
        with tx(conn):
            bid = new_id("bat")
            conn.execute("INSERT INTO batches (id, workspace_id, name, kind, created_at) VALUES (?,?,?,?,?)",
                         (bid, p.workspace_id, name.strip()[:80] or f"批次 {now_iso()[:16].replace('T', ' ')}", "upload", now_iso()))
            ingest(conn, request, p, bid, uploads)
        return 201, batch_out(conn, one(conn, "SELECT * FROM batches WHERE id=?", (bid,)))

    return idempotent(conn, request, p, "POST /batches", body_digest, do)


@router.post("/works", status_code=201, tags=["works"], summary="上传单件作品（同 /batches，单文件）")
async def create_work(request: Request, file: UploadFile = File(...), p: Principal = Depends(require_member)):
    s = get_settings()
    data = await read_upload(file, s.max_upload_bytes)
    conn = request.state.db
    with tx(conn):
        bid = new_id("bat")
        conn.execute("INSERT INTO batches (id, workspace_id, name, kind, created_at) VALUES (?,?,?,?,?)", (bid, p.workspace_id, f"单件 {file.filename}"[:80], "upload", now_iso()))
        items = ingest(conn, request, p, bid, [(file.filename or "unnamed", data)])
    item = items[0]
    if item["outcome"] == "rejected":
        raise ApiError(item["errorCode"], item["errorMessage"], details=item.get("details"))
    w = one(conn, "SELECT * FROM works WHERE id=?", (item["workId"],))
    return {"work": work_out(conn, w), "outcome": item["outcome"], "jobId": item.get("jobId"), "batchId": bid}


@router.get("/batches", tags=["works"])
def list_batches(request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    return {"items": [batch_out(conn, b) for b in rows(conn, "SELECT * FROM batches WHERE workspace_id=? ORDER BY created_at DESC LIMIT 50", (p.workspace_id,))]}


@router.get("/batches/{batch_id}", tags=["works"], summary="批次进度")
def get_batch(batch_id: str, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    return batch_out(conn, owned(conn, "batches", batch_id, p))


@router.post("/batches/{batch_id}/cancel", tags=["works"], summary="取消批次中尚未完成的任务")
def cancel_batch(batch_id: str, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    owned(conn, "batches", batch_id, p)
    res = [jobq.cancel(conn, j["id"]) for j in rows(conn, "SELECT id FROM jobs WHERE batch_id=? AND status IN ('queued','running')", (batch_id,))]
    audit(conn, request, p, "batch.cancel", "batch", batch_id, {"jobs": len(res)})
    return batch_out(conn, one(conn, "SELECT * FROM batches WHERE id=?", (batch_id,)))


@router.get("/works", tags=["works"], summary="作品列表（含最新检测、复核、隐式标识、来源登记摘要）")
def list_works(request: Request, p: Principal = Depends(require_member), status: Optional[str] = None, q: Optional[str] = None, batch_id: Optional[str] = Query(default=None, alias="batchId")):
    conn = request.state.db
    if batch_id:
        owned(conn, "batches", batch_id, p)
        ws = rows(conn, "SELECT w.* FROM works w JOIN batch_items bi ON bi.work_id = w.id WHERE bi.batch_id=? AND w.workspace_id=? GROUP BY w.id ORDER BY MIN(bi.position)", (batch_id, p.workspace_id))
    else:
        ws = rows(conn, "SELECT * FROM works WHERE workspace_id=? ORDER BY created_at, code", (p.workspace_id,))
    out = [work_out(conn, w) for w in ws]
    if q:
        ql = q.lower()
        out = [w for w in out if ql in w["originalName"].lower() or ql in w["code"].lower() or ql in w["sha256"]]
    counts = {"all": len(out), "review": sum(w["explicitStatus"] == "review" for w in out),
              "done": sum(w["explicitStatus"] not in ("queued", "processing") for w in out)}
    if status:
        out = [w for w in out if w["explicitStatus"] == status]
    return {"items": out, "counts": counts}


@router.get("/works/{work_id}", tags=["works"])
def get_work(work_id: str, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    return work_out(conn, owned(conn, "works", work_id, p), detail=True)


@router.get("/works/{work_id}/file", tags=["works"], summary="原图真实字节（只读）")
def work_file(work_id: str, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    w = owned(conn, "works", work_id, p)
    data = storage.absolute(w["storage_path"]).read_bytes()
    from urllib.parse import quote

    return Response(data, media_type=w["mime"], headers={
        "Content-Disposition": f"inline; filename*=UTF-8''{quote(w['original_name'])}",
        "X-Content-SHA256": sha256_bytes(data), "Cache-Control": "private, max-age=3600"})


@router.put("/works/{work_id}/file", tags=["works"], summary="拒绝：原图不可原地修改")
@router.post("/works/{work_id}/file", tags=["works"], include_in_schema=False)
def forbid_in_place(work_id: str, request: Request, p: Principal = Depends(require_member)):
    owned(request.state.db, "works", work_id, p)
    audit(request.state.db, request, p, "work.in_place_refused", "work", work_id)
    raise ApiError("IN_PLACE_FORBIDDEN")


# ---------------- jobs ----------------

@router.get("/jobs/{job_id}", tags=["jobs"], summary="任务状态")
def get_job(job_id: str, request: Request, p: Principal = Depends(require_member)):
    return job_out(owned(request.state.db, "jobs", job_id, p))


@router.post("/jobs/{job_id}/cancel", tags=["jobs"])
def cancel_job(job_id: str, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    owned(conn, "jobs", job_id, p)
    state = jobq.cancel(conn, job_id)
    audit(conn, request, p, "job.cancel", "job", job_id, {"result": state})
    return {"result": state, "job": job_out(one(conn, "SELECT * FROM jobs WHERE id=?", (job_id,)))}


@router.post("/jobs/{job_id}/retry", status_code=201, tags=["jobs"], summary="对失败或已取消的任务重试（新建任务）")
def retry_job(job_id: str, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    job = owned(conn, "jobs", job_id, p)
    if job["status"] not in ("failed", "cancelled"):
        raise ApiError("JOB_NOT_RETRYABLE", details={"status": job["status"]})
    with tx(conn):
        new_job = jobq.retry(conn, job)
        audit(conn, request, p, "job.retry", "job", job_id, {"newJob": new_job})
    return job_out(one(conn, "SELECT * FROM jobs WHERE id=?", (new_job,)))


# ---------------- detections ----------------

class DetectIn(BaseModel):
    workId: str


@router.post("/detections", status_code=202, tags=["detections"], summary="重新检测（异步，返回任务）")
def redetect(body: DetectIn, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    owned(conn, "works", body.workId, p)
    running = one(conn, "SELECT * FROM jobs WHERE work_id=? AND status IN ('queued','running')", (body.workId,))
    if running:
        return job_out(running)  # duplicate submit: return the in-flight job
    with tx(conn):
        jid = jobq.enqueue(conn, p.workspace_id, "detect", body.workId)
        audit(conn, request, p, "detection.request", "work", body.workId, {"job": jid})
    return job_out(one(conn, "SELECT * FROM jobs WHERE id=?", (jid,)))


@router.get("/detections", tags=["detections"])
def list_detections(request: Request, work_id: str = Query(alias="workId"), p: Principal = Depends(require_member)):
    conn = request.state.db
    owned(conn, "works", work_id, p)
    return {"items": [detection_out(d) for d in rows(conn, "SELECT * FROM detections WHERE work_id=? ORDER BY created_at DESC", (work_id,))]}


@router.get("/detections/{det_id}", tags=["detections"])
def get_detection(det_id: str, request: Request, p: Principal = Depends(require_member)):
    return detection_out(owned(request.state.db, "detections", det_id, p), with_lines=True)


# ---------------- reviews ----------------

class BBox(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    w: float = Field(gt=0, le=1)
    h: float = Field(gt=0, le=1)


class ReviewIn(BaseModel):
    workId: str
    detectionId: Optional[str] = None
    decision: Literal["present", "absent", "uncertain"]
    bbox: Optional[BBox] = None
    text: Optional[str] = Field(default=None, max_length=200)
    reviewer: str = Field(min_length=1, max_length=40)
    note: Optional[str] = Field(default=None, max_length=500)


@router.post("/reviews", status_code=201, tags=["reviews"], summary="人工复核：确认有/无显式标识，可纠正识别框")
def create_review(body: ReviewIn, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    owned(conn, "works", body.workId, p)
    if body.detectionId:
        det = owned(conn, "detections", body.detectionId, p)
        if det["work_id"] != body.workId:
            raise ApiError("VALIDATION_ERROR", "detectionId 不属于该作品")
    seal = one(conn, "SELECT s.id FROM seals s JOIN batch_items bi ON bi.batch_id = s.batch_id WHERE bi.work_id=? AND s.workspace_id=?", (body.workId, p.workspace_id))
    if seal:
        raise ApiError("ALREADY_SEALED", "该作品所在盲测批次已封存，封存后不能再改动预测", details={"sealId": seal["id"]})
    if body.decision == "present" and body.bbox is None and body.detectionId is None:
        raise ApiError("VALIDATION_ERROR", "确认“有标识”时需提供识别框或引用检测结果")
    from ..detect.lexicon import location_name

    loc = location_name(body.bbox.x + body.bbox.w / 2, body.bbox.y + body.bbox.h / 2) if body.bbox else None
    if loc is None and body.decision == "present" and body.detectionId:
        loc = one(conn, "SELECT location FROM detections WHERE id=?", (body.detectionId,))["location"]
    rid = new_id("rev")
    with tx(conn):
        conn.execute(
            "INSERT INTO reviews (id, workspace_id, work_id, detection_id, decision, bbox_json, text, location, reviewer, note, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (rid, p.workspace_id, body.workId, body.detectionId, body.decision, json.dumps(body.bbox.model_dump() if body.bbox else None),
             body.text, loc, body.reviewer.strip(), body.note, now_iso()),
        )
        audit(conn, request, p, "review.create", "work", body.workId, {"decision": body.decision})
    return review_out(one(conn, "SELECT * FROM reviews WHERE id=?", (rid,)))


@router.get("/reviews", tags=["reviews"])
def list_reviews(request: Request, work_id: str = Query(alias="workId"), p: Principal = Depends(require_member)):
    conn = request.state.db
    owned(conn, "works", work_id, p)
    return {"items": [review_out(r) for r in rows(conn, "SELECT * FROM reviews WHERE work_id=? ORDER BY created_at DESC", (work_id,))]}
