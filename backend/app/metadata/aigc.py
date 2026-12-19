"""GB 45438-2025 Annex E implicit-label value, carried as XMP per TC260-PG-20259A §6.

Facts used (see docs/standards.md for sources and gaps):
  * namespace URI  http://www.tc260.org.cn/ns/AIGC/1.0/   prefix TC260   property AIGC
  * value: JSON string with 7 keys in this order:
      Label, ContentProducer, ProduceID, ReservedCode1, ContentPropagator, PropagateID, ReservedCode2
  * Label: "1" = AI generated (属于), "2" = possibly (可能为), "3" = suspected (疑似为)
  * Annex E j): values mainly printable ASCII 0x21, 0x23-0x5B, 0x5D-0x7E (no space, no '"' or '\\')
  * Note 1: on first write by the generating provider ContentPropagator = ContentProducer and
    PropagateID = ProduceID.
  * §6.1 c): only one implicit label may remain in a file.
"""
from __future__ import annotations

import json
import re
from typing import Any

NS_URI = "http://www.tc260.org.cn/ns/AIGC/1.0/"
NS_PREFIX = "TC260"
PROPERTY = "AIGC"
FIELDS = ["Label", "ContentProducer", "ProduceID", "ReservedCode1", "ContentPropagator", "PropagateID", "ReservedCode2"]
REQUIRED = ["Label", "ContentProducer", "ProduceID", "ContentPropagator", "PropagateID"]
LABEL_VALUES = {"1": "属于人工智能生成合成内容", "2": "可能为人工智能生成合成内容", "3": "疑似为人工智能生成合成内容"}
ANNEX_E_CHARS = re.compile(r"^[\x21\x23-\x5B\x5D-\x7E]*$")
# TC260-PG-20252A provider code structure (secondary source): 27 chars
PROVIDER_CODE_RE = re.compile(r"^00[12][0-9A-Z][0-9A-Z]{18}[12][0-9A-Z]{4}$")


def build_fields(values: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for key in FIELDS:
        v = values.get(key)
        out[key] = "" if v is None else str(v)
    if not out["ContentPropagator"]:
        out["ContentPropagator"] = out["ContentProducer"]
    if not out["PropagateID"]:
        out["PropagateID"] = out["ProduceID"]
    return out


def validate_fields(fields: dict[str, str]) -> list[dict[str, str]]:
    """Return a list of {field, problem} items; empty means the value set is well-formed."""
    problems: list[dict[str, str]] = []
    for key in REQUIRED:
        if not fields.get(key):
            problems.append({"field": key, "problem": "必填要素为空（GB 45438-2025 6.1 a)）"})
    if fields.get("Label") and fields["Label"] not in LABEL_VALUES:
        problems.append({"field": "Label", "problem": "取值应为 1/2/3（附录 E）"})
    for key in FIELDS:
        v = fields.get(key, "")
        if v and not ANNEX_E_CHARS.match(v):
            problems.append({"field": key, "problem": "含附录 E j) 范围外字符（空格、双引号、反斜杠或非 ASCII）"})
        if len(v) > 256:
            problems.append({"field": key, "problem": "长度超过 256（本工具限制）"})
    return problems


def serialize(fields: dict[str, str]) -> str:
    """Compact JSON with keys in Annex E order (TC260-PG-20259A §6 b) form, no outer wrapper)."""
    return json.dumps({k: fields.get(k, "") for k in FIELDS}, ensure_ascii=True, separators=(",", ":"))


def parse_value(value: str) -> tuple[dict[str, str] | None, list[str]]:
    """Parse an AIGC value. Accepts the wrapped Annex E form too, but reports it."""
    notes: list[str] = []
    try:
        obj = json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return None, ["值不是合法 JSON"]
    if isinstance(obj, dict) and set(obj.keys()) == {"AIGC"} and isinstance(obj["AIGC"], dict):
        obj = obj["AIGC"]
        notes.append("值带外层 {\"AIGC\":…} 包装（附录 E 形式），XMP 指南形式不带包装")
    if not isinstance(obj, dict):
        return None, ["JSON 顶层不是对象"]
    unknown = [k for k in obj if k not in FIELDS]
    if unknown:
        notes.append("含非附录 E 键名: " + ",".join(unknown))
    return {k: ("" if obj.get(k) is None else str(obj.get(k))) for k in FIELDS if k in obj}, notes


def provider_code_status(code: str) -> str:
    if not code:
        return "missing"
    if PROVIDER_CODE_RE.match(code):
        return "structure_ok_unverified"
    return "not_a_registered_code_format"
