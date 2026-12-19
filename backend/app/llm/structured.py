"""Structured output: parse the model's JSON, validate it against a pydantic schema, and ask the
model to repair it a bounded number of times. Unvalidated content is never returned."""
from __future__ import annotations

import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from .client import LlmError, SaigClient

T = TypeVar("T", bound=BaseModel)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def extract_json(text: str) -> Any:
    t = _FENCE.sub("", (text or "").strip())
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("回复中没有 JSON 对象")
    return json.loads(t[start:end + 1])


def schema_text(schema: type[BaseModel]) -> str:
    return json.dumps(schema.model_json_schema(), ensure_ascii=False, separators=(",", ":"))


def _problems(exc: Exception) -> list[str]:
    if isinstance(exc, ValidationError):
        return [f"{'.'.join(str(x) for x in e['loc'])}: {e['msg']}" for e in exc.errors()][:8]
    return [str(exc)[:200]]


def chat_structured(client: SaigClient, messages: list[dict], schema: type[T], *, purpose: str, model: str | None = None,
                    max_repairs: int | None = None, **kw) -> tuple[T, dict]:
    """Returns (validated object, meta). meta carries every call made (for the call log)."""
    limit = client.settings.max_repairs if max_repairs is None else max_repairs
    msgs = list(messages)
    calls: list[dict] = []
    repairs = 0
    while True:
        res = client.chat(msgs, purpose=purpose if not repairs else f"{purpose}.repair", model=model, **kw)
        calls.append(res)
        try:
            obj = schema.model_validate(extract_json(res["text"]))
            return obj, {"repairs": repairs, "calls": calls, "model": res["model"],
                         "upstreamRequestId": res["upstreamRequestId"], "latencyMs": sum(c["latencyMs"] for c in calls)}
        except (ValueError, ValidationError) as exc:
            problems = _problems(exc)
            if repairs >= limit:
                err = LlmError("LLM_SCHEMA_INVALID", upstream_request_id=res["upstreamRequestId"], attempts=res["attempts"],
                               details={"repairs": repairs, "problems": problems})
                err.details["calls"] = len(calls)
                raise err
            repairs += 1
            msgs = msgs + [
                {"role": "assistant", "content": res["text"][:4000]},
                {"role": "user", "content": "上一次输出不符合要求：" + "；".join(problems)
                 + "。请只输出一个符合下面 JSON Schema 的 JSON 对象，不要输出任何其他文字：" + schema_text(schema)},
            ]
