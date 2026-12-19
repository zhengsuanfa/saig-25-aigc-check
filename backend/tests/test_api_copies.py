"""Authorized visible-label copies: refusals (rights, existing label, pending review,
wording, size), success path with real bytes, idempotency, original unchanged."""
from __future__ import annotations

import hashlib
import io

import pytest
from PIL import Image

from testkit import assert_error, drain, labelled_png, make_session, plain_png

pytestmark = pytest.mark.api


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


GOOD = {"text": "AI生成", "position": "右下", "marginPx": 24, "heightRatio": 0.06, "style": "auto", "plateOpacity": 0.85,
        "rightsConfirmed": True, "authorizationBasis": "pytest: 自有测试图，授权在副本补标", "operator": "QA"}


@pytest.fixture(scope="module")
def works(client):
    api = make_session(client, "operator", "copies")
    clean_bytes = plain_png(301, w=640, h=420)
    clean = api.upload_ok("clean.png", clean_bytes)["work"]
    labelled = api.upload_ok("labelled.png", labelled_png(seed=302, text="AI生成", corner="左上"))["work"]
    pending = api.upload_ok("pending.png", plain_png(303, w=640, h=420))["work"]
    drain()
    r = api.post("/reviews", json={"workId": pending["id"], "decision": "uncertain", "reviewer": "QA"})
    assert r.status_code == 201
    return {"api": api, "clean": api.work(clean["id"]), "clean_bytes": clean_bytes, "labelled": api.work(labelled["id"]),
            "pending": api.work(pending["id"])}


def test_preconditions(works):
    assert works["clean"]["explicitStatus"] == "not_detected"
    assert works["labelled"]["explicitStatus"] == "detected"
    assert works["pending"]["explicitStatus"] == "review"


def test_refused_without_rights_confirmation(works):
    api = works["api"]
    for body in ({"workId": works["clean"]["id"]}, {**GOOD, "workId": works["clean"]["id"], "rightsConfirmed": False}):
        assert_error(api.post("/authorized-copies", json=body), 403, "RIGHTS_NOT_CONFIRMED")
    assert_error(api.post("/authorized-copies", json={**GOOD, "workId": works["clean"]["id"], "operator": " "}), 422, "VALIDATION_ERROR")
    assert_error(api.post("/authorized-copies", json={**GOOD, "workId": works["clean"]["id"], "authorizationBasis": ""}), 422, "VALIDATION_ERROR")
    assert api.get(f"/artifacts?workId={works['clean']['id']}").json()["items"] == []


def test_refused_when_work_already_has_a_label(works):
    api = works["api"]
    err = assert_error(api.post("/authorized-copies", json={**GOOD, "workId": works["labelled"]["id"]}), 409, "EXISTING_LABEL_CONFLICT")
    assert err["details"]["location"] == "左上"
    assert_error(api.post("/authorized-copies/preview", json={**GOOD, "workId": works["labelled"]["id"]}), 409, "EXISTING_LABEL_CONFLICT")


def test_refused_while_review_pending(works):
    api = works["api"]
    assert_error(api.post("/authorized-copies", json={**GOOD, "workId": works["pending"]["id"]}), 409, "REVIEW_REQUIRED")


def test_refused_before_detection(works):
    api = works["api"]
    w = api.upload_ok("fresh.png", plain_png(304))["work"]   # job queued, not run
    assert_error(api.post("/authorized-copies", json={**GOOD, "workId": w["id"]}), 409, "DETECTION_REQUIRED")


@pytest.mark.parametrize("text", ["原创设计", "AI设计", "人工智能", "生成内容", "A1生成", "Made by hand"])
def test_label_text_must_have_ai_and_generation_elements(works, text):
    err = assert_error(works["api"].post("/authorized-copies", json={**GOOD, "workId": works["clean"]["id"], "text": text}), 422, "VALIDATION_ERROR")
    assert err["details"].get("field") == "text"


@pytest.mark.parametrize("text,word", [("AI生成 已备案", "备案"), ("AI生成认证", "认证"), ("官方AI生成", "官方"), ("AI生成·合规", "合规")])
def test_label_text_must_not_claim_endorsement(works, text, word):
    err = assert_error(works["api"].post("/authorized-copies", json={**GOOD, "workId": works["clean"]["id"], "text": text}), 422, "VALIDATION_ERROR")
    assert word in err["details"]["words"]


@pytest.mark.parametrize("patch", [{"heightRatio": 0.04}, {"heightRatio": 0.3}, {"position": "中央"}, {"plateOpacity": 0.2},
                                   {"style": "neon"}, {"text": "A"}, {"marginPx": -1}])
def test_geometry_and_style_validation(works, patch):
    assert_error(works["api"].post("/authorized-copies", json={**GOOD, "workId": works["clean"]["id"], **patch}), 422, "VALIDATION_ERROR")


def test_label_that_does_not_fit_is_refused(works):
    r = works["api"].post("/authorized-copies", json={**GOOD, "workId": works["clean"]["id"], "marginPx": 400})
    assert_error(r, 422, "VALIDATION_ERROR")


def test_preview_returns_png_without_storing(works):
    api = works["api"]
    r = api.post("/authorized-copies/preview", json={**GOOD, "workId": works["clean"]["id"], "position": "左下"})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(r.content)).format == "PNG"
    assert '"textHeightRatio"' in r.headers["x-label-geometry"]
    assert api.get(f"/artifacts?workId={works['clean']['id']}").json()["items"] == []


def test_authorized_copy_success_and_idempotency(works, settings):
    api, w, original = works["api"], works["clean"], works["clean_bytes"]
    body = {**GOOD, "workId": w["id"], "copyName": "补标副本"}
    r = api.post("/authorized-copies", json=body, headers={"Idempotency-Key": "copy-1"})
    assert r.status_code == 201, r.text
    art = r.json()
    assert art["kind"] == "authorized_copy" and art["workId"] == w["id"] and art["filename"] == "补标副本.png"
    assert art["sourceSha256"] == w["sha256"] and art["sha256"] != w["sha256"]
    p = art["params"]
    assert p["copyCheck"]["status"] == "detected" and p["copyCheck"]["location"] == "右下"   # OCR re-reads the drawn label
    assert p["geometry"]["textHeightRatio"] >= 0.05 and p["geometry"]["contrastRatio"] >= 4.5
    assert p["originalSha256Before"] == p["originalSha256After"] == w["sha256"]
    assert art["authorization"]["rightsConfirmed"] is True and art["authorization"]["operator"] == "QA"
    assert "不是法律意见" in art["authorization"]["disclaimer"]

    dl = api.get(f"/artifacts/{art['id']}/download")
    assert dl.status_code == 200 and dl.headers["content-type"] == "image/png"
    assert sha(dl.content) == dl.headers["x-content-sha256"] == art["sha256"] and len(dl.content) == art["sizeBytes"]
    assert "attachment" in dl.headers["content-disposition"] and "filename*=UTF-8''" in dl.headers["content-disposition"]
    copy = Image.open(io.BytesIO(dl.content))
    orig = Image.open(io.BytesIO(original))
    assert copy.size == orig.size and copy.tobytes() != orig.convert(copy.mode).tobytes()

    # original untouched: bytes served, on-disk bytes, permissions
    f = api.get(f"/works/{w['id']}/file")
    assert f.content == original and sha(f.content) == w["sha256"]
    on_disk = settings.store_dir / api.workspace_id / "originals" / f"{w['sha256']}.png"
    assert on_disk.read_bytes() == original and on_disk.stat().st_mode & 0o222 == 0

    # idempotent replay: same body + key -> same artifact, no second file
    again = api.post("/authorized-copies", json=body, headers={"Idempotency-Key": "copy-1"})
    assert again.status_code == 201 and again.json() == art and again.headers.get("idempotent-replay") == "true"
    other = api.post("/authorized-copies", json={**body, "position": "左上"}, headers={"Idempotency-Key": "copy-1"})
    assert_error(other, 409, "IDEMPOTENCY_MISMATCH")
    assert [a["id"] for a in api.get(f"/artifacts?workId={w['id']}").json()["items"]] == [art["id"]]
    assert api.get(f"/artifacts/{art['id']}").json()["id"] == art["id"]
    assert api.work(w["id"])["artifactCount"] == 1


def test_inline_download_and_unknown_artifact(works):
    api = works["api"]
    arts = api.get("/artifacts").json()["items"]
    assert arts, "previous test must have created a copy"
    r = api.get(f"/artifacts/{arts[0]['id']}/download?inline=true")
    assert r.headers["content-disposition"].startswith("inline")
    assert_error(api.get("/artifacts/art_missing/download"), 404, "NOT_FOUND")
