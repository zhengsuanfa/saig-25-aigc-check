"""GB 45438-2025 Annex E implicit-label value, carried as XMP per TC260-PG-20259A §6.

Facts used (see docs/standards.md for sources and gaps):
  * namespace URI  http://www.tc260.org.cn/ns/AIGC/1.0/   prefix TC260   property AIGC
  * value: JSON string with 7 keys in this order:
      Label, ContentProducer, ProduceID, ReservedCode1, ContentPropagator, PropagateID, ReservedCode2
  * Label: "1" = AI generated (属于), "2" = possibly (可能为), "3" = suspected (疑似为)
  * Annex E j): values mainly printable ASCII 0x21, 0x23-0x5B, 0x5D-0x7E (no space, no '"' or '\\')
  * §6.1 a): all five elements are required, including 4) ContentPropagator and 5) PropagateID.
  * Annex E b) 注1 (quoted in FIRST_WRITE_BASIS): when the generation provider first writes the label,
    ContentPropagator = ContentProducer and PropagateID = ProduceID. This tool only ever makes a first
    write (a second write is refused), so an empty propagation element is filled from the producer
    element the operator typed; it is never invented. What was filled is reported (propagation_fill).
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


# (propagation element, producer element it equals on the first write)
PROPAGATION_PAIRS = (("ContentPropagator", "ContentProducer"), ("PropagateID", "ProduceID"))
FIRST_WRITE_BASIS = ("GB 45438-2025 附录 E b) 注1：生成合成服务提供者对人工智能生成合成内容首次写入文件元数据隐式标识时，"
                     "内容传播服务提供者要素与生成合成服务提供者要素一致，内容传播编号要素与内容制作编号要素一致。")


def _text(values: dict[str, Any], key: str) -> str:
    v = values.get(key)
    return "" if v is None else str(v)


def propagation_fill(values: dict[str, Any]) -> list[dict[str, str]]:
    """The propagation elements build_fields copies from the producer elements (only those left empty)."""
    return [{"field": target, "from": source, "value": _text(values, source), "basis": FIRST_WRITE_BASIS}
            for target, source in PROPAGATION_PAIRS if not _text(values, target)]


def propagation_mismatch(fields: dict[str, str]) -> list[str]:
    """Propagation elements the caller set to something other than the producer element (allowed, but
    not what 注1 describes for a first write by the generation provider)."""
    return [target for target, source in PROPAGATION_PAIRS if fields.get(target) and fields.get(target) != fields.get(source)]


def build_fields(values: dict[str, Any]) -> dict[str, str]:
    out = {key: _text(values, key) for key in FIELDS}
    for target, source in PROPAGATION_PAIRS:
        if not out[target]:
            out[target] = out[source]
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
