"""One SAIG service for the whole backend: client singleton, call log, status, and the three uses
(second opinion on an image, review note, source summary)."""
from __future__ import annotations

import base64
import io
import json
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from PIL import Image

from ..db import connect, one
from ..imaging import open_image
from ..util import new_id, now_iso, sha256_bytes
from . import guard, prompts
from .client import LLM_ERRORS, LlmError, SaigClient
from .config import LlmSettings, load_llm_settings
from .structured import chat_structured

LOW_CONFIDENCE = 0.85  # a local detection below this (or awaiting review) may get a second opinion

_lock = threading.Lock()
_client: SaigClient | None = None
_executor: ThreadPoolExecutor | None = None
_probe: dict[str, Any] = {}


def settings() -> LlmSettings:
    return client().settings


def client() -> SaigClient:
    global _client
    with _lock:
        if _client is None:
            _client = SaigClient(load_llm_settings())
        return _client


def set_client(c: SaigClient | None) -> None:
    """Tests only: install a client with a fake transport (or None to rebuild from env)."""
    global _client, _executor
    with _lock:
        _client = c
        _executor = None
        _probe.clear()


def executor() -> ThreadPoolExecutor:
    global _executor
    with _lock:
        if _executor is None:
            _executor = ThreadPoolExecutor(max_workers=(_client.settings.max_concurrency if _client else 2), thread_name_prefix="saig")
        return _executor


# ------------------------------------------------------------------ call log

def record_call(conn: sqlite3.Connection, workspace_id: str | None, purpose: str, *, result: dict | None = None,
                error: LlmError | None = None, model: str | None = None, repairs: int = 0, request_id: str | None = None) -> str:
    cid = new_id("llm")
    if result is not None:
        conn.execute(
            "INSERT INTO llm_calls (id, workspace_id, purpose, model, status, attempts, repairs, latency_ms, upstream_request_id, request_id, created_at) "
            "VALUES (?,?,?,?, 'ok', ?,?,?,?,?,?)",
            (cid, workspace_id, purpose, result.get("model") or model, result.get("attempts", 1), repairs, result.get("latencyMs"),
             result.get("upstreamRequestId"), request_id, now_iso()))
    else:
        assert error is not None
        conn.execute(
            "INSERT INTO llm_calls (id, workspace_id, purpose, model, status, error_code, http_status, attempts, repairs, upstream_request_id, request_id, created_at) "
            "VALUES (?,?,?,?, 'error', ?,?,?,?,?,?,?)",
            (cid, workspace_id, purpose, model, error.code, error.http_status, error.attempts, repairs, error.upstream_request_id, request_id, now_iso()))
    return cid


def error_payload(e: LlmError) -> dict:
    return {"code": e.code, "message": e.message, "httpStatus": e.http_status, "upstreamRequestId": e.upstream_request_id,
            "attempts": e.attempts, **{k: v for k, v in e.details.items() if k in ("problems", "repairs", "retryAfterSeconds", "upstreamStatus")}}


# ------------------------------------------------------------------ status

def status(conn: sqlite3.Connection, probe: bool = False) -> dict:
    s = settings()
    out: dict[str, Any] = {**s.public(), "billing": "按调用计费；只在用户逐次确认后调用，默认不调用"}
    if not s.configured:
        out.update(state="not_configured", label="未配置")
        return out
    if probe and (not _probe or time.monotonic() - _probe["at"] > 60):
        ok, info = client().list_models()
        _probe.clear()
        _probe.update(at=time.monotonic(), ok=ok, info=info, checkedAt=now_iso())
    # the most recent evidence decides: the last real call (any workspace; only purpose/status/code are shown)
    # or the last unbilled probe, whichever is newer. Local limits and schema failures say nothing about the gateway.
    last = one(conn, "SELECT purpose, model, status, error_code, latency_ms, upstream_request_id, created_at FROM llm_calls "
                     "WHERE error_code IS NULL OR error_code NOT IN ('LLM_LOCAL_RATE_LIMITED','LLM_BUSY','LLM_SCHEMA_INVALID') "
                     "ORDER BY created_at DESC LIMIT 1")
    out["lastCall"] = ({"purpose": last["purpose"], "model": last["model"], "status": last["status"], "errorCode": last["error_code"],
                        "latencyMs": last["latency_ms"], "upstreamRequestId": last["upstream_request_id"], "createdAt": last["created_at"]}
                       if last else None)
    if _probe:
        info = _probe["info"]
        out["probe"] = {"ok": _probe["ok"], "checkedAt": _probe["checkedAt"], "method": "GET /models（不计费的连通与凭据检查）",
                        **{k: v for k, v in info.items() if k != "models"}}
    use_probe = bool(_probe) and (last is None or _probe["checkedAt"] >= last["created_at"])
    if use_probe:
        ok, code = _probe["ok"], _probe["info"].get("code")
    elif last:
        ok, code = last["status"] == "ok", last["error_code"]
    else:
        out.update(state="configured", label="已配置，尚未实测")
        return out
    if ok:
        out.update(state="available", label="真实可用")
    else:
        out.update(state="upstream_error", label="上游故障", errorCode=code)
    return out


# ------------------------------------------------------------------ second opinion

def eligibility(det: dict | None, effective: str) -> tuple[bool, str]:
    if det is None:
        return False, "尚无本地检测结果"
    if effective == "review":
        return True, "本地结果待复核"
    conf = det.get("top_confidence")
    if conf is not None and conf < LOW_CONFIDENCE:
        return True, f"本地置信度 {conf:.2f} 低于 {LOW_CONFIDENCE}"
    return False, "本地结果不是待复核，也不是低置信度（第二意见只用于这两类）"


def prepare_image(data: bytes, fmt: str, max_side: int) -> tuple[bytes, str]:
    """Only pixels leave the machine: always re-encoded from decoded pixels, so no XMP/EXIF/ICC/text chunk,
    file name or registration data is sent (the original stays untouched). Downscaled if larger than max_side."""
    im = open_image(data)
    im.load()
    im = im.convert("RGB")
    if max(im.size) > max_side:
        im.thumbnail((max_side, max_side))
    buf = io.BytesIO()
    if fmt == "jpeg":
        im.save(buf, "JPEG", quality=95)
        return buf.getvalue(), "image/jpeg"
    im.save(buf, "PNG")
    return buf.getvalue(), "image/png"


LOCAL_LIMITS = ("LLM_LOCAL_RATE_LIMITED", "LLM_BUSY")
_sleep = time.sleep  # tests replace this


def run_second_opinion(conn: sqlite3.Connection, opinion_id: str, data: bytes, fmt: str, request_id: str | None = None,
                       requeue_local: bool = False) -> dict:
    """Send one image, validate the structured answer, store it on the opinion row (never on the detection).
    requeue_local (background batches): a local limit puts the row back to 'queued' instead of failing it."""
    op = one(conn, "SELECT * FROM second_opinions WHERE id=?", (opinion_id,))
    s = settings()
    conn.execute("UPDATE second_opinions SET status='running' WHERE id=?", (opinion_id,))
    sent, mime = prepare_image(data, fmt, s.max_image_side)
    conn.execute("UPDATE second_opinions SET sent_bytes=?, sent_sha256=? WHERE id=?", (len(sent), sha256_bytes(sent), opinion_id))
    messages = [
        {"role": "system", "content": prompts.second_opinion_system()},
        {"role": "user", "content": [
            {"type": "text", "text": "请检查这张图片中是否有说明由人工智能生成或合成的可见文字。"},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64," + base64.b64encode(sent).decode()}},
        ]},
    ]
    try:
        obj, meta = chat_structured(client(), messages, prompts.SecondOpinionOut, purpose="second_opinion", model=s.vision_model,
                                    timeout=s.vision_timeout_s, max_tokens=600, temperature=0, request_id=request_id)
    except LlmError as e:
        cid = record_call(conn, op["workspace_id"], "second_opinion", error=e, model=s.vision_model, request_id=request_id,
                          repairs=int(e.details.get("repairs", 0)))
        if requeue_local and e.code in LOCAL_LIMITS:
            conn.execute("UPDATE second_opinions SET status='queued', error_code=?, llm_call_id=? WHERE id=?", (e.code, cid, opinion_id))
        else:
            conn.execute("UPDATE second_opinions SET status='failed', error_code=?, error_message=?, llm_call_id=?, finished_at=? WHERE id=?",
                         (e.code, json.dumps(error_payload(e), ensure_ascii=False), cid, now_iso(), opinion_id))
        raise
    last = meta["calls"][-1]
    cid = record_call(conn, op["workspace_id"], "second_opinion", result={**last, "latencyMs": meta["latencyMs"],
                      "attempts": sum(c["attempts"] for c in meta["calls"])}, repairs=meta["repairs"], request_id=request_id)
    result = obj.model_dump()
    explanation, dropped = guard.check_text(result["explanation"])
    result["explanation"] = explanation or "（说明被拦截）"
    top = max(result["labels"], key=lambda x: x["confidence"], default=None)
    result["topLocation"] = top["location"] if (result["hasVisibleLabel"] and top) else None
    result["prediction"] = "visible" if result["hasVisibleLabel"] else "absent"
    result["meta"] = {"model": meta["model"], "repairs": meta["repairs"], "latencyMs": meta["latencyMs"],
                      "upstreamRequestId": meta["upstreamRequestId"], "calls": len(meta["calls"]), "guardDropped": dropped,
                      "source": f"SAIG {meta['model']}（外部大模型，第二意见）", "disclaimer": prompts.DISCLAIMER}
    conn.execute("UPDATE second_opinions SET status='ok', model=?, result_json=?, llm_call_id=?, error_code=NULL, error_message=NULL, "
                 "finished_at=? WHERE id=?", (meta["model"], json.dumps(result, ensure_ascii=False), cid, now_iso(), opinion_id))
    return result


def run_second_opinion_async(db_path, opinion_id: str, data: bytes, fmt: str, request_id: str | None) -> None:
    def task():
        conn = connect(db_path)
        try:
            # a batch larger than the per-minute budget waits for the window instead of failing (bounded: ~6 min)
            for attempt in range(6):
                try:
                    run_second_opinion(conn, opinion_id, data, fmt, request_id, requeue_local=attempt < 5)
                    break
                except LlmError as e:
                    if e.code not in LOCAL_LIMITS or attempt == 5:
                        break  # stored on the row
                    _sleep(min(65.0, (e.retry_after or 5.0) + 0.5))
        except Exception as exc:  # never leave a row "running"
            conn.execute("UPDATE second_opinions SET status='failed', error_code='INTERNAL_ERROR', error_message=?, finished_at=? WHERE id=?",
                         (json.dumps({"code": "INTERNAL_ERROR", "message": type(exc).__name__}), now_iso(), opinion_id))
        finally:
            conn.close()
    executor().submit(task)


def recover_interrupted(conn: sqlite3.Connection) -> int:
    """Rows left queued/running by a previous process: fail them (the user can send again)."""
    cur = conn.execute("UPDATE second_opinions SET status='failed', error_code='INTERRUPTED', "
                       "error_message='{\"code\":\"INTERRUPTED\",\"message\":\"服务重启时该请求未完成，可重新发送\"}', finished_at=? "
                       "WHERE status IN ('queued','running')", (now_iso(),))
    return cur.rowcount


# ------------------------------------------------------------------ assist

def run_assist(conn: sqlite3.Connection, workspace_id: str, kind: str, system: str, history: list[dict], new_user: str,
               allowed: str, request_id: str | None) -> tuple[dict, dict, list[dict]]:
    s = settings()
    messages = [{"role": "system", "content": system}, *history, {"role": "user", "content": new_user}]
    try:
        obj, meta = chat_structured(client(), messages, prompts.AssistOut, purpose=kind, model=s.text_model,
                                    max_tokens=900, temperature=0.2, request_id=request_id)
    except LlmError as e:
        record_call(conn, workspace_id, kind, error=e, model=s.text_model, request_id=request_id, repairs=int(e.details.get("repairs", 0)))
        raise
    last = meta["calls"][-1]
    record_call(conn, workspace_id, kind, result={**last, "latencyMs": meta["latencyMs"],
                "attempts": sum(c["attempts"] for c in meta["calls"])}, repairs=meta["repairs"], request_id=request_id)
    checked, dropped = guard.check_assist(obj.model_dump(), allowed)
    reply = json.dumps(obj.model_dump(), ensure_ascii=False)
    return checked, {"model": meta["model"], "repairs": meta["repairs"], "latencyMs": meta["latencyMs"],
                     "upstreamRequestId": meta["upstreamRequestId"], "calls": len(meta["calls"]), "reply": reply}, dropped


def http_status(code: str) -> int:
    return LLM_ERRORS.get(code, (502, "", False))[0]
