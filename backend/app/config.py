"""Runtime settings, read from environment variables (see ../.env.example).

Development and test runs are isolated by YINHE_ENV: each gets its own
database file, file store and job queue (the queue lives in the database).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent
VERSION = "0.1.0"


def _load_dotenv() -> None:
    """Load backend/.env (if present) without overriding real env vars."""
    env_file = Path(os.environ.get("YINHE_ENV_FILE", BACKEND_DIR / ".env"))
    if not env_file.is_file():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Settings:
    env: str
    data_dir: Path
    db_path: Path
    fixtures_dir: Path
    admin_token: str | None
    exiftool_path: Path
    perl_path: str
    max_upload_bytes: int
    max_pixels: int
    max_files_per_batch: int
    max_works_per_demo: int
    session_rate_per_min: int
    temp_ttl_seconds: int
    job_lease_seconds: int
    allowed_origins: list[str] = field(default_factory=list)

    @property
    def store_dir(self) -> Path:
        return self.data_dir / "files"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"


def load_settings() -> Settings:
    _load_dotenv()
    env = os.environ.get("YINHE_ENV", "dev")
    if env not in {"dev", "test"}:
        raise RuntimeError(f"YINHE_ENV must be dev or test, got {env!r}")
    default_data = BACKEND_DIR / (".data/dev" if env == "dev" else ".test-data/run")
    data_dir = Path(os.environ.get("YINHE_DATA_DIR", default_data)).resolve()
    db_path = Path(os.environ.get("YINHE_DB_PATH", data_dir / "yinhe.sqlite3")).resolve()
    origins = os.environ.get(
        "YINHE_ALLOWED_ORIGINS",
        "http://127.0.0.1:5125,http://localhost:5125,http://127.0.0.1:6125,http://localhost:6125",
    )
    return Settings(
        env=env,
        data_dir=data_dir,
        db_path=db_path,
        fixtures_dir=Path(os.environ.get("YINHE_FIXTURES_DIR", REPO_DIR / "docs" / "fixtures")).resolve(),
        admin_token=os.environ.get("YINHE_ADMIN_TOKEN") or None,
        exiftool_path=Path(os.environ.get("YINHE_EXIFTOOL", BACKEND_DIR / "vendor" / "exiftool" / "exiftool")),
        perl_path=os.environ.get("YINHE_PERL", "/usr/bin/perl"),
        max_upload_bytes=_int("YINHE_MAX_UPLOAD_BYTES", 25 * 1024 * 1024),
        max_pixels=_int("YINHE_MAX_PIXELS", 40_000_000),
        max_files_per_batch=_int("YINHE_MAX_FILES_PER_BATCH", 60),
        max_works_per_demo=_int("YINHE_MAX_WORKS_PER_DEMO", 200),
        session_rate_per_min=_int("YINHE_SESSION_RATE_PER_MIN", 30),
        temp_ttl_seconds=_int("YINHE_TEMP_TTL_SECONDS", 3600),
        job_lease_seconds=_int("YINHE_JOB_LEASE_SECONDS", 60),
        allowed_origins=[o.strip() for o in origins.split(",") if o.strip()],
    )


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = load_settings()
    return _settings


def reset_settings() -> None:
    """Used by tests after changing env vars."""
    global _settings
    _settings = None
