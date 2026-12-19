"""Roles, tokens, workspace ownership and rate limits."""
from __future__ import annotations

import re

import pytest
from fastapi.routing import APIRoute

from testkit import assert_error, drain, make_session, plain_png

pytestmark = pytest.mark.api

# (method, path) that are public by design
PUBLIC = {
    ("GET", "/api/v1/health"), ("GET", "/api/v1/ready"), ("GET", "/api/v1/errors"), ("POST", "/api/v1/sessions"),
    ("GET", "/api/v1/sessions/me"), ("GET", "/api/v1/sources/options"), ("GET", "/api/v1/judge/overview"),
    ("GET", "/api/v1/judge/fixtures"), ("GET", "/api/v1/judge/fixtures/{name}"), ("GET", "/api/v1/judge/cases"),
    ("GET", "/api/v1/llm/status"),   # state only (真实可用/未配置/上游故障), never the key; probe only for members
}
JUDGE_ONLY = [
    ("POST", "/judge/demo/load"), ("POST", "/judge/demo/reset"), ("POST", "/judge/blind/import"),
    ("POST", "/judge/blind/bat_x/seal"), ("GET", "/judge/seals"), ("POST", "/judge/seals/seal_x/score"),
    ("GET", "/judge/scores"), ("POST", "/judge/cases/25-01/run"), ("POST", "/judge/cases/run-all"),
    ("GET", "/judge/runs"), ("GET", "/judge/report"), ("POST", "/judge/blind/bat_x/second-opinions"),
]
ADMIN = [("POST", "/admin/purge-temp"), ("GET", "/admin/workspaces")]


def _protected_routes(app) -> list[tuple[str, str]]:
    out = []
    for r in app.routes:
        if not isinstance(r, APIRoute) or not r.path.startswith("/api/v1"):
            continue
        for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
            if (m, r.path) not in PUBLIC:
                out.append((m, r.path))
    return out


def _fill(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x_unknown", path)


def test_route_inventory_is_complete(app):
    protected = _protected_routes(app)
    assert len(protected) >= 40
    for m, p in JUDGE_ONLY + ADMIN:
        assert any(pm == m and re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", pp), "/api/v1" + p) for pm, pp in protected), (m, p)


def test_every_protected_endpoint_requires_a_token(app, client):
    failures = []
    for method, path in _protected_routes(app):
        r = client.request(method, _fill(path))
        body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        code = body.get("error", {}).get("code")
        if r.status_code != 401 or code != "UNAUTHENTICATED" or not body["error"].get("requestId"):
            failures.append((method, path, r.status_code, code))
    assert failures == []


@pytest.mark.parametrize("header", ["Bearer not-a-real-token", "Bearer ", "Token abc", "Basic dXNlcjpwYXNz"])
def test_bad_tokens_are_401(client, header):
    r = client.get("/api/v1/works", headers={"Authorization": header})
    assert_error(r, 401, "UNAUTHENTICATED")


def test_session_me_and_token_returned_once(client, public, operator, judge):
    assert public.get("/sessions/me").json() == {"role": "public", "workspaceId": None}
    me = operator.get("/sessions/me").json()
    assert me["role"] == "operator" and me["workspaceId"] == operator.workspace_id and me["demoCode"] is None
    jme = judge.get("/sessions/me").json()
    assert jme["role"] == "judge" and jme["workspaceKind"] == "demo" and re.fullmatch(r"D-[0-9A-F]{6}", jme["demoCode"])
    # token is stored hashed only
    from testkit import db

    conn = db()
    try:
        rows = conn.execute("SELECT token_hash FROM tokens").fetchall()
        assert all(len(r["token_hash"]) == 64 for r in rows)
        assert not conn.execute("SELECT 1 FROM tokens WHERE token_hash=?", (operator.token,)).fetchone()
    finally:
        conn.close()


def test_session_create_validation(client):
    assert_error(client.post("/api/v1/sessions", json={"role": "admin"}), 422, "VALIDATION_ERROR")
    assert_error(client.post("/api/v1/sessions", json={"role": "operator", "name": "x" * 61}), 422, "VALIDATION_ERROR")


@pytest.mark.parametrize("method,path", JUDGE_ONLY)
def test_judge_only_endpoints_refuse_operator(operator, method, path):
    r = operator.request(method, path, json={"confirm": "x"} if path.endswith("reset") else None)
    assert_error(r, 403, "FORBIDDEN")


@pytest.mark.parametrize("method,path", ADMIN)
def test_admin_endpoints(public, operator, judge, admin, method, path):
    assert_error(public.request(method, path), 401, "UNAUTHENTICATED")
    assert_error(operator.request(method, path), 403, "FORBIDDEN")
    assert_error(judge.request(method, path), 403, "FORBIDDEN")
    r = admin.request(method, path)
    assert r.status_code == 200, r.text


def test_admin_token_cannot_act_as_workspace_member(admin):
    assert_error(admin.get("/works"), 403, "FORBIDDEN")
    assert_error(admin.upload("a.png", plain_png(1)), 403, "FORBIDDEN")


def test_admin_disabled_when_env_unset(public, settings, monkeypatch, admin):
    monkeypatch.setattr(settings, "admin_token", None)
    assert_error(admin.get("/admin/workspaces"), 401, "UNAUTHENTICATED")  # the old value is just an unknown token now


def test_session_creation_rate_limit(client, settings, monkeypatch):
    monkeypatch.setattr(settings, "session_rate_per_min", 3)
    for _ in range(3):
        assert client.post("/api/v1/sessions", json={"role": "operator"}).status_code == 201
    r = client.post("/api/v1/sessions", json={"role": "judge"})
    err = assert_error(r, 429, "RATE_LIMITED")
    assert int(r.headers["retry-after"]) >= 1
    assert err["details"]["retryAfterSeconds"] == int(r.headers["retry-after"])


# ------------------------------------------------------------------ ownership

@pytest.fixture(scope="module")
def owner_data(client):
    """Operator A with a work (detected by the real worker), a job, a batch, an artifact, a source, evidence and an export."""
    a = make_session(client, "operator", "owner A")
    up = a.upload_ok("owned.png", plain_png(501))
    drain()
    w = a.work(up["work"]["id"])
    art = a.post("/metadata/write-copy", json={"workId": w["id"], "Label": "1", "ContentProducer": "OWNER-A", "ProduceID": "A-1",
                                                "rightsConfirmed": True, "authorizationBasis": "pytest", "operator": "qa"})
    assert art.status_code == 201, art.text
    src = a.post("/sources", json={"workId": w["id"], "sourceCategory": "自有素材", "creationMethod": "人工创作", "licenseScope": "测试",
                                   "registrant": "A", "registeredOn": "2025-12-01"})
    assert src.status_code == 201, src.text
    ev = a.post(f"/sources/{src.json()['id']}/evidence", files={"file": ("e.pdf", b"%PDF-1.4\n%%EOF\n", "application/pdf")})
    assert ev.status_code == 201, ev.text
    exp = a.post("/exports", json={"format": "csv"})
    assert exp.status_code == 201, exp.text
    return {
        "api": a, "work": w["id"], "job": up["jobId"], "batch": up["batchId"], "detection": w["detection"]["id"],
        "artifact": art.json()["artifact"]["id"], "source": src.json()["id"], "evidence": ev.json()["evidence"][0]["id"],
        "export": exp.json()["id"],
    }


def test_owner_can_read_everything(owner_data):
    a = owner_data["api"]
    for path in (f"/works/{owner_data['work']}", f"/works/{owner_data['work']}/file", f"/jobs/{owner_data['job']}",
                 f"/batches/{owner_data['batch']}", f"/detections/{owner_data['detection']}", f"/artifacts/{owner_data['artifact']}",
                 f"/artifacts/{owner_data['artifact']}/download", f"/sources/{owner_data['source']}",
                 f"/evidence/{owner_data['evidence']}/download", f"/exports/{owner_data['export']}/download"):
        assert a.get(path).status_code == 200, path


@pytest.mark.parametrize("role", ["operator", "judge"])
def test_other_workspace_gets_404_everywhere(client, owner_data, role):
    b = make_session(client, role, "intruder")
    d = owner_data
    gets = [f"/works/{d['work']}", f"/works/{d['work']}/file", f"/jobs/{d['job']}", f"/batches/{d['batch']}",
            f"/detections/{d['detection']}", f"/detections?workId={d['work']}", f"/reviews?workId={d['work']}",
            f"/artifacts/{d['artifact']}", f"/artifacts/{d['artifact']}/download", f"/artifacts?workId={d['work']}",
            f"/sources/{d['source']}", f"/sources?workId={d['work']}", f"/evidence/{d['evidence']}/download",
            f"/exports/{d['export']}/download", f"/metadata/readbacks?artifactId={d['artifact']}",
            f"/works?batchId={d['batch']}"]
    for path in gets:
        assert_error(b.get(path), 404, "NOT_FOUND")
    posts = [
        ("/reviews", {"workId": d["work"], "decision": "absent", "reviewer": "x"}),
        ("/detections", {"workId": d["work"]}),
        ("/authorized-copies", {"workId": d["work"], "rightsConfirmed": True, "authorizationBasis": "x", "operator": "x"}),
        ("/metadata/read", {"workId": d["work"]}),
        ("/metadata/read", {"artifactId": d["artifact"]}),
        ("/metadata/write-copy", {"workId": d["work"], "Label": "1", "ContentProducer": "X", "ProduceID": "X", "rightsConfirmed": True,
                                  "authorizationBasis": "x", "operator": "x"}),
        ("/metadata/verify", {"artifactId": d["artifact"]}),
        ("/sources", {"workId": d["work"], "sourceCategory": "自有素材", "creationMethod": "人工创作", "licenseScope": "x",
                      "registrant": "x", "registeredOn": "2025-12-01"}),
        (f"/jobs/{d['job']}/cancel", None), (f"/jobs/{d['job']}/retry", None), (f"/batches/{d['batch']}/cancel", None),
    ]
    for path, body in posts:
        assert_error(b.post(path, json=body), 404, "NOT_FOUND")
    assert_error(b.post(f"/sources/{d['source']}/evidence", files={"file": ("e.pdf", b"%PDF-1.4\n", "application/pdf")}), 404, "NOT_FOUND")
    assert_error(b.put(f"/works/{d['work']}/file", content=b"x"), 404, "NOT_FOUND")
    # and the intruder's own lists do not contain A's data
    assert b.get("/works").json()["items"] == []
    assert b.get("/artifacts").json()["items"] == []
    assert b.get("/sources").json()["items"] == []
    assert b.get("/exports").json()["items"] == []


def test_linking_another_workspace_artifact_is_404(client, owner_data):
    b = make_session(client, "operator", "linker")
    w = b.upload_ok("mine.png", plain_png(502))["work"]
    r = b.post("/sources", json={"workId": w["id"], "sourceCategory": "自有素材", "creationMethod": "人工创作", "licenseScope": "x",
                                 "registrant": "B", "registeredOn": "2025-12-01", "linkedArtifactId": owner_data["artifact"]})
    assert_error(r, 404, "NOT_FOUND")
