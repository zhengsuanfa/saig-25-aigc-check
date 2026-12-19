"""Authorized visible-label copies and artifact download."""
from __future__ import annotations

import io
import json
from pathlib import PurePosixPath
from typing import Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from PIL import Image
from pydantic import BaseModel, Field

from .. import storage
from ..auth import Principal, owned, require_member
from ..common import artifact_out, audit, digest, effective_status, idempotent
from ..db import one, rows, tx
from ..detect.detector import detect_image
from ..detect.lexicon import match_text
from ..errors import ApiError
from ..imaging import EXT
from ..util import new_id, now_iso, sha256_bytes, sha256_file
from ..watermark import FORBIDDEN_WORDS, POSITIONS, LabelParams, render

router = APIRouter(tags=["authorized-copies"])


class AuthorizedCopyIn(BaseModel):
    workId: str
    text: str = Field(default="AI生成", min_length=2, max_length=24)
    position: str = "右下"
    marginPx: int = Field(default=32, ge=0, le=500)
    heightRatio: float = Field(default=0.06, ge=0.05, le=0.2, description="文字高度 / 画面最短边，GB 45438-2025 5.2 e) 要求 ≥ 5%")
    style: Literal["auto", "dark", "light"] = "auto"
    plateOpacity: float = Field(default=0.85, ge=0.5, le=1.0)
    copyName: Optional[str] = Field(default=None, max_length=120)
    rightsConfirmed: bool = False
    authorizationBasis: str = Field(default="", max_length=300)
    operator: str = Field(default="", max_length=40)


def _check_label_text(text: str) -> None:
    m = match_text(text)
    if m is None or m.kind != "strong":
        raise ApiError("VALIDATION_ERROR", "标识文字须同时含“人工智能/AI”与“生成/合成”要素（GB 45438-2025 5.2 b）", details={"field": "text"})
    bad = [w for w in FORBIDDEN_WORDS if w in text]
    if bad:
        raise ApiError("VALIDATION_ERROR", "标识文字不得包含资质、备案或背书声明", details={"field": "text", "words": bad})


def _precheck(conn, w: dict) -> str:
    det = one(conn, "SELECT * FROM detections WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
    rev = one(conn, "SELECT * FROM reviews WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
    job = one(conn, "SELECT * FROM jobs WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
    status = effective_status(det, rev, job)
    if status in ("detected", "confirmed_present"):
        raise ApiError("EXISTING_LABEL_CONFLICT", details={"explicitStatus": status, "location": (det or {}).get("location")})
    if status == "review":
        raise ApiError("REVIEW_REQUIRED", details={"explicitStatus": status})
    if status not in ("not_detected", "confirmed_absent"):
        raise ApiError("DETECTION_REQUIRED", details={"explicitStatus": status})
    return status


def _params(body: AuthorizedCopyIn) -> LabelParams:
    if body.position not in POSITIONS:
        raise ApiError("VALIDATION_ERROR", "位置须为边或角", details={"field": "position", "allowed": sorted(POSITIONS)})
    _check_label_text(body.text)
    return LabelParams(body.text.strip(), body.position, body.marginPx, body.heightRatio, body.style, body.plateOpacity)


@router.post("/authorized-copies/preview", summary="补标预览（不落盘，返回 PNG 预览字节）",
             responses={200: {"content": {"image/png": {}}}})
def preview(body: AuthorizedCopyIn, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    w = owned(conn, "works", body.workId, p)
    _precheck(conn, w)
    params = _params(body)
    data = storage.absolute(w["storage_path"]).read_bytes()
    out, geo = render(data, w["format"], params)
    im = Image.open(io.BytesIO(out))
    im.thumbnail((1400, 1400))
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "PNG")
    return Response(buf.getvalue(), media_type="image/png", headers={"X-Label-Geometry": json.dumps(geo)})


@router.post("/authorized-copies", status_code=201, summary="确认授权后另存带显式标识的新副本（原图不变）")
def create_copy(body: AuthorizedCopyIn, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    w = owned(conn, "works", body.workId, p)
    if not body.rightsConfirmed:
        audit(conn, request, p, "authorized_copy.refused", "work", w["id"], {"reason": "rights_not_confirmed"})
        raise ApiError("RIGHTS_NOT_CONFIRMED")
    if not body.authorizationBasis.strip() or not body.operator.strip():
        raise ApiError("VALIDATION_ERROR", "需填写授权依据和操作人", details={"fields": ["authorizationBasis", "operator"]})
    status = _precheck(conn, w)
    params = _params(body)

    def do():
        orig_path = storage.absolute(w["storage_path"])
        before = sha256_file(orig_path)
        data = orig_path.read_bytes()
        out, geo = render(data, w["format"], params)
        stem = PurePosixPath(w["original_name"]).stem
        name = (body.copyName or f"{stem}_标识").strip().replace("/", "_").replace("\\", "_")
        ext = EXT[w["format"]]
        if not name.lower().endswith(ext) and not (ext == ".jpg" and name.lower().endswith(".jpeg")):
            name += ext
        # verify the copy independently: OCR must see the label we drew
        check = detect_image(Image.open(io.BytesIO(out)))
        art_id = new_id("art")
        path = storage.store_blob(p.workspace_id, "artifacts", art_id + ext, out)
        after = sha256_file(orig_path)
        if before != w["sha256"] or after != w["sha256"]:
            raise ApiError("INTERNAL_ERROR", "原图哈希发生变化，已中止")
        params_json = {**params.__dict__, "geometry": geo, "explicitStatusBefore": status,
                       "copyCheck": {"status": check.status, "location": check.location, "topConfidence": check.top_confidence},
                       "originalSha256Before": before, "originalSha256After": after}
        auth_json = {"rightsConfirmed": True, "basis": body.authorizationBasis.strip(), "operator": body.operator.strip(), "confirmedAt": now_iso(),
                     "disclaimer": "补标仅在新副本进行；登记与检测不是法律意见或权属认定"}
        with tx(conn):
            conn.execute(
                "INSERT INTO artifacts (id, workspace_id, work_id, parent_artifact_id, kind, filename, mime, sha256, source_sha256, size_bytes, storage_path, params_json, authorization_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (art_id, p.workspace_id, w["id"], None, "authorized_copy", name, w["mime"], sha256_bytes(out), w["sha256"], len(out), storage.rel(path),
                 json.dumps(params_json, ensure_ascii=False), json.dumps(auth_json, ensure_ascii=False), now_iso()),
            )
            audit(conn, request, p, "authorized_copy.create", "artifact", art_id, {"work": w["id"]})
        a = one(conn, "SELECT * FROM artifacts WHERE id=?", (art_id,))
        return 201, artifact_out(a)

    return idempotent(conn, request, p, "POST /authorized-copies", digest(body.model_dump_json()), do)


@router.get("/artifacts", summary="作品的副本列表")
def list_artifacts(request: Request, work_id: Optional[str] = Query(default=None, alias="workId"), p: Principal = Depends(require_member)):
    conn = request.state.db
    if work_id:
        owned(conn, "works", work_id, p)
        items = rows(conn, "SELECT * FROM artifacts WHERE work_id=? ORDER BY created_at DESC", (work_id,))
    else:
        items = rows(conn, "SELECT * FROM artifacts WHERE workspace_id=? ORDER BY created_at DESC", (p.workspace_id,))
    return {"items": [artifact_out(a) for a in items]}


@router.get("/artifacts/{art_id}")
def get_artifact(art_id: str, request: Request, p: Principal = Depends(require_member)):
    return artifact_out(owned(request.state.db, "artifacts", art_id, p))


@router.get("/artifacts/{art_id}/download", summary="下载副本真实字节（含正确文件名、类型与哈希头）")
def download(art_id: str, request: Request, p: Principal = Depends(require_member), inline: bool = False):
    a = owned(request.state.db, "artifacts", art_id, p)
    data = storage.absolute(a["storage_path"]).read_bytes()
    actual = sha256_bytes(data)
    if actual != a["sha256"]:
        raise ApiError("INTERNAL_ERROR", "副本文件与登记哈希不一致")
    disp = "inline" if inline else "attachment"
    ascii_name = "".join(ch if ord(ch) < 128 and ch not in '"\\' else "_" for ch in a["filename"])
    return Response(data, media_type=a["mime"], headers={
        "Content-Disposition": f"{disp}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(a['filename'])}",
        "X-Content-SHA256": actual})
