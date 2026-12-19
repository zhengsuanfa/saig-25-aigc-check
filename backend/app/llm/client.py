"""SAIG chat-completions client: concurrency cap, sliding-window rate limit, classified errors,
bounded retries with backoff (never for 401/403/400), request ids, redacted logs."""
from __future__ import annotations

import logging
import random
import re
import threading
import time
from collections import deque
from typing import Any, Callable

import httpx

from .config import LlmSettings

log = logging.getLogger("yinhe.llm")

# code -> (our HTTP status, message, retryable)
LLM_ERRORS: dict[str, tuple[int, str, bool]] = {
    "LLM_NOT_CONFIGURED": (503, "SAIG 大模型未配置（缺少 SAIG_BASE_URL / SAIG_API_KEY / SAIG_MODEL）", False),
    "LLM_AUTH": (502, "SAIG 拒绝了凭据（401），请检查 SAIG_API_KEY；不重试", False),
    "LLM_FORBIDDEN": (502, "SAIG 拒绝访问该模型（403）；不重试", False),
    "LLM_BAD_REQUEST": (502, "SAIG 认为请求不合法（4xx）；不重试", False),
    "LLM_RATE_LIMITED": (429, "SAIG 限流（429），已按退避重试仍未成功", True),
    "LLM_UPSTREAM": (502, "SAIG 上游故障（5xx），已按退避重试仍未成功", True),
    "LLM_TIMEOUT": (504, "SAIG 调用超时，已按退避重试仍未成功", True),
    "LLM_NETWORK": (502, "无法连接 SAIG 网关", True),
    "LLM_BAD_RESPONSE": (502, "SAIG 返回内容无法解析", False),
    "LLM_SCHEMA_INVALID": (502, "模型输出多次修复后仍不符合要求的结构，已放弃（未使用任何未校验内容）", False),
    "LLM_LOCAL_RATE_LIMITED": (429, "本机对 SAIG 调用限流：每分钟次数已达上限", False),
    "LLM_BUSY": (503, "SAIG 并发调用已满，排队超时", False),
}


class LlmError(Exception):
    def __init__(self, code: str, message: str | None = None, *, http_status: int | None = None,
                 upstream_request_id: str | None = None, attempts: int = 0, retry_after: float | None = None,
                 details: dict | None = None):
        self.code = code
        self.message = message or LLM_ERRORS.get(code, (502, "SAIG 调用失败", False))[1]
        self.http_status = http_status
        self.upstream_request_id = upstream_request_id
        self.attempts = attempts
        self.retry_after = retry_after
        self.details = details or {}
        super().__init__(f"{code}: {self.message}")

    @property
    def retryable(self) -> bool:
        return LLM_ERRORS.get(self.code, (0, "", False))[2]


_BEARER = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]+")
_SKLIKE = re.compile(r"\b(sk|ak|key)[-_][A-Za-z0-9]{8,}\b")


def redact_text(text: str, secret: str = "") -> str:
    out = text or ""
    if secret:
        out = out.replace(secret, "***")
    out = _BEARER.sub(r"\1***", out)
    return _SKLIKE.sub("***", out)


def _classify(status: int) -> str:
    if status == 401:
        return "LLM_AUTH"
    if status == 403:
        return "LLM_FORBIDDEN"
    if status == 429:
        return "LLM_RATE_LIMITED"
    if status >= 500:
        return "LLM_UPSTREAM"
    return "LLM_BAD_REQUEST"


class SaigClient:
    def __init__(self, settings: LlmSettings, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.settings = settings
        self._sleep = sleep
        self._sem = threading.BoundedSemaphore(settings.max_concurrency)
        self._window: deque[float] = deque()
        self._lock = threading.Lock()
        self._http = httpx.Client(transport=transport, timeout=settings.timeout_s, follow_redirects=False)
        self.in_flight = 0

    # ------------------------------------------------------------------ limits
    def _take_rate_slot(self) -> None:
        now = time.monotonic()
        with self._lock:
            while self._window and now - self._window[0] >= 60.0:
                self._window.popleft()
            if len(self._window) >= self.settings.rate_per_min:
                retry = 60.0 - (now - self._window[0])
                raise LlmError("LLM_LOCAL_RATE_LIMITED", retry_after=round(retry, 1),
                               details={"ratePerMinute": self.settings.rate_per_min, "retryAfterSeconds": int(retry) + 1})
            self._window.append(now)

    def _backoff(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return max(0.0, min(retry_after, 8.0))
        return min(8.0, 0.6 * (2 ** (attempt - 1))) + random.uniform(0, 0.25)

    # ------------------------------------------------------------------ call
    def chat(self, messages: list[dict[str, Any]], *, purpose: str, model: str | None = None, timeout: float | None = None,
             max_tokens: int = 800, temperature: float = 0.2, request_id: str | None = None) -> dict:
        s = self.settings
        if not s.configured:
            raise LlmError("LLM_NOT_CONFIGURED")
        model = model or s.text_model
        self._take_rate_slot()
        if not self._sem.acquire(timeout=s.queue_wait_s):
            raise LlmError("LLM_BUSY", details={"maxConcurrency": s.max_concurrency})
        self.in_flight += 1
        t0 = time.perf_counter()
        attempts = 0
        last: LlmError | None = None
        try:
            body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
            headers = {"Authorization": f"Bearer {s.api_key}", "Content-Type": "application/json"}
            if request_id:
                headers["X-Request-Id"] = request_id
            while attempts <= s.max_retries:
                attempts += 1
                upstream_rid = None
                try:
                    r = self._http.post(f"{s.base_url}/chat/completions", json=body, headers=headers, timeout=timeout or s.timeout_s)
                    upstream_rid = r.headers.get("x-request-id")
                except httpx.TimeoutException:
                    last = LlmError("LLM_TIMEOUT", attempts=attempts)
                except httpx.TransportError as exc:
                    last = LlmError("LLM_NETWORK", attempts=attempts, details={"error": type(exc).__name__})
                else:
                    if r.status_code == 200:
                        try:
                            data = r.json()
                            text = data["choices"][0]["message"].get("content")
                            if isinstance(text, list):  # some gateways return content parts
                                text = "".join(p.get("text", "") for p in text if isinstance(p, dict))
                            if not isinstance(text, str):
                                raise ValueError("no text content")
                        except (ValueError, KeyError, IndexError, TypeError):
                            raise LlmError("LLM_BAD_RESPONSE", http_status=200, upstream_request_id=upstream_rid, attempts=attempts)
                        latency = int((time.perf_counter() - t0) * 1000)
                        log.info("saig ok purpose=%s model=%s attempts=%d latency_ms=%d upstream_rid=%s rid=%s",
                                 purpose, data.get("model") or model, attempts, latency, upstream_rid, request_id)
                        return {"text": text, "model": data.get("model") or model, "upstreamRequestId": upstream_rid,
                                "latencyMs": latency, "attempts": attempts, "usage": data.get("usage") or {}}
                    code = _classify(r.status_code)
                    ra = r.headers.get("retry-after")
                    try:
                        retry_after = float(ra) if ra else None
                    except ValueError:
                        retry_after = None
                    excerpt = redact_text(r.text[:200], s.api_key)
                    last = LlmError(code, http_status=r.status_code, upstream_request_id=upstream_rid, attempts=attempts,
                                    retry_after=retry_after, details={"upstreamStatus": r.status_code, "upstreamExcerpt": excerpt})
                log.warning("saig error purpose=%s model=%s code=%s http=%s attempt=%d upstream_rid=%s rid=%s",
                            purpose, model, last.code, last.http_status, attempts, last.upstream_request_id, request_id)
                if not last.retryable or attempts > s.max_retries:
                    break
                self._sleep(self._backoff(attempts, last.retry_after))
            assert last is not None
            last.attempts = attempts
            raise last
        finally:
            self.in_flight -= 1
            self._sem.release()

    def list_models(self, timeout: float = 5.0) -> tuple[bool, dict]:
        """Unbilled reachability/credential check (GET /models)."""
        s = self.settings
        if not s.configured:
            return False, {"code": "LLM_NOT_CONFIGURED"}
        try:
            r = self._http.get(f"{s.base_url}/models", headers={"Authorization": f"Bearer {s.api_key}"}, timeout=timeout)
        except httpx.TimeoutException:
            return False, {"code": "LLM_TIMEOUT"}
        except httpx.TransportError as exc:
            return False, {"code": "LLM_NETWORK", "error": type(exc).__name__}
        if r.status_code != 200:
            return False, {"code": _classify(r.status_code), "httpStatus": r.status_code, "upstreamRequestId": r.headers.get("x-request-id")}
        try:
            ids = sorted(m.get("id") for m in r.json().get("data", []) if m.get("id"))
        except (ValueError, AttributeError):
            return False, {"code": "LLM_BAD_RESPONSE"}
        return True, {"models": ids, "upstreamRequestId": r.headers.get("x-request-id"),
                      "textModelListed": s.text_model in ids, "visionModelListed": s.vision_model in ids}
