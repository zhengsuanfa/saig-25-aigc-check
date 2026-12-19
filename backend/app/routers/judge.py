"""Judge page API: public overview, fixtures, isolated demo sessions, blind test
(import -> detect -> seal -> score), case runs and reports."""
from __future__ import annotations

import csv
import io
import json
import subprocess
import time
from typing import Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from .. import storage
from ..auth import Principal, current, limiter, owned, require_judge
from ..common import audit, effective_status
from ..config import REPO_DIR, VERSION, get_settings
from ..db import one, rows, tx
from ..errors import ApiError
from ..util import new_id, now_iso, sha256_bytes
from . import system
from .works import batch_out, ingest

router = APIRouter(prefix="/judge", tags=["judge"])

PUBLIC_FIXTURES = {
    "blind-20.zip": ("application/zip", "盲测包：仅 20 张 PNG，不含答案"),
    "authorized.png": ("image/png", "授权另存测试图（项目自制几何卡）"),
    "source-record.json": ("application/json", "来源与授权记录"),
    "cases.json": ("application/json", "23 个用例与预期"),
}
ANSWER_FIXTURE = "answer-key.csv"


def git_commit() -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(REPO_DIR), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=5)
        dirty = subprocess.run(["git", "-C", str(REPO_DIR), "status", "--porcelain"], capture_output=True, text=True, timeout=5)
        return out.stdout.strip() + ("-dirty" if dirty.stdout.strip() else "") if out.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


SCOPE = [
    {"item": "批量上传、类型/大小/解码校验、SHA-256 去重、原件只读", "state": "done"},
    {"item": "异步检测任务：进度、取消、失败重试、退避、worker 崩溃恢复", "state": "done"},
    {"item": "像素 OCR 显式标识检测（RapidOCR/PP-OCRv4 本地推理，多尺度+角落放大+对比度增强）", "state": "done"},
    {"item": "识别片段、归一化坐标、置信度、人工复核与纠正", "state": "done"},
    {"item": "授权后另存带显式标识副本（位置/大小/对比度预览，原图不变）", "state": "done"},
    {"item": "GB 45438-2025 附录 E 隐式标识写入新副本（XMP TC260:AIGC），ExifTool 独立进程读回逐字段比对", "state": "done"},
    {"item": "来源登记、证据附件、CSV 导出与重新导入校验（BOM、防公式注入、脱敏）", "state": "done"},
    {"item": "盲测：导入→封存预测与原图哈希→隔离评分（人工纠正前后分别报告）", "state": "done"},
    {"item": "SAIG 大模型（可选、计费、默认关闭）：待复核/低置信度作品的视觉第二意见，复核说明与来源摘要；逐次确认上传与计费，结果单独记录、单独计分", "state": "done"},
    {"item": "轻量动效：识别扫描与读回流动（three.js 按需加载，无 WebGL 或减少动态效果时静态兜底）", "state": "done"},
    {"item": "服务提供者真实编码/凭据核验", "state": "blocked", "note": "无公开登记系统与真实凭据；写入结果标注“未核验、非合规结论”"},
    {"item": "与经授权的真实 AIGC 平台导出图交叉验证隐式标识读取", "state": "blocked", "note": "无授权真实样本；测试卡不是法定合规样例"},
    {"item": "WebP/TIFF/GIF/HEIF 元数据写入", "state": "not_done", "note": "仅支持 PNG/JPEG 写入；WebP 可检测不可写"},
]


@router.get("/overview", summary="评委首屏（公开，无需登录）")
def overview(request: Request):
    comps = system.component_status(request)
    return {
        "caseNo": "#25", "title": "AIGC 作品标识和版权自查工具", "product": "印核",
        "client": "江岸区墨以文化", "seat": "T04 文化创意与内容", "difficulty": "C · 40 分", "deadline": "12.19 18:00",
        "painPoints": [
            "2025-09-01 起施行的《人工智能生成合成内容标识办法》要求 AI 生成图片添加显式标识，发布前缺少批量自查手段",
            "文件元数据中的隐式标识写入后是否真的可被读回，人工无法确认",
            "作品素材来源、授权与副本关系分散，无法导出给审核方",
        ],
        "questions": [
            "20 张图片中哪些带有显式 AI 标识、在哪个位置？（判断正确 ≥18 张为得分条件，目标 20/20）",
            "隐式标识写入副本后，用独立读取器能否逐字段读回？",
            "每件作品的素材来源登记能否导出并重新导入？",
        ],
        "scoring": [
            {"item": "导师现场给 20 张图片，判断正确 ≥18 张", "points": 40},
            {"item": "元数据写入后可读回", "points": 25},
            {"item": "登记表可导出", "points": 20},
            {"item": "说明完整", "points": 15},
        ],
        "redLines": ["工具不得用于去除他人标识（本工具无去除、遮挡、覆盖标识的功能或接口；原图只读；已有标识冲突即停止）"],
        "scope": SCOPE,
        "status": {"api": {"state": "ready", "version": VERSION, "commit": git_commit(), "env": get_settings().env}, **comps},
        "disclaimers": ["未检出不代表非 AI 生成", "检测与登记不是法律意见或版权确权", "测试卡为程序合成样本，不是法定合规样例", "示例分不是老师打分"],
        "fixtures": [{"name": k, "mime": v[0], "description": v[1], "url": f"/api/v1/judge/fixtures/{k}"} for k, v in PUBLIC_FIXTURES.items()],
        "script": [
            {"minute": "0–1", "title": "业务问题与素材", "screen": "/judge", "action": "说明痛点与评分表，下载 blind-20.zip"},
            {"minute": "1–2", "title": "主功能：批量检查", "screen": "/?demo=1", "action": "导入盲测包，查看进度与检出结果"},
            {"minute": "2–3", "title": "新输入或分支：定位与复核", "screen": "/works/:id/locate", "action": "放大核对识别框，确认或纠正"},
            {"minute": "3–4", "title": "异常与红线", "screen": "/works/:id/label", "action": "未授权写入被拒、已有标识冲突停止、二次写入被拒、损坏文件"},
            {"minute": "4–5", "title": "下载成果与对照验收", "screen": "/archive", "action": "读回比对、导出登记表、封存后对答案"},
        ],
    }


@router.get("/fixtures", summary="测试材料列表（答案表需封存后在本演示空间下载）")
def fixtures():
    s = get_settings()
    out = []
    for name, (mime, desc) in PUBLIC_FIXTURES.items():
        data = (s.fixtures_dir / name).read_bytes()
        out.append({"name": name, "mime": mime, "description": desc, "sizeBytes": len(data), "sha256": sha256_bytes(data), "url": f"/api/v1/judge/fixtures/{name}"})
    return {"items": out, "answerKey": {"name": ANSWER_FIXTURE, "gated": True, "note": "须先在本演示空间封存预测，再由评分逻辑打开"}}


@router.get("/fixtures/{name}", summary="下载测试材料（真实字节）")
def fixture(name: str, request: Request, p: Principal = Depends(current)):
    s = get_settings()
    if name == ANSWER_FIXTURE:
        if p.role != "judge":
            raise ApiError("FORBIDDEN", "答案表仅在评委演示空间封存预测后提供")
        if one(request.state.db, "SELECT id FROM seals WHERE workspace_id=? LIMIT 1", (p.workspace_id,)) is None:
            raise ApiError("NOT_SEALED")
        mime = "text/csv"
    elif name in PUBLIC_FIXTURES:
        mime = PUBLIC_FIXTURES[name][0]
    else:
        raise ApiError("NOT_FOUND")
    data = (s.fixtures_dir / name).read_bytes()
    return Response(data, media_type=mime, headers={"Content-Disposition": f"attachment; filename=\"{name}\"", "X-Content-SHA256": sha256_bytes(data)})


# ---------------- demo space ----------------

@router.post("/demo/load", status_code=201, summary="一键加载本次演示样本（blind-20 + authorized.png）到当前演示空间")
def demo_load(request: Request, p: Principal = Depends(require_judge)):
    from ..judge.cases import blind_zip_names, fixture as fx, read_zip_images

    s = get_settings()
    conn = request.state.db
    limiter.check("demo_load", p.workspace_id, 6)
    imgs = read_zip_images(fx("blind-20.zip"), s.max_upload_bytes)
    with tx(conn):
        bid = new_id("bat")
        conn.execute("INSERT INTO batches (id, workspace_id, name, kind, created_at) VALUES (?,?,?,?,?)", (bid, p.workspace_id, "盲测包 blind-20", "blind", now_iso()))
        ingest(conn, request, p, bid, imgs, kind="blind")
        bid2 = new_id("bat")
        conn.execute("INSERT INTO batches (id, workspace_id, name, kind, created_at) VALUES (?,?,?,?,?)", (bid2, p.workspace_id, "授权样本", "upload", now_iso()))
        ingest(conn, request, p, bid2, [("authorized.png", fx("authorized.png"))])
    del blind_zip_names
    return {"blindBatch": batch_out(conn, one(conn, "SELECT * FROM batches WHERE id=?", (bid,))),
            "authorizedBatch": batch_out(conn, one(conn, "SELECT * FROM batches WHERE id=?", (bid2,)))}


class ResetIn(BaseModel):
    confirm: str


@router.post("/demo/reset", summary="重置本次演示空间（只清本演示 ID 的数据，需输入确认短语）")
def demo_reset(body: ResetIn, request: Request, p: Principal = Depends(require_judge)):
    conn = request.state.db
    expected = f"RESET {p.demo_code}"
    if body.confirm.strip() != expected:
        raise ApiError("CONFIRMATION_REQUIRED", details={"expected": expected})
    counts = {}
    with tx(conn):
        for table in ("case_runs", "scores", "seals", "metadata_readbacks", "evidence", "sources", "exports", "reviews", "detections", "jobs",
                      "batch_items", "artifacts", "works", "batches", "idempotency_keys"):
            if table == "batch_items":
                cur = conn.execute("DELETE FROM batch_items WHERE batch_id IN (SELECT id FROM batches WHERE workspace_id=?)", (p.workspace_id,))
            else:
                cur = conn.execute(f"DELETE FROM {table} WHERE workspace_id=?", (p.workspace_id,))
            counts[table] = cur.rowcount
        audit(conn, request, p, "demo.reset", "workspace", p.workspace_id, counts)
    storage.remove_workspace_files(p.workspace_id)
    return {"reset": True, "demoCode": p.demo_code, "deleted": counts}


# ---------------- blind test ----------------

@router.post("/blind/import", status_code=201, summary="导入盲测图（zip 或多张图片），建盲测批次并异步检测")
async def blind_import(request: Request, files: list[UploadFile] = File(...), name: str = Form(default=""), p: Principal = Depends(require_judge)):
    from ..judge.cases import read_zip_images

    s = get_settings()
    uploads: list[tuple[str, bytes]] = []
    for f in files:
        data = await f.read(60 * 1024 * 1024 + 1)
        if data[:4] == b"PK\x03\x04":
            uploads += read_zip_images(data, s.max_upload_bytes)
        else:
            uploads.append((f.filename or "unnamed", data))
    if not uploads or len(uploads) > s.max_files_per_batch:
        raise ApiError("VALIDATION_ERROR", f"需要 1–{s.max_files_per_batch} 张图片", details={"count": len(uploads)})
    conn = request.state.db
    with tx(conn):
        bid = new_id("bat")
        conn.execute("INSERT INTO batches (id, workspace_id, name, kind, created_at) VALUES (?,?,?,?,?)", (bid, p.workspace_id, name.strip()[:80] or "评委盲测", "blind", now_iso()))
        ingest(conn, request, p, bid, uploads, kind="blind")
    return batch_out(conn, one(conn, "SELECT * FROM batches WHERE id=?", (bid,)))


def _prediction(status: str) -> str:
    return {"detected": "visible", "confirmed_present": "visible", "not_detected": "absent", "confirmed_absent": "absent", "review": "pending"}.get(status, "failed")


@router.post("/blind/{batch_id}/seal", status_code=201, summary="封存预测与原图哈希（之后才能打开答案）")
def seal(batch_id: str, request: Request, p: Principal = Depends(require_judge)):
    conn = request.state.db
    b = owned(conn, "batches", batch_id, p)
    if b["kind"] != "blind":
        raise ApiError("VALIDATION_ERROR", "只能封存盲测批次")
    if one(conn, "SELECT id FROM seals WHERE batch_id=?", (batch_id,)):
        raise ApiError("ALREADY_SEALED")
    pending = one(conn, "SELECT COUNT(*) AS n FROM jobs WHERE batch_id=? AND status IN ('queued','running')", (batch_id,))["n"]
    if pending:
        raise ApiError("JOBS_PENDING", details={"pending": pending})
    saig_pending = one(conn, "SELECT COUNT(*) AS n FROM second_opinions WHERE batch_id=? AND status IN ('queued','running')", (batch_id,))["n"]
    if saig_pending:
        raise ApiError("JOBS_PENDING", "SAIG 第二意见仍在进行", details={"pending": saig_pending, "kind": "second_opinion"})
    # SAIG opinions requested for this batch by the judge (explicit, before sealing) become a separate,
    # third prediction set; the local machine/human predictions are built exactly as before.
    saig_rows = {}
    for o in rows(conn, "SELECT * FROM second_opinions WHERE batch_id=? ORDER BY created_at", (batch_id,)):
        saig_rows[o["work_id"]] = o
    saig_requested = bool(saig_rows)
    items = []
    for bi in rows(conn, "SELECT * FROM batch_items WHERE batch_id=? ORDER BY position", (batch_id,)):
        if bi["work_id"] is None:
            items.append({"uploadName": bi["upload_name"], "sha256": None, "workId": None, "rejected": bi["error_code"],
                          "machine": {"prediction": "failed", "location": None}, "human": {"prediction": "failed", "location": None},
                          **({"saig": {"prediction": "failed", "location": None}} if saig_requested else {})})
            continue
        w = one(conn, "SELECT * FROM works WHERE id=?", (bi["work_id"],))
        data = storage.absolute(w["storage_path"]).read_bytes()
        det = one(conn, "SELECT * FROM detections WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
        rev = one(conn, "SELECT * FROM reviews WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
        job = one(conn, "SELECT * FROM jobs WHERE work_id=? ORDER BY created_at DESC LIMIT 1", (w["id"],))
        machine_status = effective_status(det, None, job)
        human_status = effective_status(det, rev, job)
        items.append({
            "uploadName": bi["upload_name"], "workId": w["id"], "sha256": sha256_bytes(data), "storedSha256": w["sha256"],
            "machine": {"prediction": _prediction(machine_status), "status": machine_status, "location": det["location"] if det else None,
                        "confidence": det["top_confidence"] if det else None, "detectionId": det["id"] if det else None},
            "human": {"prediction": _prediction(human_status), "status": human_status,
                      "location": (rev["location"] if rev and rev["decision"] == "present" else (det["location"] if det else None)),
                      "reviewId": rev["id"] if rev else None, "reviewer": rev["reviewer"] if rev else None},
        })
        if saig_requested:
            o = saig_rows.get(w["id"])
            if o is None:
                items[-1]["saig"] = {"prediction": "not_requested", "location": None}
            elif o["status"] == "ok":
                r = o["result"]
                items[-1]["saig"] = {"prediction": r["prediction"], "location": r.get("topLocation"), "opinionId": o["id"], "model": o["model"]}
            else:
                items[-1]["saig"] = {"prediction": "failed", "location": None, "opinionId": o["id"], "errorCode": o["error_code"]}
    from ..detect.ocr import engine_version

    payload = {"batchId": batch_id, "sealedAt": now_iso(), "engine": engine_version(), "items": items}
    if saig_requested:
        payload["saigRequested"] = True
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    sid = new_id("seal")
    with tx(conn):
        conn.execute("INSERT INTO seals (id, workspace_id, batch_id, payload_json, payload_sha256, created_at) VALUES (?,?,?,?,?,?)",
                     (sid, p.workspace_id, batch_id, canonical, sha256_bytes(canonical.encode()), now_iso()))
        conn.execute("UPDATE batches SET status='sealed' WHERE id=?", (batch_id,))
        audit(conn, request, p, "blind.seal", "seal", sid, {"items": len(items)})
    return seal_out(one(conn, "SELECT * FROM seals WHERE id=?", (sid,)))


def seal_out(s: dict) -> dict:
    return {"id": s["id"], "batchId": s["batch_id"], "payloadSha256": s["payload_sha256"], "createdAt": s["created_at"], "payload": s["payload"]}


@router.get("/seals", summary="本演示空间的封存记录")
def list_seals(request: Request, p: Principal = Depends(require_judge)):
    conn = request.state.db
    return {"items": [seal_out(s) for s in rows(conn, "SELECT * FROM seals WHERE workspace_id=? ORDER BY created_at DESC", (p.workspace_id,))]}


@router.post("/seals/{seal_id}/score", status_code=201, summary="隔离评分：此时才打开答案表（默认 fixtures，或评委上传的答案 CSV）")
async def score_seal(seal_id: str, request: Request, answer: Optional[UploadFile] = File(default=None), p: Principal = Depends(require_judge)):
    from ..judge import scoring  # imported only here, after a seal exists

    conn = request.state.db
    s = owned(conn, "seals", seal_id, p)
    payload = s["payload"]
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if sha256_bytes(canonical.encode()) != s["payload_sha256"]:
        raise ApiError("CONFLICT", "封存内容校验失败（已被改动）")
    if answer is not None:
        data = await answer.read(1024 * 1024)
        source = f"uploaded:{answer.filename}"
    else:
        data, source = scoring.default_answer_key()
    try:
        answers = scoring.parse_answer_key(data)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ApiError("VALIDATION_ERROR", f"答案表格式错误：{exc}")
    sealed = [i for i in payload["items"] if i.get("sha256")]
    report = {"machine": scoring.score(sealed, answers, "machine"), "human": scoring.score(sealed, answers, "human"),
              "sealSha256": s["payload_sha256"], "sealedAt": payload["sealedAt"], "answerSource": source,
              "rejectedAtImport": [i["uploadName"] for i in payload["items"] if not i.get("sha256")],
              "note": "待复核与失败均计入分母；人工纠正发生在封存前，封存后不可修改；示例分不是老师打分"}
    if payload.get("saigRequested"):
        report["saig"] = scoring.score(sealed, answers, "saig")
        report["saig"]["source"] = "SAIG 外部大模型第二意见（评委显式开启，单独报告，不改变本地预测）"
    sc_id = new_id("score")
    with tx(conn):
        conn.execute("INSERT INTO scores (id, workspace_id, seal_id, answer_source, answer_sha256, report_json, created_at) VALUES (?,?,?,?,?,?,?)",
                     (sc_id, p.workspace_id, seal_id, source, scoring.answer_sha(data), json.dumps(report, ensure_ascii=False), now_iso()))
        audit(conn, request, p, "blind.score", "score", sc_id, {"machineCorrect": report["machine"]["correct"], "humanCorrect": report["human"]["correct"]})
    return {"id": sc_id, "sealId": seal_id, "answerSource": source, "answerSha256": scoring.answer_sha(data), "report": report, "createdAt": now_iso()}


@router.get("/scores", summary="本演示空间的评分记录")
def list_scores(request: Request, p: Principal = Depends(require_judge)):
    conn = request.state.db
    return {"items": [{"id": s["id"], "sealId": s["seal_id"], "answerSource": s["answer_source"], "answerSha256": s["answer_sha256"],
                       "report": s["report"], "createdAt": s["created_at"]}
                      for s in rows(conn, "SELECT * FROM scores WHERE workspace_id=? ORDER BY created_at DESC", (p.workspace_id,))]}


# ---------------- cases ----------------

AUTOMATED = {f"25-{i:02d}" for i in range(1, 24)}


@router.get("/cases", summary="cases.json 全部用例 + 本演示空间的最近一次执行")
def list_cases(request: Request, p: Principal = Depends(current)):
    from ..judge.cases import load_cases

    conn = request.state.db
    out = []
    for c in load_cases():
        last = None
        if p.role == "judge":
            r = one(conn, "SELECT * FROM case_runs WHERE workspace_id=? AND case_id=? ORDER BY created_at DESC LIMIT 1", (p.workspace_id, c["id"]))
            last = run_out(r) if r else None
        out.append({**c, "automated": c["id"] in AUTOMATED, "lastRun": last})
    return {"items": out}


def run_out(r: dict) -> dict:
    return {"id": r["id"], "caseId": r["case_id"], "verdict": r["verdict"], "startedAt": r["started_at"], "durationMs": r["duration_ms"],
            "input": r["input"], "result": r["result"], "expected": r["expected"], "basis": r["basis"], "evidence": r["evidence"],
            "error": r["error"], "createdAt": r["created_at"]}


def _exec_case(request: Request, p: Principal, case: dict) -> dict:
    from ..judge.cases import Recorder, run_case

    token = request.headers.get("authorization", "")[7:]
    base = str(request.base_url)
    rec = Recorder(base, token)
    started = now_iso()
    t0 = time.perf_counter()
    error = None
    try:
        out = run_case(rec, case)
    except TimeoutError as exc:
        out = {"result": {}, "verdict": "blocked", "basis": f"无法执行：{exc}"}
        error = str(exc)
    except Exception as exc:
        out = {"result": {}, "verdict": "fail", "basis": "执行异常"}
        error = f"{type(exc).__name__}: {exc}"
    finally:
        rec.close()
    ms = int((time.perf_counter() - t0) * 1000)
    conn = request.state.db
    rid = new_id("run")
    evidence = {"requests": rec.log, "artifacts": out.get("artifacts", []), "mode": "real local execution (not sandbox, not replay)"}
    with tx(conn):
        conn.execute(
            "INSERT INTO case_runs (id, workspace_id, case_id, verdict, started_at, duration_ms, input_json, result_json, expected, basis, evidence_json, error, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, p.workspace_id, case["id"], out["verdict"], started, ms, json.dumps({"input": case["input"], "tag": case["tag"]}, ensure_ascii=False),
             json.dumps(out.get("result", {}), ensure_ascii=False), case["expected"], out["basis"], json.dumps(evidence, ensure_ascii=False), error, now_iso()),
        )
        audit(conn, request, p, "case.run", "case", case["id"], {"verdict": out["verdict"]})
    return run_out(one(conn, "SELECT * FROM case_runs WHERE id=?", (rid,)))


@router.post("/cases/{case_id}/run", status_code=201, summary="单题实测：先真实执行，再与预期比对")
def run_one(case_id: str, request: Request, p: Principal = Depends(require_judge)):
    from ..judge.cases import load_cases

    limiter.check("case_run", p.workspace_id, 120)
    case = next((c for c in load_cases() if c["id"] == case_id), None)
    if case is None:
        raise ApiError("NOT_FOUND", details={"caseId": case_id})
    return _exec_case(request, p, case)


@router.post("/cases/run-all", status_code=201, summary="批量重测全部可自动化用例")
def run_all(request: Request, p: Principal = Depends(require_judge)):
    from ..judge.cases import load_cases

    limiter.check("case_run_all", p.workspace_id, 4)
    results = [_exec_case(request, p, c) for c in load_cases() if c["id"] in AUTOMATED]
    summary = {v: sum(1 for r in results if r["verdict"] == v) for v in ("pass", "fail", "blocked", "needs_review", "untested")}
    return {"summary": summary, "items": results}


@router.get("/runs", summary="本演示空间的执行记录")
def list_runs(request: Request, p: Principal = Depends(require_judge), case_id: Optional[str] = None):
    conn = request.state.db
    if case_id:
        items = rows(conn, "SELECT * FROM case_runs WHERE workspace_id=? AND case_id=? ORDER BY created_at DESC", (p.workspace_id, case_id))
    else:
        items = rows(conn, "SELECT * FROM case_runs WHERE workspace_id=? ORDER BY created_at DESC LIMIT 200", (p.workspace_id,))
    return {"items": [run_out(r) for r in items]}


@router.get("/report", summary="导出报告（JSON 或 CSV）")
def report(request: Request, format: str = "json", p: Principal = Depends(require_judge)):
    from ..judge.cases import load_cases

    conn = request.state.db
    cases = load_cases()
    latest = {}
    for c in cases:
        r = one(conn, "SELECT * FROM case_runs WHERE workspace_id=? AND case_id=? ORDER BY created_at DESC LIMIT 1", (p.workspace_id, c["id"]))
        latest[c["id"]] = run_out(r) if r else None
    scores = [{"id": s["id"], "answerSource": s["answer_source"], "report": {k: (v if k not in ("machine", "human", "saig") else {kk: vv for kk, vv in v.items() if kk != "rows"}) for k, v in s["report"].items()}, "createdAt": s["created_at"]}
              for s in rows(conn, "SELECT * FROM scores WHERE workspace_id=? ORDER BY created_at DESC", (p.workspace_id,))]
    env = {"env": get_settings().env, "apiVersion": VERSION, "commit": git_commit(), "demoCode": p.demo_code, "generatedAt": now_iso(),
           "mode": "real local execution; OCR=RapidOCR local; reader=ExifTool separate process; no sandbox/stub"}
    summary = {v: sum(1 for c in cases if (latest[c["id"]] or {}).get("verdict", "untested") == v) for v in ("pass", "fail", "blocked", "needs_review", "untested")}
    if format == "csv":
        buf = io.StringIO()
        wr = csv.writer(buf, lineterminator="\r\n")
        wr.writerow(["# 示例分不是老师打分；题号 #25；环境", json.dumps(env, ensure_ascii=False)])
        wr.writerow(["用例", "标签", "输入", "预期", "判定", "判定依据", "执行时间", "耗时ms", "真实/沙箱", "证据(产物)", "错误"])
        for c in cases:
            r = latest[c["id"]]
            from ..csvsafe import guard

            wr.writerow([guard(x) for x in [c["id"], c["tag"], c["input"], c["expected"], (r or {}).get("verdict", "untested"), (r or {}).get("basis", "未测"),
                                           (r or {}).get("startedAt", ""), (r or {}).get("durationMs", ""), "真实本地执行" if r else "",
                                           ";".join(a["url"] for a in ((r or {}).get("evidence") or {}).get("artifacts", [])), (r or {}).get("error") or ""]])
        data = ("\ufeff" + buf.getvalue()).encode("utf-8")
        return Response(data, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f"attachment; filename=\"judge-report-25.csv\"; filename*=UTF-8''{quote('评委报告-25.csv')}"})
    body = {"caseNo": "#25", "headerNote": "示例分不是老师打分", "environment": env, "summary": summary,
            "cases": [{**c, "latestRun": latest[c["id"]]} for c in cases], "blindScores": scores}
    data = json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8")
    return Response(data, media_type="application/json", headers={"Content-Disposition": "attachment; filename=\"judge-report-25.json\""})
