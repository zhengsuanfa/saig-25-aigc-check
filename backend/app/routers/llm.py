"""SAIG endpoints. Every call that leaves the machine is user-initiated and needs an explicit
consent flag in the request; results are stored apart from the local detections and reviews."""
from __future__ import annotations

import json
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from .. import storage
from ..auth import Principal, current, limiter, owned, require_judge, require_member
from ..common import audit, effective_status
from ..config import get_settings
from ..db import one, rows, tx
from ..errors import ApiError
from ..llm import prompts, service
from ..llm.client import LlmError
from ..util import new_id, now_iso, sha256_bytes

router = APIRouter(tags=["saig"])

PING_TEXT = "只回复 SAIG OK"
MAX_TURNS = 6


def _raise(e: LlmError) -> None:
    raise ApiError(e.code, e.message, details=service.error_payload(e), status=service.http_status(e.code))


def _paid_limit(p: Principal) -> None:
    limiter.check("saig", p.workspace_id or "anon", service.settings().rate_per_min)


class Consent(BaseModel):
    externalUpload: bool = Field(False, description="确认把所述内容发送到外部 SAIG 网关")
    cost: bool = Field(False, description="确认知晓按调用计费")


def _require_consent(c: Optional[Consent], what: str) -> dict:
    if c is None or not (c.externalUpload and c.cost):
        raise ApiError("CONSENT_REQUIRED", f"需要明确确认：{what}会发送到外部 SAIG 网关（{service.settings().host or '未配置'}），并按调用计费")
    return {"externalUpload": True, "cost": True, "what": what, "host": service.settings().host, "confirmedAt": now_iso()}


def _require_configured() -> None:
    if not service.settings().configured:
        raise ApiError("LLM_NOT_CONFIGURED", service.LLM_ERRORS["LLM_NOT_CONFIGURED"][1], status=503)


# ------------------------------------------------------------------ status / ping

@router.get("/llm/status", summary="SAIG 大模型状态：真实可用 / 未配置 / 上游故障（登录后 probe=true 做不计费的 GET /models 检查，60 秒缓存）")
def llm_status(request: Request, probe: bool = False, p: Principal = Depends(current)):
    return service.status(request.state.db, probe=probe and p.role != "public")


class PingIn(BaseModel):
    consent: Optional[Consent] = None


@router.post("/llm/ping", summary="联通测试：经本后端向 SAIG 发送“只回复 SAIG OK”（计费 1 次）")
def llm_ping(body: PingIn, request: Request, p: Principal = Depends(require_member)):
    _require_configured()
    consent = _require_consent(body.consent, "一句固定测试文字")
    _paid_limit(p)
    conn = request.state.db
    rid = request.state.request_id
    try:
        res = service.client().chat([{"role": "user", "content": PING_TEXT}], purpose="ping", max_tokens=20, temperature=0, request_id=rid)
    except LlmError as e:
        service.record_call(conn, p.workspace_id, "ping", error=e, model=service.settings().text_model, request_id=rid)
        _raise(e)
    service.record_call(conn, p.workspace_id, "ping", result=res, request_id=rid)
    audit(conn, request, p, "saig.ping", None, None, {"model": res["model"], "consent": consent})
    reply = res["text"].strip()
    return {"sent": PING_TEXT, "reply": reply, "ok": reply.upper().replace("。", "").strip() == "SAIG OK", "model": res["model"],
            "latencyMs": res["latencyMs"], "attempts": res["attempts"], "upstreamRequestId": res["upstreamRequestId"],
            "requestId": rid, "path": "浏览器 → 本机后端 /api/v1/llm/ping → SAIG /v1/chat/completions"}


# ------------------------------------------------------------------ workspace switch (default off)

def _enabled(conn, ws: str) -> bool:
    r = one(conn, "SELECT second_opinion_enabled FROM workspace_settings WHERE workspace_id=?", (ws,))
    return bool(r and r["second_opinion_enabled"])


@router.get("/settings/second-opinion", summary="本工作区是否启用 SAIG 第二意见（默认关闭）")
def get_switch(request: Request, p: Principal = Depends(require_member)):
    return {"enabled": _enabled(request.state.db, p.workspace_id), "configured": service.settings().configured}


class SwitchIn(BaseModel):
    enabled: bool


@router.put("/settings/second-opinion", summary="开启或关闭本工作区的 SAIG 第二意见")
def put_switch(body: SwitchIn, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    with tx(conn):
        conn.execute("INSERT INTO workspace_settings (workspace_id, second_opinion_enabled, updated_at) VALUES (?,?,?) "
                     "ON CONFLICT(workspace_id) DO UPDATE SET second_opinion_enabled=excluded.second_opinion_enabled, updated_at=excluded.updated_at",
                     (p.workspace_id, int(body.enabled), now_iso()))
        audit(conn, request, p, "saig.second_opinion.switch", "workspace", p.workspace_id, {"enabled": body.enabled})
    return {"enabled": body.enabled, "configured": service.settings().configured}


# ------------------------------------------------------------------ second opinions

def opinion_out(o: dict) -> dict:
    return {"id": o["id"], "workId": o["work_id"], "batchId": o["batch_id"], "detectionId": o["detection_id"], "status": o["status"],
            "model": o["model"], "imageSha256": o["image_sha256"], "sentBytes": o["sent_bytes"], "sentSha256": o["sent_sha256"],
            "result": o.get("result"),
            "error": json.loads(o["error_message"]) if o["error_message"] else None, "errorCode": o["error_code"],
            "consent": o.get("consent"), "createdAt": o["created_at"], "finishedAt": o["finished_at"],
            "note": "外部大模型第二意见，仅供人工复核参考；不改变本地 OCR 结论与复核状态"}


def _work_state(conn, w: dict) -> tuple[dict | None, str]:
    det = one(conn, "SELECT * FROM detections WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
    rev = one(conn, "SELECT * FROM reviews WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
    job = one(conn, "SELECT * FROM jobs WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
    return det, effective_status(det, rev, job)


class OpinionIn(BaseModel):
    workId: str
    consent: Optional[Consent] = None


@router.post("/second-opinions", status_code=201, summary="把一张待复核或低置信度作品发送到 SAIG 视觉模型取得第二意见（上传外部、计费，需确认）")
def create_opinion(body: OpinionIn, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    w = owned(conn, "works", body.workId, p)
    _require_configured()
    if not _enabled(conn, p.workspace_id):
        raise ApiError("FEATURE_DISABLED", "SAIG 第二意见默认关闭，需先在本工作区开启")
    det, eff = _work_state(conn, w)
    ok, why = service.eligibility(det, eff)
    if not ok:
        raise ApiError("NOT_ELIGIBLE", why, details={"effectiveStatus": eff})
    consent = _require_consent(body.consent, f"作品图片 {w['original_name']}（{w['size_bytes']} 字节）")
    _paid_limit(p)
    data = storage.absolute(w["storage_path"]).read_bytes()
    oid = new_id("so")
    with tx(conn):
        conn.execute("INSERT INTO second_opinions (id, workspace_id, work_id, batch_id, detection_id, status, image_sha256, consent_json, created_at) "
                     "VALUES (?,?,?,?,?, 'queued', ?,?,?)",
                     (oid, p.workspace_id, w["id"], None, det["id"] if det else None, sha256_bytes(data), json.dumps(consent, ensure_ascii=False), now_iso()))
        audit(conn, request, p, "saig.second_opinion", "work", w["id"], {"opinion": oid, "reason": why})
    try:
        service.run_second_opinion(conn, oid, data, w["format"], request.state.request_id)
    except LlmError as e:
        _raise(e)
    return opinion_out(one(conn, "SELECT * FROM second_opinions WHERE id=?", (oid,)))


@router.get("/second-opinions", summary="第二意见记录（与本地检测分开保存）")
def list_opinions(request: Request, workId: Optional[str] = None, batchId: Optional[str] = None, p: Principal = Depends(require_member)):
    conn = request.state.db
    extra: dict = {}
    if workId:
        w = owned(conn, "works", workId, p)
        items = rows(conn, "SELECT * FROM second_opinions WHERE work_id=? ORDER BY created_at DESC", (workId,))
        det, eff = _work_state(conn, w)
        ok, why = service.eligibility(det, eff)
        extra = {"eligibility": {"eligible": ok, "reason": why, "effectiveStatus": eff}}
    elif batchId:
        owned(conn, "batches", batchId, p)
        items = rows(conn, "SELECT * FROM second_opinions WHERE batch_id=? ORDER BY created_at", (batchId,))
    else:
        items = rows(conn, "SELECT * FROM second_opinions WHERE workspace_id=? ORDER BY created_at DESC LIMIT 200", (p.workspace_id,))
    out = [opinion_out(o) for o in items]
    counts = {k: sum(1 for o in out if o["status"] == k) for k in ("queued", "running", "ok", "failed")}
    return {"items": out, "counts": counts, **extra, "enabled": _enabled(conn, p.workspace_id),
            "configured": service.settings().configured, "host": service.settings().host}


class BatchOpinionIn(BaseModel):
    scope: Literal["eligible", "all"] = "eligible"
    dryRun: bool = Field(False, description="只计算将上传几张（用于确认费用），不发送")
    consent: Optional[Consent] = None


@router.post("/judge/blind/{batch_id}/second-opinions", status_code=202,
             summary="评委显式开启：盲测批次送 SAIG 第二意见（封存前；默认只送待复核/低置信度，scope=all 送全部）")
def batch_opinions(batch_id: str, body: BatchOpinionIn, request: Request, p: Principal = Depends(require_judge)):
    conn = request.state.db
    b = owned(conn, "batches", batch_id, p)
    if b["kind"] != "blind":
        raise ApiError("VALIDATION_ERROR", "只能用于盲测批次")
    if one(conn, "SELECT id FROM seals WHERE batch_id=?", (batch_id,)):
        raise ApiError("ALREADY_SEALED")
    _require_configured()
    if not _enabled(conn, p.workspace_id):
        raise ApiError("FEATURE_DISABLED", "SAIG 第二意见默认关闭，需先开启")
    pending = one(conn, "SELECT COUNT(*) AS n FROM jobs WHERE batch_id=? AND status IN ('queued','running')", (batch_id,))["n"]
    if pending:
        raise ApiError("JOBS_PENDING", details={"pending": pending})
    if one(conn, "SELECT id FROM second_opinions WHERE batch_id=? AND status IN ('queued','running')", (batch_id,)):
        raise ApiError("CONFLICT", "本批次的第二意见仍在进行")
    targets = []
    for bi in rows(conn, "SELECT * FROM batch_items WHERE batch_id=? AND work_id IS NOT NULL ORDER BY position", (batch_id,)):
        w = one(conn, "SELECT * FROM works WHERE id=?", (bi["work_id"],))
        det, eff = _work_state(conn, w)
        ok, _ = service.eligibility(det, eff)
        if body.scope == "all" or ok:
            targets.append((w, det))
    if body.dryRun:
        return {"batchId": batch_id, "scope": body.scope, "wouldSend": len(targets), "paidCalls": len(targets), "host": service.settings().host}
    consent = _require_consent(body.consent, f"盲测批次中的 {len(targets)} 张图片")
    # one batch request = one limiter token; the images themselves are paced by the client's per-minute window
    limiter.check("saig-batch", p.workspace_id or "anon", 3)
    ids = []
    with tx(conn):
        for w, det in targets:
            data = storage.absolute(w["storage_path"]).read_bytes()
            oid = new_id("so")
            conn.execute("INSERT INTO second_opinions (id, workspace_id, work_id, batch_id, detection_id, status, image_sha256, consent_json, created_at) "
                         "VALUES (?,?,?,?,?, 'queued', ?,?,?)",
                         (oid, p.workspace_id, w["id"], batch_id, det["id"] if det else None, sha256_bytes(data),
                          json.dumps({**consent, "scope": body.scope}, ensure_ascii=False), now_iso()))
            ids.append((oid, data, w["format"]))
        audit(conn, request, p, "saig.blind_second_opinions", "batch", batch_id, {"scope": body.scope, "count": len(ids)})
    for oid, data, fmt in ids:
        service.run_second_opinion_async(get_settings().db_path, oid, data, fmt, request.state.request_id)
    return {"batchId": batch_id, "scope": body.scope, "queued": len(ids), "paidCalls": len(ids),
            "note": "结果单独记录；封存时作为第三套预测（SAIG）一并封存并单独评分，不改变本地预测"}


# ------------------------------------------------------------------ assist (text model)

def _mask_name(v: str | None) -> str:
    v = (v or "").strip()
    return "" if not v else (v[0] + "*" * min(4, max(1, len(v) - 1)))


def _review_context(conn, w: dict) -> tuple[str, str]:
    det, eff = _work_state(conn, w)
    rev = one(conn, "SELECT decision, location, note, created_at FROM reviews WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
    ctx = {"作品编号": w["code"], "检测状态": eff, "本地引擎": det["engine_version"] if det else None,
           "定位": det["location"] if det else None, "最高置信度": det["top_confidence"] if det else None,
           "判定原因": det["reason"] if det else None,
           "识别片段": [{"文字": c.get("text"), "位置": c.get("location"), "置信度": c.get("confidence"), "匹配强度": c.get("kind")}
                    for c in ((det.get("candidates") or []) if det else [])][:6],
           "人工复核": {"结论": rev["decision"], "位置": rev["location"]} if rev else None}
    text = json.dumps(ctx, ensure_ascii=False)
    return text, text


def _source_context(conn, w: dict) -> tuple[str, str]:
    s = one(conn, "SELECT * FROM sources WHERE work_id=?", (w["id"],))
    if s is None:
        raise ApiError("CONFLICT", "该作品尚未登记来源，无可整理的登记信息")
    ev = rows(conn, "SELECT mime FROM evidence WHERE source_id=?", (s["id"],))
    ctx = {"作品编号": w["code"], "来源类别": s["source_category"], "创作方式": s["creation_method"], "许可范围": s["license_scope"],
           "权利人（已脱敏）": _mask_name(s["rights_holder"]), "登记人（已脱敏）": _mask_name(s["registrant"]),
           "登记日期": s["registered_on"], "凭据附件": {"数量": len(ev), "类型": sorted({e["mime"] for e in ev})},
           "关联副本": bool(s["linked_artifact_id"]), "备注": (s["note"] or "")[:200]}
    text = json.dumps(ctx, ensure_ascii=False)
    return text, text


class AssistIn(BaseModel):
    workId: str
    threadId: Optional[str] = None
    question: Optional[str] = Field(default=None, max_length=300)
    consent: Optional[Consent] = None


def _assist(kind: str, body: AssistIn, request: Request, p: Principal) -> dict:
    conn = request.state.db
    w = owned(conn, "works", body.workId, p)
    _require_configured()
    if kind == "review_note":
        system, (ctx, allowed) = prompts.review_note_system(), _review_context(conn, w)
        what = "该作品的本地识别片段文字与检测状态（不含图片）"
    else:
        system, (ctx, allowed) = prompts.source_summary_system(), _source_context(conn, w)
        what = "该作品的来源登记字段（人员信息已脱敏，不含联系方式和附件内容）"
    consent = _require_consent(body.consent, what)
    if body.threadId:
        th = owned(conn, "assist_threads", body.threadId, p)
        if th["work_id"] != w["id"] or th["kind"] != kind:
            raise ApiError("NOT_FOUND")
        history = th["messages"]
        if sum(1 for m in history if m["role"] == "user") >= MAX_TURNS:
            raise ApiError("CONFLICT", f"本对话已达 {MAX_TURNS} 轮上限，请新开一次")
        if not (body.question or "").strip():
            raise ApiError("VALIDATION_ERROR", "追问内容不能为空")
        new_user = body.question.strip()
    else:
        th, history = None, []
        new_user = "数据如下：" + ctx + ((" 问题：" + body.question.strip()) if (body.question or "").strip() else "")
    _paid_limit(p)
    rid = request.state.request_id
    try:
        result, meta, dropped = service.run_assist(conn, p.workspace_id, kind, system, history, new_user, allowed, rid)
    except LlmError as e:
        _raise(e)
    history = history + [{"role": "user", "content": new_user}, {"role": "assistant", "content": meta["reply"]}]
    entry = {"turn": sum(1 for m in history if m["role"] == "user"), "question": body.question, "result": result, "guardDropped": dropped,
             "model": meta["model"], "repairs": meta["repairs"], "latencyMs": meta["latencyMs"], "upstreamRequestId": meta["upstreamRequestId"],
             "at": now_iso(), "consent": consent}
    with tx(conn):
        if th is None:
            tid = new_id("th")
            conn.execute("INSERT INTO assist_threads (id, workspace_id, work_id, kind, model, messages_json, results_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                         (tid, p.workspace_id, w["id"], kind, meta["model"], json.dumps(history, ensure_ascii=False),
                          json.dumps([entry], ensure_ascii=False), now_iso(), now_iso()))
        else:
            tid = th["id"]
            results = th["results"] + [entry]
            conn.execute("UPDATE assist_threads SET messages_json=?, results_json=?, updated_at=? WHERE id=?",
                         (json.dumps(history, ensure_ascii=False), json.dumps(results, ensure_ascii=False), now_iso(), tid))
        audit(conn, request, p, f"saig.{kind}", "work", w["id"], {"thread": tid, "turn": entry["turn"]})
    return {"threadId": tid, "kind": kind, **entry, "maxTurns": MAX_TURNS, "disclaimer": prompts.DISCLAIMER,
            "source": f"SAIG {meta['model']}（外部大模型）"}


@router.post("/assist/review-note", summary="用 SAIG 文本模型为复核生成说明（发送识别片段文字，计费，需确认；可追问）")
def review_note(body: AssistIn, request: Request, p: Principal = Depends(require_member)):
    return _assist("review_note", body, request, p)


@router.post("/assist/source-summary", summary="用 SAIG 文本模型整理来源登记摘要（发送脱敏登记字段，计费，需确认；可追问）")
def source_summary(body: AssistIn, request: Request, p: Principal = Depends(require_member)):
    return _assist("source_summary", body, request, p)


@router.get("/assist/threads", summary="作品的模型说明记录")
def threads(workId: str, request: Request, p: Principal = Depends(require_member)):
    conn = request.state.db
    owned(conn, "works", workId, p)
    out = []
    for t in rows(conn, "SELECT * FROM assist_threads WHERE work_id=? ORDER BY updated_at DESC", (workId,)):
        out.append({"id": t["id"], "kind": t["kind"], "model": t["model"], "results": t["results"],
                    "createdAt": t["created_at"], "updatedAt": t["updated_at"], "disclaimer": prompts.DISCLAIMER})
    return {"items": out}
