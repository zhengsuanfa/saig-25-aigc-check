"""CSV export/import for the source register.

* UTF-8 with BOM so Excel opens Chinese correctly.
* Formula-injection guard: a cell starting with = + - @ TAB CR is prefixed with
  an apostrophe; re-import strips exactly that prefix again.
* Contact details are masked on export.
"""
from __future__ import annotations

import csv
import io
import re

FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")

COLUMNS = [
    ("code", "作品编号"), ("originalName", "原文件名"), ("sha256", "作品SHA256"), ("format", "格式"),
    ("width", "宽"), ("height", "高"), ("explicitStatus", "显式标识结论"), ("explicitLocation", "标识位置"),
    ("reviewDecision", "人工复核"), ("reviewer", "复核人"), ("implicitLabel", "原图隐式标识"),
    ("sourceCategory", "来源类别"), ("creationMethod", "创作方式"), ("licenseScope", "许可范围"),
    ("rightsHolder", "权利人"), ("registrant", "登记人"), ("contact", "联系方式（脱敏）"), ("registeredOn", "登记日期"),
    ("linkedCopyName", "关联副本"), ("linkedCopySha256", "关联副本SHA256"), ("evidence", "凭据附件（文件名:SHA256）"),
    ("note", "备注"), ("exportedAt", "导出时间"), ("disclaimer", "声明"),
]
REQUIRED_ON_IMPORT = ["sha256", "code", "sourceCategory", "creationMethod", "licenseScope", "registrant", "registeredOn"]
DISCLAIMER = "登记不代表权属认定；检测不是法律意见；未检出不代表非 AI 生成"


def guard(value: object) -> str:
    s = "" if value is None else str(value)
    if s.startswith(FORMULA_PREFIX):
        return "'" + s
    return s


def unguard(value: str) -> str:
    if len(value) >= 2 and value[0] == "'" and value[1] in "=+-@\t\r":
        return value[1:]
    return value


def mask_contact(value: str | None) -> str:
    if not value:
        return ""
    v = value.strip()
    if "@" in v:
        user, _, domain = v.partition("@")
        return (user[:1] + "***@" + domain) if user else "***@" + domain
    digits = re.sub(r"\D", "", v)
    if len(digits) >= 7:
        return digits[:3] + "****" + digits[-4:]
    return "***"


def to_csv(records: list[dict]) -> bytes:
    buf = io.StringIO()
    wr = csv.writer(buf, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    wr.writerow([label for _, label in COLUMNS])
    for r in records:
        wr.writerow([guard(r.get(key, "")) for key, _ in COLUMNS])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def parse_csv(data: bytes) -> tuple[list[dict], list[dict]]:
    """Return (rows keyed by column key, problems). Problems name row and column."""
    problems: list[dict] = []
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return [], [{"row": 0, "column": None, "problem": "文件不是 UTF-8 编码"}]
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration:
        return [], [{"row": 0, "column": None, "problem": "空文件"}]
    label_to_key = {label: key for key, label in COLUMNS}
    keys = [label_to_key.get(h.strip()) for h in header]
    missing_cols = [label for key, label in COLUMNS if key in REQUIRED_ON_IMPORT and key not in keys]
    if missing_cols:
        problems.append({"row": 1, "column": None, "problem": "缺少表头列: " + "、".join(missing_cols)})
        return [], problems
    out: list[dict] = []
    for i, cells in enumerate(reader, start=2):
        if not any(c.strip() for c in cells):
            continue
        rec = {}
        for key, cell in zip(keys, cells):
            if key:
                rec[key] = unguard(cell)
        for key in REQUIRED_ON_IMPORT:
            if not rec.get(key, "").strip():
                problems.append({"row": i, "column": dict(COLUMNS)[key], "problem": "必填项为空"})
        if rec.get("sha256") and not re.fullmatch(r"[0-9a-f]{64}", rec["sha256"]):
            problems.append({"row": i, "column": "作品SHA256", "problem": "不是 64 位十六进制 SHA-256"})
        if rec.get("registeredOn") and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", rec["registeredOn"]):
            problems.append({"row": i, "column": "登记日期", "problem": "日期格式应为 YYYY-MM-DD"})
        rec["_row"] = i
        out.append(rec)
    return out, problems
