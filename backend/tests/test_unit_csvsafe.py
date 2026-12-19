"""Register CSV: formula-injection guard, BOM, Chinese, masking, import checks (app/csvsafe.py)."""
from __future__ import annotations

import csv
import io

import pytest

from app import csvsafe

pytestmark = pytest.mark.unit

SHA = "a" * 64


def record(**over) -> dict:
    base = {"code": "J-01", "originalName": "海报.png", "sha256": SHA, "format": "png", "width": 10, "height": 10,
            "explicitStatus": "not_detected", "sourceCategory": "自有素材", "creationMethod": "人工创作",
            "licenseScope": "仅限本项目", "registrant": "张三", "contact": "zhang@example.com", "registeredOn": "2025-12-01",
            "note": "", "disclaimer": csvsafe.DISCLAIMER}
    base.update(over)
    return base


@pytest.mark.parametrize("value", ["=1+1", "+1", "-1", "@SUM(A1)", "\tX", "\rY", "=HYPERLINK(\"http://x\",\"y\")", "=cmd|' /C calc'!A0"])
def test_guard_prefixes_formula_cells(value):
    g = csvsafe.guard(value)
    assert g == "'" + value
    assert csvsafe.unguard(g) == value


@pytest.mark.parametrize("value", ["plain", "中文", "", "1+1", "a=b", "'quoted already", "user@example.com"])
def test_guard_leaves_safe_cells(value):
    assert csvsafe.guard(value) == value
    assert csvsafe.unguard(value) == value  # a leading apostrophe not followed by a formula char is data


def test_guard_none_and_numbers():
    assert csvsafe.guard(None) == ""
    assert csvsafe.guard(-5) == "'-5"
    assert csvsafe.guard(42) == "42"


@pytest.mark.parametrize("raw,masked", [
    ("qa@example.com", "q***@example.com"),
    ("@example.com", "***@example.com"),
    ("13812345678", "138****5678"),
    ("+86 138-1234-5678", "861****5678"),
    ("12345", "***"),
    ("", ""),
    (None, ""),
])
def test_mask_contact(raw, masked):
    assert csvsafe.mask_contact(raw) == masked


def test_export_has_bom_chinese_and_no_live_formula():
    data = csvsafe.to_csv([record(note="=1+2", registrant="@张三", licenseScope="-仅限, 含逗号\n和换行")])
    assert data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    header = rows[0]
    assert header == [label for _, label in csvsafe.COLUMNS]
    cells = dict(zip(header, rows[1]))
    assert cells["备注"] == "'=1+2"
    assert cells["登记人"] == "'@张三"
    assert cells["许可范围"] == "'-仅限, 含逗号\n和换行"
    assert cells["原文件名"] == "海报.png"
    assert cells["声明"] == csvsafe.DISCLAIMER
    for row in rows[1:]:
        assert not any(c[:1] in ("=", "+", "-", "@", "\t", "\r") for c in row)


def test_round_trip_restores_values():
    recs = [record(note="=1+2", registrant="@张三"), record(code="J-02", sha256="b" * 64, licenseScope="+全部")]
    rows, problems = csvsafe.parse_csv(csvsafe.to_csv(recs))
    assert problems == []
    assert [r["_row"] for r in rows] == [2, 3]
    assert rows[0]["note"] == "=1+2" and rows[0]["registrant"] == "@张三"
    assert rows[1]["licenseScope"] == "+全部" and rows[1]["sha256"] == "b" * 64


def test_missing_required_field_is_located_by_row_and_column():
    recs = [record(), record(code="J-02", sha256="b" * 64, registrant=""), record(code="J-03", sha256="c" * 64, registeredOn="")]
    _, problems = csvsafe.parse_csv(csvsafe.to_csv(recs))
    assert {"row": 3, "column": "登记人", "problem": "必填项为空"} in problems
    assert {"row": 4, "column": "登记日期", "problem": "必填项为空"} in problems
    assert len(problems) == 2


def test_bad_hash_and_date_are_reported():
    _, problems = csvsafe.parse_csv(csvsafe.to_csv([record(sha256="XYZ", registeredOn="2025/12/01")]))
    cols = {p["column"] for p in problems}
    assert cols == {"作品SHA256", "登记日期"}


def test_missing_header_column_is_reported_on_row_1():
    text = "\ufeff作品编号,作品SHA256\r\nJ-01," + SHA + "\r\n"
    rows, problems = csvsafe.parse_csv(text.encode("utf-8"))
    assert rows == []
    assert problems[0]["row"] == 1 and "登记人" in problems[0]["problem"]


def test_non_utf8_and_empty_files():
    assert csvsafe.parse_csv("作品编号".encode("gbk"))[1][0]["problem"] == "文件不是 UTF-8 编码"
    assert csvsafe.parse_csv(b"")[1][0]["problem"] == "空文件"


def test_blank_lines_are_skipped():
    data = csvsafe.to_csv([record()]) + b"\r\n,,,\r\n"
    rows, problems = csvsafe.parse_csv(data)
    assert len(rows) == 1 and problems == []
