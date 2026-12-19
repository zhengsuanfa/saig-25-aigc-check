"""Implicit label: read, write to a new copy, verify with an independent reader process."""
from __future__ import annotations

import io
import json
import time
from pathlib import PurePosixPath
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, Request
from PIL import Image
from pydantic import BaseModel, Field

from .. import storage
from ..auth import Principal, owned, require_member
from ..common import artifact_out, audit, digest, idempotent
from ..db import one, rows, tx
from ..errors import ApiError
from ..imaging import EXT
from ..metadata import aigc, exiftool
from ..metadata import service as meta
from ..util import new_id, now_iso, sha256_bytes, sha256_file

router = APIRouter(tags=["metadata"])


class Target(BaseModel):
    workId: Optional[str] = None
    artifactId: Optional[str] = None


def _resolve(conn, p: Principal, t: Target) -> tuple[dict, dict | None, str]:
    """Returns (work, artifact or None, storage relpath)."""
    if bool(t.workId) == bool(t.artifactId):
        raise ApiError("VALIDATION_ERROR", "workId 与 artifactId 须且只能提供一个")
    if t.artifactId:
        a = owned(conn, "artifacts", t.artifactId, p)
        w = owned(conn, "works", a["work_id"], p)
        return w, a, a["storage_path"]
    w = owned(conn, "works", t.workId, p)
    return w, None, w["storage_path"]


@router.post("/metadata/read", summary="读取文件元数据中的隐式标识（内部解析 + 独立 ExifTool 进程）")
def read(body: Target, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    w, a, relpath = _resolve(conn, p, body)
    path = storage.absolute(relpath)
    data = path.read_bytes()
    internal = meta.scan(data, w["format"]).as_dict() if w["format"] in ("png", "jpeg") else {"supported": False}
    tags, ms = exiftool.read(path)
    entries = exiftool.aigc_entries(tags)
    parsed = []
    for k, v in entries:
        fields, notes = aigc.parse_value(v)
        parsed.append({"tag": k, "raw": v, "fields": fields, "notes": notes})
    audit(conn, request, p, "metadata.read", "artifact" if a else "work", (a or w)["id"])
    return {
        "target": {"workId": w["id"], "artifactId": a["id"] if a else None, "fileSha256": sha256_bytes(data), "format": w["format"]},
        "internal": internal,
        "independent": {"reader": exiftool.available()[1], "process": "separate Perl process", "elapsedMs": ms,
                        "labels": parsed, "labelCount": len(parsed), "tagCount": len(tags)},
        "hasLabel": bool(parsed) or internal.get("hasLabel", False),
    }


class WriteIn(BaseModel):
    workId: Optional[str] = None
    artifactId: Optional[str] = None
    Label: Literal["1", "2", "3"]
    ContentProducer: str = Field(min_length=1, max_length=256)
    ProduceID: str = Field(min_length=1, max_length=256)
    ReservedCode1: str = Field(default="", max_length=256)
    ContentPropagator: str = Field(default="", max_length=256,
                                   description="留空时取 ContentProducer 的值（GB 45438-2025 附录 E b) 注1：生成方首次写入时传播方要素与生成方要素一致）；响应 propagationFilled 列出被填入的字段")
    PropagateID: str = Field(default="", max_length=256,
                             description="留空时取 ProduceID 的值（同上，附录 E b) 注1）")
    ReservedCode2: str = Field(default="", max_length=256)
    copyName: Optional[str] = Field(default=None, max_length=120)
    rightsConfirmed: bool = False
    authorizationBasis: str = Field(default="", max_length=300)
    operator: str = Field(default="", max_length=40)


def _compliance(fields: dict[str, str], filled: list[dict] | None = None) -> dict:
    code_state = aigc.provider_code_status(fields["ContentProducer"])
    reasons = ["未接入服务提供者真实凭据或编码登记系统，ContentProducer 为使用者自填，未核验",
               "测试/演示写入，不构成合规结论"]
    if code_state == "not_a_registered_code_format":
        reasons.insert(0, "ContentProducer 不符合 TC260-PG-20252A 服务提供者编码结构（27 位，二手资料）")
    if filled:
        reasons.append("、".join(f["field"] for f in filled) + " 留空，按附录 E b) 注1（生成方首次写入时传播方要素与生成方一致）取自 "
                       + "、".join(f["from"] for f in filled) + "，不是另行核实的传播方")
    mismatch = aigc.propagation_mismatch(fields)
    if mismatch:
        reasons.append("、".join(mismatch) + " 与生成方要素不同：附录 E b) 注1 写明生成方首次写入时两者一致，请确认写入方身份（本工具只做首次写入）")
    return {"status": "unverified", "providerCodeStructure": code_state, "reasons": reasons}


def run_verify(conn, request: Request | None, p: Principal, a: dict, w: dict) -> dict:
    """Independent readback: ExifTool reopens the closed copy from disk in another process."""
    expected = a["params"]["fields"]
    path = storage.absolute(a["storage_path"])
    orig_path = storage.absolute(w["storage_path"])
    t0 = time.perf_counter()
    rb_id = new_id("rb")
    status, rows_, preserved, raw, err_code, err_msg = "error", [], {}, {}, None, None
    file_sha = None
    try:
        file_sha = sha256_file(path)
        tags, _ = exiftool.read(path)
        cmp = exiftool.compare(expected, tags)
        rows_ = cmp["rows"]
        src_path = storage.absolute(a["params"]["sourceStoragePath"])
        src_tags, _ = exiftool.read(src_path)
        diff = exiftool.preserved_diff(src_tags, tags)
        src_bytes, copy_bytes = src_path.read_bytes(), path.read_bytes()
        same_stream = meta.pixel_stream(src_bytes, w["format"]) == meta.pixel_stream(copy_bytes, w["format"])
        with Image.open(io.BytesIO(src_bytes)) as s1, Image.open(io.BytesIO(copy_bytes)) as s2:
            same_pixels = s1.size == s2.size and s1.tobytes() == s2.tobytes()
        orig_now = sha256_file(orig_path)
        preserved = {
            **diff,
            "pixelStreamIdentical": same_stream,
            "decodedPixelsIdentical": same_pixels,
            "originalSha256": w["sha256"],
            "originalSha256Now": orig_now,
            "originalUnchanged": orig_now == w["sha256"],
            "copySha256Recorded": a["sha256"],
            "copySha256Now": file_sha,
            "labelCount": cmp["labelCount"],
            "carrierTags": cmp["carrierTags"],
            "notes": cmp["notes"],
        }
        raw = {k: v for k, v in tags.items() if not k.startswith("System:")}
        ok = cmp["allMatch"] and diff["preserved"] and same_stream and same_pixels and orig_now == w["sha256"] and file_sha == a["sha256"]
        status = "match" if ok else "mismatch"
    except ApiError as exc:
        err_code, err_msg = exc.code, exc.message
    except Exception as exc:  # pragma: no cover
        err_code, err_msg = "UPSTREAM_FAILED", f"{type(exc).__name__}: {exc}"
    ms = int((time.perf_counter() - t0) * 1000)
    reader = exiftool.available()[1]
    conn.execute(
        "INSERT INTO metadata_readbacks (id, workspace_id, artifact_id, work_id, reader, reader_version, file_sha256, status, rows_json, preserved_json, raw_json, error_code, error_message, elapsed_ms, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (rb_id, p.workspace_id, a["id"], w["id"], "exiftool", reader, file_sha, status, json.dumps(rows_, ensure_ascii=False),
         json.dumps(preserved, ensure_ascii=False), json.dumps(raw, ensure_ascii=False), err_code, err_msg, ms, now_iso()),
    )
    if request is not None:
        audit(conn, request, p, "metadata.verify", "artifact", a["id"], {"status": status})
    return readback_out(one(conn, "SELECT * FROM metadata_readbacks WHERE id=?", (rb_id,)))


def readback_out(r: dict) -> dict:
    return {"id": r["id"], "artifactId": r["artifact_id"], "workId": r["work_id"], "reader": r["reader"], "readerVersion": r["reader_version"],
            "fileSha256": r["file_sha256"], "status": r["status"], "rows": r["rows"], "checks": r["preserved"],
            "rawTagCount": len(r["raw"]), "errorCode": r["error_code"], "errorMessage": r["error_message"],
            "elapsedMs": r["elapsed_ms"], "createdAt": r["created_at"]}


@router.post("/metadata/write-copy", status_code=201, summary="把隐式标识写入新副本（XMP TC260:AIGC），关闭后由独立进程读回比对")
def write_copy(body: WriteIn, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    w, src_art, relpath = _resolve(conn, p, Target(workId=body.workId, artifactId=body.artifactId))
    if not body.rightsConfirmed:
        audit(conn, request, p, "metadata.write_refused", "work", w["id"], {"reason": "rights_not_confirmed"})
        raise ApiError("RIGHTS_NOT_CONFIRMED")
    if not body.authorizationBasis.strip() or not body.operator.strip():
        raise ApiError("VALIDATION_ERROR", "需填写授权依据和操作人", details={"fields": ["authorizationBasis", "operator"]})
    fields = aigc.build_fields(body.model_dump())
    filled = aigc.propagation_fill(body.model_dump())
    problems = aigc.validate_fields(fields)
    if problems:
        raise ApiError("VALIDATION_ERROR", "隐式标识字段不符合附录 E 要求", details={"problems": problems})

    def do():
        src_path = storage.absolute(relpath)
        data = src_path.read_bytes()
        orig_before = sha256_file(storage.absolute(w["storage_path"]))
        out, info = meta.write_copy_bytes(data, w["format"], fields)
        ext = EXT[w["format"]]
        base_name = src_art["filename"] if src_art else w["original_name"]
        name = (body.copyName or f"{PurePosixPath(base_name).stem}_隐式").strip().replace("/", "_").replace("\\", "_")
        if not name.lower().endswith(ext):
            name += ext
        art_id = new_id("art")
        path = storage.store_blob(p.workspace_id, "artifacts", art_id + ext, out)  # fsync + close + chmod 0444
        params = {"fields": fields, "carrier": info["carrier"], "mergedIntoExistingXmp": info["mergedIntoExistingXmp"],
                  "serialized": info["value"], "namespace": aigc.NS_URI, "prefix": aigc.NS_PREFIX, "property": aigc.PROPERTY,
                  "sourceStoragePath": relpath, "sourceKind": "artifact" if src_art else "work",
                  "originalSha256Before": orig_before, "propagationFilled": filled, "compliance": _compliance(fields, filled)}
        auth_json = {"rightsConfirmed": True, "basis": body.authorizationBasis.strip(), "operator": body.operator.strip(), "confirmedAt": now_iso()}
        with tx(conn):
            conn.execute(
                "INSERT INTO artifacts (id, workspace_id, work_id, parent_artifact_id, kind, filename, mime, sha256, source_sha256, size_bytes, storage_path, params_json, authorization_json, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (art_id, p.workspace_id, w["id"], src_art["id"] if src_art else None, "metadata_copy", name, w["mime"], sha256_bytes(out),
                 sha256_bytes(data), len(out), storage.rel(path), json.dumps(params, ensure_ascii=False), json.dumps(auth_json, ensure_ascii=False), now_iso()),
            )
            audit(conn, request, p, "metadata.write_copy", "artifact", art_id, {"work": w["id"], "fields": list(fields)})
        a = one(conn, "SELECT * FROM artifacts WHERE id=?", (art_id,))
        rb = run_verify(conn, request, p, a, w)
        return 201, {"artifact": artifact_out(a), "readback": rb, "propagationFilled": filled, "compliance": params["compliance"]}

    return idempotent(conn, request, p, "POST /metadata/write-copy", digest(body.model_dump_json()), do)


class VerifyIn(BaseModel):
    artifactId: str


@router.post("/metadata/verify", summary="重新读回：独立进程重新打开副本并逐字段比对")
def verify(body: VerifyIn, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    a = owned(conn, "artifacts", body.artifactId, p)
    if a["kind"] != "metadata_copy":
        raise ApiError("VALIDATION_ERROR", "只有隐式标识副本有写入预期可比对")
    w = owned(conn, "works", a["work_id"], p)
    return run_verify(conn, request, p, a, w)


@router.get("/metadata/readbacks")
def list_readbacks(request: Request, artifact_id: str = Query(alias="artifactId"), p: Principal = Depends(require_member)):
    conn = request.state.db
    owned(conn, "artifacts", artifact_id, p)
    return {"items": [readback_out(r) for r in rows(conn, "SELECT * FROM metadata_readbacks WHERE artifact_id=? ORDER BY created_at DESC", (artifact_id,))]}
