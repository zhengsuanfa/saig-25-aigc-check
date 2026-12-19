"""Test harness for the 印核 backend.

Isolation: BEFORE the app package is imported (the FastAPI app is created at
import time), YINHE_ENV=test and a fresh per-run YINHE_DATA_DIR under
backend/.test-data/ are set, and backend/.env is not read. Tests therefore get
their own SQLite database, file store and job queue and never touch the dev
data in backend/.data/dev. The run directory is deleted at session end
(YINHE_KEEP_TEST_DATA=1 keeps it for debugging). Other folders under
backend/.test-data (devset, smoke ...) are never touched.
"""
from __future__ import annotations

import os
import secrets
import shutil
import stat
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
RUN_DIR = (BACKEND_DIR / ".test-data" / f"pytest-{os.getpid()}-{secrets.token_hex(3)}").resolve()

os.environ["YINHE_ENV"] = "test"
os.environ["YINHE_DATA_DIR"] = str(RUN_DIR)
os.environ["YINHE_ENV_FILE"] = str(RUN_DIR / "no-such.env")  # never load backend/.env in tests
os.environ["YINHE_ADMIN_TOKEN"] = "test-admin-" + secrets.token_hex(16)
for _k in ("YINHE_DB_PATH", "YINHE_TEST_FAULTS", "YINHE_MAX_UPLOAD_BYTES", "YINHE_MAX_PIXELS", "YINHE_MAX_FILES_PER_BATCH",
           "YINHE_MAX_WORKS_PER_DEMO", "YINHE_SESSION_RATE_PER_MIN", "YINHE_TEMP_TTL_SECONDS", "YINHE_JOB_LEASE_SECONDS",
           "YINHE_FIXTURES_DIR", "YINHE_EXIFTOOL", "YINHE_PERL", "YINHE_ALLOWED_ORIGINS"):
    os.environ.pop(_k, None)
# the default test run never calls the paid SAIG gateway: no SAIG_* value survives into tests;
# SAIG behaviour is tested against a fake transport installed per test (tests/test_*_llm.py)
for _k in [k for k in os.environ if k.startswith("SAIG_")]:
    os.environ.pop(_k, None)
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402

_s = get_settings()
assert _s.env == "test", _s.env
assert _s.data_dir == RUN_DIR and _s.db_path == RUN_DIR / "yinhe.sqlite3", (_s.data_dir, _s.db_path)
assert ".data/dev" not in str(_s.db_path)

from app.auth import limiter  # noqa: E402
from app.db import connect  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402  (creates the app + migrates the test DB)
from app.util import now_iso  # noqa: E402

from testkit import Api, make_session  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return fastapi_app


@pytest.fixture(scope="session")
def client(app) -> TestClient:
    return TestClient(app)


@pytest.fixture(scope="session")
def settings():
    """The cached Settings object the app reads at request time (monkeypatch its attributes)."""
    return get_settings()


@pytest.fixture
def public(client) -> Api:
    return Api(client)


@pytest.fixture
def operator(client) -> Api:
    return make_session(client, "operator", "pytest operator")


@pytest.fixture
def judge(client) -> Api:
    return make_session(client, "judge", "pytest judge")


@pytest.fixture
def admin(client) -> Api:
    return Api(client, os.environ["YINHE_ADMIN_TOKEN"], {"role": "admin"})


@pytest.fixture(autouse=True)
def _per_test_isolation():
    """Fresh rate-limit windows per test, and no queued job may leak into the next test
    (the queue is global across workspaces, so a leftover job would be drained by a
    later test). Leftovers are cancelled, never processed."""
    limiter.reset()
    yield
    limiter.reset()
    conn = connect()
    try:
        conn.execute("UPDATE jobs SET status='cancelled', cancel_requested=1, finished_at=? WHERE status IN ('queued','running')", (now_iso(),))
    finally:
        conn.close()


def _rm_readonly(func, path, _exc):
    os.chmod(path, stat.S_IWUSR | stat.S_IRUSR | stat.S_IXUSR)
    func(path)


def pytest_sessionfinish(session, exitstatus):
    if os.environ.get("YINHE_KEEP_TEST_DATA") == "1":
        print(f"\n[pytest] kept test data at {RUN_DIR}")
        return
    if RUN_DIR.exists() and RUN_DIR.parent.name == ".test-data" and RUN_DIR.name.startswith("pytest-"):
        shutil.rmtree(RUN_DIR, onerror=_rm_readonly)
