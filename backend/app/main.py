"""FastAPI application: 印核 AIGC 作品标识和版权自查 API (prefix /api/v1)."""
from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import VERSION, get_settings
from .db import connect, migrate
from .errors import ApiError

log = logging.getLogger("yinhe")
if not log.handlers:  # app logs (already redacted at the source) next to uvicorn's access log
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(levelname)s:     %(name)s %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="印核 · AIGC 作品标识和版权自查 API",
        version=VERSION,
        description=(
            "本地运行的 AIGC 作品显式标识检测（像素 OCR）、授权补标副本、GB 45438-2025 隐式标识写入副本与独立读回、"
            "来源登记与导出。检测与登记不是法律意见或版权确权；未检出不代表非 AI 生成。本 API 不提供去除、遮挡或覆盖已有标识的功能。"
        ),
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
        redoc_url=None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.allowed_origins,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-Id"],
        expose_headers=["X-Request-Id", "X-Content-SHA256", "Content-Disposition", "Idempotent-Replay"],
    )

    boot = connect()
    migrate(boot)
    boot.close()

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        if len(rid) > 64 or not rid.replace("-", "").isalnum():
            rid = uuid.uuid4().hex[:16]
        request.state.request_id = rid
        request.state.db = connect()
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request.state.db.close()
        response.headers["X-Request-Id"] = rid
        response.headers["X-Response-Time-Ms"] = str(int((time.perf_counter() - t0) * 1000))
        log.info("%s %s %s %s", rid, request.method, request.url.path, response.status_code)
        return response

    def err(request: Request, code: str, status: int, message: str, details: dict | None = None) -> JSONResponse:
        rid = getattr(request.state, "request_id", None)
        resp = JSONResponse({"error": {"code": code, "message": message, "requestId": rid, "details": details or {}}}, status_code=status)
        if rid:
            resp.headers["X-Request-Id"] = rid
        if code == "RATE_LIMITED" and details and "retryAfterSeconds" in details:
            resp.headers["Retry-After"] = str(details["retryAfterSeconds"])
        return resp

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        return err(request, exc.code, exc.status, exc.message, exc.details)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        problems = [{"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")} for e in exc.errors()]
        return err(request, "VALIDATION_ERROR", 422, "请求字段不合法", {"problems": problems})

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = {404: "NOT_FOUND", 405: "FORBIDDEN" if request.method in ("PUT", "PATCH", "DELETE") else "NOT_FOUND"}.get(exc.status_code, "INTERNAL_ERROR")
        return err(request, code, exc.status_code, str(exc.detail))

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error %s", getattr(request.state, "request_id", None))
        return err(request, "INTERNAL_ERROR", 500, "服务内部错误，请凭 requestId 查日志")

    from .routers import artifacts, judge, llm, metadata, sources, system, works

    for r in (system.router, works.router, artifacts.router, metadata.router, sources.router, judge.router, llm.router):
        app.include_router(r, prefix="/api/v1")

    @app.on_event("startup")
    def _recover_saig() -> None:
        from .db import connect, pending_migrations
        from .llm import service

        conn = connect()
        try:
            if not pending_migrations(conn):
                service.recover_interrupted(conn)
        finally:
            conn.close()
    return app


app = create_app()
