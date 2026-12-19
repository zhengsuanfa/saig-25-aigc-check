"""File store. Originals are content-addressed per workspace and made read-only.

Layout under YINHE_DATA_DIR/files/<workspace_id>/:
  originals/<sha256>.<ext>   (chmod 0444, never rewritten)
  artifacts/<artifact_id>.<ext>
  evidence/<evidence_id>.<ext>
  exports/<export_id>.csv
Temp files live in YINHE_DATA_DIR/tmp and are purged after YINHE_TEMP_TTL_SECONDS.
"""
from __future__ import annotations

import os
import shutil
import stat
import tempfile
import time
from pathlib import Path

from .config import get_settings


def ws_dir(workspace_id: str) -> Path:
    if not workspace_id.replace("_", "").isalnum():
        raise ValueError("bad workspace id")
    return get_settings().store_dir / workspace_id


def rel(path: Path) -> str:
    return str(path.relative_to(get_settings().store_dir))


def absolute(relpath: str) -> Path:
    base = get_settings().store_dir.resolve()
    p = (base / relpath).resolve()
    if base not in p.parents:
        raise ValueError("path escapes store")
    return p


def write_new_file(path: Path, data: bytes, read_only: bool = True) -> None:
    """Write via temp file + fsync + atomic rename, then close and chmod 0444."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".partial-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    if read_only:
        os.chmod(path, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)


def original_path(workspace_id: str, sha256: str, ext: str) -> Path:
    return ws_dir(workspace_id) / "originals" / f"{sha256}{ext}"


def store_original(workspace_id: str, sha256: str, ext: str, data: bytes) -> Path:
    path = original_path(workspace_id, sha256, ext)
    if not path.exists():
        write_new_file(path, data, read_only=True)
    return path


def store_blob(workspace_id: str, kind: str, name: str, data: bytes) -> Path:
    assert kind in {"artifacts", "evidence", "exports"}
    path = ws_dir(workspace_id) / kind / name
    if path.exists():
        raise FileExistsError(str(path))
    write_new_file(path, data, read_only=True)
    return path


def remove_workspace_files(workspace_id: str) -> None:
    d = ws_dir(workspace_id)
    if d.exists():
        for root, dirs, files in os.walk(d):
            for name in files:
                os.chmod(os.path.join(root, name), stat.S_IWUSR | stat.S_IRUSR)
        shutil.rmtree(d)


def tmp_path(suffix: str = "") -> Path:
    d = get_settings().tmp_dir
    d.mkdir(parents=True, exist_ok=True)
    fd, p = tempfile.mkstemp(dir=str(d), suffix=suffix)
    os.close(fd)
    return Path(p)


def purge_temp(max_age_seconds: int | None = None) -> int:
    ttl = max_age_seconds if max_age_seconds is not None else get_settings().temp_ttl_seconds
    d = get_settings().tmp_dir
    if not d.exists():
        return 0
    removed = 0
    cutoff = time.time() - ttl
    for p in d.iterdir():
        try:
            if p.is_file() and p.stat().st_mtime < cutoff:
                p.unlink()
                removed += 1
        except FileNotFoundError:
            pass
    return removed
