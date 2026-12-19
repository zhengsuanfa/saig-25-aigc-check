"""Independent metadata reader: ExifTool (Perl) run in a separate OS process.

It shares no code with the writer (containers.py / xmp.py): it opens the file
from disk after the writer has closed it, and its JSON output is the only
source for the "actual" column of a readback.
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

from ..config import get_settings
from ..errors import ApiError
from . import aigc

VOLATILE_GROUPS = {"System", "ExifTool", "File"}
IGNORE_KEYS = {"SourceFile", "XMP-x:XMPToolkit", "XMP-x:XmpToolkit"}


def available() -> tuple[bool, str]:
    s = get_settings()
    if not s.exiftool_path.exists():
        return False, f"not installed at {s.exiftool_path} (run scripts/fetch_exiftool.sh)"
    try:
        out = subprocess.run([s.perl_path, str(s.exiftool_path), "-ver"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    if out.returncode != 0:
        return False, out.stderr.strip()[:200]
    return True, "ExifTool " + out.stdout.strip()


def read(path: Path, timeout: float = 30.0) -> tuple[dict, int]:
    s = get_settings()
    if not s.exiftool_path.exists():
        raise ApiError("READER_UNAVAILABLE", details={"hint": "scripts/fetch_exiftool.sh"})
    cmd = [s.perl_path, str(s.exiftool_path), "-j", "-G1", "-a", "-u", "-struct", "-charset", "filename=utf8", "-api", "LargeFileSupport=1", str(path)]
    t0 = time.perf_counter()
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ApiError("UPSTREAM_TIMEOUT", details={"reader": "exiftool", "timeoutSeconds": timeout})
    ms = int((time.perf_counter() - t0) * 1000)
    if not out.stdout.strip():
        raise ApiError("UPSTREAM_FAILED", details={"reader": "exiftool", "stderr": out.stderr.decode("utf-8", "replace")[:300]})
    try:
        data = json.loads(out.stdout.decode("utf-8"))[0]
    except (ValueError, IndexError):
        raise ApiError("UPSTREAM_FAILED", details={"reader": "exiftool", "reason": "unparseable JSON"})
    return data, ms


def aigc_entries(tags: dict) -> list[tuple[str, str]]:
    """All tags that carry an AIGC label, as (tag key, value)."""
    out = []
    for k, v in tags.items():
        group, _, name = k.partition(":")
        if name.upper() == "AIGC" or (group.upper() == "XMP-TC260"):
            out.append((k, v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)))
        elif name == "UserComment" and isinstance(v, str) and '"AIGC"' in v:
            out.append((k, v))
    return out


def compare(expected: dict[str, str], tags: dict) -> dict:
    entries = aigc_entries(tags)
    xmp_entries = [(k, v) for k, v in entries if k.upper() == "XMP-TC260:AIGC"]
    rows = []
    notes: list[str] = []
    parsed: dict[str, str] | None = None
    if len(xmp_entries) == 1:
        parsed, notes = aigc.parse_value(xmp_entries[0][1])
    for key in aigc.FIELDS:
        exp = expected.get(key, "")
        if parsed is None:
            act, status = None, "missing"
            reason = "独立读取器未读到 XMP-TC260:AIGC" if not xmp_entries else ("读到多份 AIGC 标识" if len(xmp_entries) > 1 else "AIGC 值无法解析为 JSON")
        elif key not in parsed:
            act, status, reason = None, "missing", "读回值中缺少该键"
        else:
            act = parsed[key]
            status = "match" if act == exp else "mismatch"
            reason = "" if status == "match" else "写入值与读回值不同"
        rows.append({"field": key, "expected": exp, "actual": act, "status": status, "reason": reason})
    return {
        "rows": rows,
        "carrierTags": [k for k, _ in entries],
        "labelCount": len(entries),
        "notes": notes,
        "allMatch": all(r["status"] == "match" for r in rows) and len(entries) == 1,
    }


def comparable_tags(tags: dict) -> dict:
    out = {}
    for k, v in tags.items():
        group = k.split(":", 1)[0]
        if k in IGNORE_KEYS or group in VOLATILE_GROUPS or group.upper() == "XMP-TC260" or group == "Composite":
            continue
        out[k] = v
    return out


def preserved_diff(source_tags: dict, copy_tags: dict) -> dict:
    a, b = comparable_tags(source_tags), comparable_tags(copy_tags)
    removed = sorted(k for k in a if k not in b)
    changed = sorted(k for k in a if k in b and a[k] != b[k])
    added = sorted(k for k in b if k not in a)
    return {"sourceTagCount": len(a), "removed": removed, "changed": changed, "added": added,
            "preserved": not removed and not changed}
