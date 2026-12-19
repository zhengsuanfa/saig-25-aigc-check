"""System endpoints, error envelope, request ids and the OpenAPI contract."""
from __future__ import annotations

import pytest

from app.errors import ERROR_CODES

from testkit import assert_error

pytestmark = pytest.mark.api

REQUIRED_PATHS = ["/works", "/batches", "/jobs/{job_id}", "/detections", "/reviews", "/authorized-copies", "/metadata/read",
                  "/metadata/write-copy", "/metadata/verify", "/sources", "/exports", "/health", "/ready"]
REMOVAL_WORDS = ("remove", "removal", "erase", "strip", "unlabel", "delabel", "delete-label", "inpaint", "clean", "wipe",
                 "mask", "scrub", "去除", "擦除", "清除标识")


def test_health(public):
    r = public.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["service"] == "yinhe-api" and body["version"]
    assert r.headers["x-request-id"] and r.headers["x-response-time-ms"].isdigit()


def test_ready_reports_real_components(public):
    r = public.get("/ready")
    assert r.status_code == 200, r.text
    body = r.json()
    c = body["components"]
    assert body["ready"] is True
    assert c["database"]["state"] == "ready" and c["database"]["pendingMigrations"] == [] and c["database"]["env"] == "test"
    assert c["database"]["schemaVersion"] == "0002_saig"
    assert c["storage"]["state"] == "ready"
    assert c["metadataReader"]["state"] == "real" and c["metadataReader"]["reader"].startswith("ExifTool ")
    assert c["ocr"]["state"] == "real"
    # SAIG is optional and not configured in tests: reported as such, and not required for ready
    assert c["externalServices"]["state"] == "not_configured" and c["llm"]["state"] == "not_configured"
    assert c["llm"]["keyConfigured"] is False and "apiKey" not in c["llm"]
    assert body["workerRunning"] is False  # no worker process in the test run; reported, not faked


def test_ready_is_503_when_reader_missing(public, settings, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "exiftool_path", tmp_path / "no-exiftool")
    r = public.get("/ready")
    assert r.status_code == 503
    assert r.json()["ready"] is False
    assert r.json()["components"]["metadataReader"]["state"] == "unconfigured"


def test_error_code_catalogue(public):
    r = public.get("/errors")
    assert r.status_code == 200
    codes = {e["code"]: e["httpStatus"] for e in r.json()["errors"]}
    assert codes == {c: s for c, (s, _) in ERROR_CODES.items()}
    for must in ("UNAUTHENTICATED", "FORBIDDEN", "NOT_FOUND", "VALIDATION_ERROR", "CONFLICT", "RATE_LIMITED",
                 "PAYLOAD_TOO_LARGE", "UNSUPPORTED_TYPE", "DECODE_FAILED", "UPSTREAM_FAILED", "UPSTREAM_TIMEOUT",
                 "IN_PLACE_FORBIDDEN", "REMOVAL_FORBIDDEN", "IDEMPOTENCY_MISMATCH"):
        assert must in codes


def test_request_id_is_echoed_or_replaced(public):
    r = public.get("/health", headers={"X-Request-Id": "trace-abc-123"})
    assert r.headers["x-request-id"] == "trace-abc-123"
    r = public.get("/health", headers={"X-Request-Id": "bad id with spaces <script>"})
    rid = r.headers["x-request-id"]
    assert rid != "bad id with spaces <script>" and rid.isalnum()


def test_unknown_route_uses_error_envelope(public):
    assert_error(public.get("/no-such-thing"), 404, "NOT_FOUND")


def test_validation_error_has_request_id_and_problems(operator):
    r = operator.post("/reviews", json={"workId": "wk_x", "decision": "maybe"}, headers={"X-Request-Id": "val-1"})
    err = assert_error(r, 422, "VALIDATION_ERROR")
    assert err["requestId"] == "val-1"
    locs = {tuple(p["loc"]) for p in err["details"]["problems"]}
    assert ("body", "decision") in locs and ("body", "reviewer") in locs


def test_openapi_lists_every_required_path_and_no_removal_api(public):
    r = public.get("/openapi.json")
    assert r.status_code == 200
    spec = r.json()
    paths = spec["paths"]
    for p in REQUIRED_PATHS:
        assert "/api/v1" + p in paths, p
    assert all(p.startswith("/api/v1/") for p in paths)
    for p, ops in paths.items():
        low = p.lower()
        assert not any(w in low for w in REMOVAL_WORDS), p
        for op in ops.values():
            text = (op.get("summary", "") + " " + op.get("operationId", "")).lower()
            assert not any(w in text for w in ("remove label", "erase", "inpaint", "去除标识", "擦除")), (p, text)
    # the only mutating verb on an original file is a documented refusal
    assert set(paths["/api/v1/works/{work_id}/file"]) == {"get", "put"}
    assert "拒绝" in paths["/api/v1/works/{work_id}/file"]["put"]["summary"]
    # no DELETE on works / artifacts / detections anywhere
    assert not any("delete" in ops for p, ops in paths.items() if any(k in p for k in ("/works", "/artifacts", "/detections")))
    assert spec["info"]["version"]


def test_docs_page_served(public):
    r = public.client.get("/api/v1/docs")
    assert r.status_code == 200 and "swagger" in r.text.lower()


def test_admin_purge_temp_removes_only_expired_files(admin, settings):
    import os
    import time

    settings.tmp_dir.mkdir(parents=True, exist_ok=True)
    old = settings.tmp_dir / "old-upload.part"
    fresh = settings.tmp_dir / "fresh-upload.part"
    old.write_bytes(b"x")
    fresh.write_bytes(b"y")
    past = time.time() - settings.temp_ttl_seconds - 60
    os.utime(old, (past, past))
    r = admin.post("/admin/purge-temp")
    assert r.status_code == 200 and r.json()["removed"] == 1
    assert not old.exists() and fresh.exists()
    fresh.unlink()


def test_admin_workspace_listing(admin, operator, judge):
    items = admin.get("/admin/workspaces").json()["items"]
    kinds = {i["id"]: i["kind"] for i in items}
    assert kinds[operator.workspace_id] == "operator" and kinds[judge.workspace_id] == "demo"
