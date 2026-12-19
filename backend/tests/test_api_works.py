"""Upload validation, dedupe, batches, idempotency, concurrency, in-place refusal,
re-detection and reviews."""
from __future__ import annotations

import hashlib
import threading

import pytest
from fastapi.testclient import TestClient

from testkit import (Api, assert_error, canvas, corrupt_png, drain, gif_bytes, jpeg_bytes, labelled_png, make_session,
                     plain_png, webp_bytes)

pytestmark = pytest.mark.api


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ------------------------------------------------------------------ upload validation

@pytest.mark.parametrize("name,data,code,status", [
    ("looks-like.png", gif_bytes(), "UNSUPPORTED_TYPE", 415),
    ("notes.png", "这不是图片，只是文字 just text".encode("utf-8"), "UNSUPPORTED_TYPE", 415),
    ("fake.jpg", b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF", "UNSUPPORTED_TYPE", 415),
    ("broken.png", corrupt_png(plain_png(11)), "DECODE_FAILED", 422),
    ("broken.jpg", jpeg_bytes(canvas(300, 200, distractor=None))[:1500], "DECODE_FAILED", 422),
    ("empty.png", b"", "DECODE_FAILED", 422),
], ids=["gif-named-png", "text-named-png", "pdf-named-jpg", "truncated-png", "truncated-jpg", "empty"])
def test_rejected_uploads(operator, name, data, code, status):
    err = assert_error(operator.upload(name, data), status, code)
    assert err["message"]
    assert operator.get("/works").json()["items"] == []


def test_oversize_upload_is_413(operator, settings, monkeypatch):
    data = plain_png(12)
    monkeypatch.setattr(settings, "max_upload_bytes", len(data) - 1)
    err = assert_error(operator.upload("big.png", data), 413, "PAYLOAD_TOO_LARGE")
    assert err["details"]["limitBytes"] == len(data) - 1


def test_decode_pixel_limit(operator, settings, monkeypatch):
    monkeypatch.setattr(settings, "max_pixels", 10_000)
    assert_error(operator.upload("wide.png", plain_png(13, w=200, h=100)), 422, "IMAGE_TOO_LARGE")


def test_supported_formats_and_type_from_bytes_not_name(operator):
    png = plain_png(14)
    r = operator.upload_ok("actually-png.jpg", png, mime="image/jpeg")   # name and declared mime lie
    assert r["work"]["format"] == "png" and r["work"]["mime"] == "image/png"
    j = operator.upload_ok("photo.jpeg", jpeg_bytes(canvas(300, 200, seed=2, distractor=None)), mime="image/jpeg")["work"]
    assert j["format"] == "jpeg" and (j["width"], j["height"]) == (300, 200)
    w = operator.upload_ok("x.webp", webp_bytes(15), mime="image/webp")["work"]
    assert w["format"] == "webp"


def test_upload_creates_read_only_original_and_serves_true_bytes(operator, settings):
    data = plain_png(16)
    body = operator.upload_ok("原图.png", data)
    w = body["work"]
    assert body["outcome"] == "created" and body["jobId"] and w["sha256"] == sha(data) and w["sizeBytes"] == len(data)
    assert w["explicitStatus"] == "queued" and w["code"].startswith("J-")
    f = operator.get(f"/works/{w['id']}/file")
    assert f.status_code == 200 and f.content == data
    assert f.headers["content-type"] == "image/png" and f.headers["x-content-sha256"] == sha(data)
    assert "filename*=UTF-8''%E5%8E%9F%E5%9B%BE.png" in f.headers["content-disposition"]
    path = settings.store_dir / operator.workspace_id / "originals" / f"{sha(data)}.png"
    assert path.read_bytes() == data
    assert path.stat().st_mode & 0o222 == 0, oct(path.stat().st_mode)


def test_duplicate_by_sha256_even_with_another_name(operator):
    data = plain_png(17)
    first = operator.upload_ok("a.png", data)
    second = operator.upload_ok("renamed-copy.png", data)
    assert second["outcome"] == "duplicate"
    assert second["work"]["id"] == first["work"]["id"]
    assert second["work"]["originalName"] == "a.png"
    assert second["jobId"] is None  # detection already queued for the first upload: no second job
    assert len(operator.get("/works").json()["items"]) == 1


def test_batch_progress_counts_and_rejections(operator):
    files = [("files", ("a.png", plain_png(21), "image/png")), ("files", ("b.png", plain_png(22), "image/png")),
             ("files", ("bad.png", b"not an image", "image/png")), ("files", ("a-again.png", plain_png(21), "image/png"))]
    r = operator.post("/batches", files=files, data={"name": "批次一"})
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["name"] == "批次一" and len(b["items"]) == 4
    assert [i["outcome"] for i in b["items"]] == ["created", "created", "rejected", "duplicate"]
    assert b["items"][2]["errorCode"] == "UNSUPPORTED_TYPE"
    assert b["rejected"] == 1 and b["duplicates"] == 1
    assert b["jobs"]["total"] == 2 and b["jobs"]["queued"] == 2
    assert b["progress"] == {"done": 0, "total": 2, "finished": False}
    assert drain() == 2
    b2 = operator.get(f"/batches/{b['id']}").json()
    assert b2["jobs"]["succeeded"] == 2 and b2["progress"] == {"done": 2, "total": 2, "finished": True}
    works = operator.get(f"/works?batchId={b['id']}").json()
    assert [w["originalName"] for w in works["items"]] == ["a.png", "b.png"]
    assert all(w["explicitStatus"] == "not_detected" for w in works["items"])
    assert works["counts"]["all"] == 2 and works["counts"]["done"] == 2
    assert operator.get("/batches").json()["items"][0]["id"] == b["id"]


def test_batch_file_count_limit(operator, settings, monkeypatch):
    monkeypatch.setattr(settings, "max_files_per_batch", 2)
    files = [("files", (f"{i}.png", plain_png(30 + i), "image/png")) for i in range(3)]
    assert_error(operator.post("/batches", files=files), 429, "QUOTA_EXCEEDED")


def test_batch_cancel_marks_jobs_cancelled(operator):
    files = [("files", (f"c{i}.png", plain_png(40 + i), "image/png")) for i in range(2)]
    b = operator.post("/batches", files=files).json()
    c = operator.post(f"/batches/{b['id']}/cancel")
    assert c.status_code == 200
    assert c.json()["jobs"]["cancelled"] == 2 and c.json()["progress"]["finished"] is True
    assert drain() == 0
    assert {w["explicitStatus"] for w in operator.get(f"/works?batchId={b['id']}").json()["items"]} == {"cancelled"}


def test_batch_idempotency_key_replay_and_mismatch(operator):
    files = [("files", ("i.png", plain_png(51), "image/png"))]
    r1 = operator.post("/batches", files=files, headers={"Idempotency-Key": "batch-key-1"})
    r2 = operator.post("/batches", files=files, headers={"Idempotency-Key": "batch-key-1"})
    assert r1.status_code == r2.status_code == 201
    assert r2.json() == r1.json()
    assert r2.headers.get("idempotent-replay") == "true" and "idempotent-replay" not in r1.headers
    assert len(operator.get("/batches").json()["items"]) == 1
    other = [("files", ("j.png", plain_png(52), "image/png"))]
    assert_error(operator.post("/batches", files=other, headers={"Idempotency-Key": "batch-key-1"}), 409, "IDEMPOTENCY_MISMATCH")
    assert_error(operator.post("/batches", files=other, headers={"Idempotency-Key": "k" * 129}), 422, "VALIDATION_ERROR")


def test_concurrent_identical_uploads_create_one_work(app, operator):
    data = plain_png(61)
    results: list = [None] * 4
    barrier = threading.Barrier(4)

    def go(i: int) -> None:
        c = TestClient(app)  # own client/event loop per thread: truly concurrent requests
        api = Api(c, operator.token)
        barrier.wait()
        results[i] = api.upload(f"same-{i}.png", data)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert all(r is not None and r.status_code == 201 for r in results), [r and r.text for r in results]
    outcomes = sorted(r.json()["outcome"] for r in results)
    assert outcomes == ["created", "duplicate", "duplicate", "duplicate"]
    assert len({r.json()["work"]["id"] for r in results}) == 1
    assert len(operator.get("/works").json()["items"]) == 1
    jobs = [r.json()["jobId"] for r in results if r.json()["jobId"]]
    assert len(jobs) == 1


# ------------------------------------------------------------------ originals are never modified

def test_in_place_modification_is_refused(operator):
    data = plain_png(71)
    w = operator.upload_ok("keep.png", data)["work"]
    assert_error(operator.put(f"/works/{w['id']}/file", content=b"overwrite"), 403, "IN_PLACE_FORBIDDEN")
    assert_error(operator.post(f"/works/{w['id']}/file", content=b"overwrite"), 403, "IN_PLACE_FORBIDDEN")
    r = operator.delete(f"/works/{w['id']}/file")
    assert r.status_code in (403, 405) and r.json()["error"]["code"] == "FORBIDDEN"
    assert operator.get(f"/works/{w['id']}/file").content == data


# ------------------------------------------------------------------ re-detection and reviews

@pytest.fixture(scope="module")
def reviewed(client):
    """One labelled and one unlabelled work, detected by the real worker."""
    api = make_session(client, "operator", "reviews")
    lab = api.upload_ok("labelled.png", labelled_png(seed=81, text="AI生成", corner="右下"))["work"]
    clean = api.upload_ok("clean.png", plain_png(82))["work"]
    drain()
    return api, api.work(lab["id"]), api.work(clean["id"])


def test_detection_shapes(reviewed):
    api, lab, clean = reviewed
    assert lab["explicitStatus"] == "detected" and lab["detection"]["location"] == "右下"
    d = api.get(f"/detections/{lab['detection']['id']}").json()
    assert d["imageSha256"] == lab["sha256"] and d["engine"] == "rapidocr" and d["lines"]
    c = d["candidates"][0]
    assert {"text", "phrase", "kind", "ocr_conf", "confidence", "bbox", "location", "passes", "reason"} <= set(c)
    assert all(0 <= c["bbox"][k] <= 1 for k in ("x", "y", "w", "h"))
    assert clean["explicitStatus"] == "not_detected" and clean["detection"]["location"] is None
    assert api.get(f"/detections?workId={lab['id']}").json()["items"][0]["id"] == d["id"]
    assert lab["job"]["status"] == "succeeded" and lab["job"]["resultId"] == d["id"]


def test_redetect_is_async_and_deduplicated(reviewed):
    api, lab, _ = reviewed
    j1 = api.post("/detections", json={"workId": lab["id"]})
    j2 = api.post("/detections", json={"workId": lab["id"]})
    assert j1.status_code == 202 and j2.status_code == 202
    assert j1.json()["id"] == j2.json()["id"] and j1.json()["status"] == "queued"
    assert api.work(lab["id"])["explicitStatus"] == "queued"
    assert drain() == 1
    w = api.work(lab["id"])
    assert w["explicitStatus"] == "detected" and len(w["detections"]) == 2
    assert_error(api.post("/detections", json={"workId": "wk_missing"}), 404, "NOT_FOUND")


def test_review_validation(reviewed):
    api, lab, clean = reviewed
    base = {"workId": clean["id"], "reviewer": "审核员"}
    assert_error(api.post("/reviews", json={**base, "decision": "present"}), 422, "VALIDATION_ERROR")  # needs bbox or detection
    assert_error(api.post("/reviews", json={**base, "decision": "present", "bbox": {"x": 0.1, "y": 0.1, "w": 0, "h": 0.1}}), 422, "VALIDATION_ERROR")
    assert_error(api.post("/reviews", json={**base, "decision": "present", "bbox": {"x": 1.2, "y": 0.1, "w": 0.1, "h": 0.1}}), 422, "VALIDATION_ERROR")
    assert_error(api.post("/reviews", json={**base, "decision": "absent", "reviewer": ""}), 422, "VALIDATION_ERROR")
    assert_error(api.post("/reviews", json={**base, "decision": "absent", "detectionId": lab["detection"]["id"]}), 422, "VALIDATION_ERROR")


def test_review_correction_changes_status_and_location(reviewed):
    api, _, clean = reviewed
    r = api.post("/reviews", json={"workId": clean["id"], "decision": "present", "bbox": {"x": 0.02, "y": 0.03, "w": 0.2, "h": 0.08},
                                   "text": "AI生成", "reviewer": "审核员甲", "note": "肉眼可见"})
    assert r.status_code == 201, r.text
    rv = r.json()
    assert rv["location"] == "左上" and rv["decision"] == "present" and rv["bbox"]["w"] == 0.2
    w = api.work(clean["id"])
    assert w["explicitStatus"] == "confirmed_present" and w["review"]["id"] == rv["id"]
    assert w["detection"]["status"] == "not_detected"  # machine result kept separately
    r2 = api.post("/reviews", json={"workId": clean["id"], "decision": "absent", "reviewer": "审核员乙"})
    assert r2.status_code == 201
    assert api.work(clean["id"])["explicitStatus"] == "confirmed_absent"
    assert [x["reviewer"] for x in api.get(f"/reviews?workId={clean['id']}").json()["items"]] == ["审核员乙", "审核员甲"]


def test_work_list_filters(reviewed):
    api, lab, _ = reviewed
    assert [w["id"] for w in api.get("/works?status=detected").json()["items"]] == [lab["id"]]
    assert [w["id"] for w in api.get("/works?q=LABELLED").json()["items"]] == [lab["id"]]
    assert [w["id"] for w in api.get(f"/works?q={lab['sha256'][:12]}").json()["items"]] == [lab["id"]]
