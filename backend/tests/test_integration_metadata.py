"""Implicit label (XMP TC260:AIGC) written to a NEW copy, then re-opened from disk by
ExifTool in a separate process. The test also runs its own ExifTool process on the
downloaded bytes and parses the chunks itself, so the check does not rely on the
app's comparison code."""
from __future__ import annotations

import hashlib
import io
import json

import pytest
from PIL import Image

from app.metadata import containers

from testkit import (AIGC_FIELDS, DC_TITLE, TC260_NS, assert_error, canvas, drain, exiftool_aigc, exiftool_tags, jpeg_bytes,
                     labelled_png, make_session, plain_png, png_bytes, png_with_text_and_xmp, split_chunks, webp_bytes)

pytestmark = pytest.mark.integration


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


FIELDS = {"Label": "1", "ContentProducer": "SAIG25-TEST-PRODUCER", "ProduceID": "SAIG25-PYTEST-0001", "ReservedCode1": "rc1"}
AUTH = {"rightsConfirmed": True, "authorizationBasis": "pytest: 自制测试图，仅供读写元数据", "operator": "QA"}
EXPECTED = {**FIELDS, "ContentPropagator": "SAIG25-TEST-PRODUCER", "PropagateID": "SAIG25-PYTEST-0001", "ReservedCode2": ""}


@pytest.fixture(scope="module")
def api(client):
    return make_session(client, "operator", "metadata")


@pytest.fixture(scope="module")
def png_case(api, settings, tmp_path_factory):
    src = png_with_text_and_xmp(png_bytes(canvas(480, 320, seed=201, distractor=None)))
    work = api.upload_ok("带字段.png", src)["work"]
    r = api.post("/metadata/write-copy", json={"workId": work["id"], **FIELDS, **AUTH, "copyName": "隐式副本"})
    assert r.status_code == 201, r.text
    body = r.json()
    dl = api.get(f"/artifacts/{body['artifact']['id']}/download")
    assert dl.status_code == 200
    out = tmp_path_factory.mktemp("png_case") / "downloaded-copy.png"
    out.write_bytes(dl.content)
    return {"src": src, "work": work, "body": body, "copy": dl.content, "copy_path": out, "dl": dl}


def test_readback_by_independent_process_matches_all_7_fields(png_case):
    rb = png_case["body"]["readback"]
    assert rb["status"] == "match", rb
    assert rb["reader"] == "exiftool" and rb["readerVersion"].startswith("ExifTool 13")
    assert [r["field"] for r in rb["rows"]] == AIGC_FIELDS
    for row in rb["rows"]:
        assert row["status"] == "match" and row["expected"] == EXPECTED[row["field"]] == row["actual"], row
    c = rb["checks"]
    assert c["labelCount"] == 1 and [t.upper() for t in c["carrierTags"]] == ["XMP-TC260:AIGC"]
    assert c["preserved"] is True and c["removed"] == [] and c["changed"] == []
    assert c["pixelStreamIdentical"] is True and c["decodedPixelsIdentical"] is True
    assert c["originalUnchanged"] is True and c["originalSha256Now"] == png_case["work"]["sha256"]
    assert c["copySha256Now"] == c["copySha256Recorded"] == png_case["body"]["artifact"]["sha256"]
    assert png_case["body"]["compliance"]["status"] == "unverified"   # never a fake compliance verdict
    assert png_case["body"]["compliance"]["providerCodeStructure"] == "not_a_registered_code_format"


def test_empty_propagation_elements_are_filled_from_producer_and_reported(api, png_case):
    """GB 45438-2025 §6.1 a) requires all 5 elements; Annex E b) 注1: on the generation provider's first
    write the propagation elements equal the producer elements. The copy says which were filled and why."""
    body = png_case["body"]
    filled = body["propagationFilled"]
    assert [(f["field"], f["from"], f["value"]) for f in filled] == [
        ("ContentPropagator", "ContentProducer", "SAIG25-TEST-PRODUCER"), ("PropagateID", "ProduceID", "SAIG25-PYTEST-0001")]
    assert all("附录 E b) 注1" in f["basis"] and "首次写入" in f["basis"] for f in filled)
    # the value is only ever the operator's own producer element, never another identity
    assert {r["field"]: r["actual"] for r in body["readback"]["rows"]}["ContentPropagator"] == FIELDS["ContentProducer"]
    assert any("注1" in r and "取自 ContentProducer、ProduceID" in r for r in body["compliance"]["reasons"])
    # stored with the copy, so the readback screen can show it after a reload
    art = api.get(f"/artifacts/{body['artifact']['id']}").json()
    assert art["params"]["propagationFilled"] == filled


def test_downloaded_copy_read_by_our_own_exiftool_process(png_case):
    dl = png_case["dl"]
    assert sha(png_case["copy"]) == dl.headers["x-content-sha256"] == png_case["body"]["artifact"]["sha256"]
    assert png_case["body"]["artifact"]["filename"] == "隐式副本.png"
    tags = exiftool_tags(png_case["copy_path"])
    values = exiftool_aigc(tags)
    assert values == [EXPECTED], values
    assert list(values[0]) == AIGC_FIELDS
    # other fields survived: tEXt Comment and XMP dc:title
    assert any(k.endswith(":Comment") and v == "pytest: keep this tEXt chunk" for k, v in tags.items()), tags
    assert any(k.endswith(":Title") and v == DC_TITLE for k, v in tags.items()), tags


def test_copy_structure_is_original_plus_one_merged_packet(png_case):
    before, after = split_chunks(png_case["src"]), split_chunks(png_case["copy"])
    assert [c[2] for c in after if c[0] != b"iTXt"] == [c[2] for c in before if c[0] != b"iTXt"]
    xmp_after = [c for c in after if c[0] == b"iTXt" and c[1].startswith(b"XML:com.adobe.xmp\x00")]
    assert len(xmp_after) == 1
    packet = xmp_after[0][1].split(b"\x00", 5)[-1].decode("utf-8")
    assert DC_TITLE in packet and TC260_NS in packet and 'xmlns:TC260=' in packet
    assert b"".join(c[1] for c in after if c[0] == b"IDAT") == b"".join(c[1] for c in before if c[0] == b"IDAT")
    a, b = Image.open(io.BytesIO(png_case["src"])), Image.open(io.BytesIO(png_case["copy"]))
    assert a.tobytes() == b.tobytes()


def test_original_unchanged_and_read_only(api, png_case, settings):
    f = api.get(f"/works/{png_case['work']['id']}/file")
    assert f.content == png_case["src"] and sha(f.content) == png_case["work"]["sha256"]
    orig = settings.store_dir / api.workspace_id / "originals" / f"{png_case['work']['sha256']}.png"
    art = settings.store_dir / api.workspace_id / "artifacts" / f"{png_case['body']['artifact']['id']}.png"
    for p in (orig, art):
        assert p.stat().st_mode & 0o222 == 0, (p, oct(p.stat().st_mode))
    assert art.read_bytes() == png_case["copy"]


def test_second_write_is_refused(api, png_case):
    art_id = png_case["body"]["artifact"]["id"]
    err = assert_error(api.post("/metadata/write-copy", json={"artifactId": art_id, **FIELDS, "ProduceID": "OTHER", **AUTH}),
                       409, "EXISTING_METADATA_LABEL")
    assert err["details"]["existing"]["hasLabel"] is True
    assert len(api.get(f"/artifacts?workId={png_case['work']['id']}").json()["items"]) == 1


def test_verify_again_and_readback_history(api, png_case):
    art_id = png_case["body"]["artifact"]["id"]
    r = api.post("/metadata/verify", json={"artifactId": art_id})
    assert r.status_code == 200 and r.json()["status"] == "match"
    items = api.get(f"/metadata/readbacks?artifactId={art_id}").json()["items"]
    assert len(items) == 2 and all(i["status"] == "match" for i in items)


def test_metadata_read_reports_both_readers(api, png_case):
    r = api.post("/metadata/read", json={"artifactId": png_case["body"]["artifact"]["id"]})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["hasLabel"] is True and body["target"]["fileSha256"] == png_case["body"]["artifact"]["sha256"]
    assert body["independent"]["labelCount"] == 1 and body["independent"]["labels"][0]["fields"] == EXPECTED
    assert body["internal"]["labelCount"] == 1 and body["internal"]["aigcXmp"][0]["fields"] == EXPECTED
    plain = api.post("/metadata/read", json={"workId": png_case["work"]["id"]}).json()
    assert plain["hasLabel"] is False and plain["independent"]["labelCount"] == 0
    assert_error(api.post("/metadata/read", json={"workId": png_case["work"]["id"], "artifactId": png_case["body"]["artifact"]["id"]}),
                 422, "VALIDATION_ERROR")
    assert_error(api.post("/metadata/read", json={}), 422, "VALIDATION_ERROR")


def test_tampered_copy_is_reported_as_mismatch(api, png_case, settings):
    """Overwrite the stored copy with a different label value: verify must say mismatch, per field, with reasons."""
    art = png_case["body"]["artifact"]
    path = settings.store_dir / api.workspace_id / "artifacts" / f"{art['id']}.png"
    packet = containers.png_get_xmp(png_case["copy"]).decode("utf-8").replace("SAIG25-PYTEST-0001", "SAIG25-PYTEST-9999")
    tampered = containers.png_set_xmp(png_case["copy"], packet.encode("utf-8"))
    path.chmod(0o644)
    path.write_bytes(tampered)
    path.chmod(0o444)
    try:
        rb = api.post("/metadata/verify", json={"artifactId": art["id"]}).json()
        assert rb["status"] == "mismatch"
        bad = {r["field"]: r for r in rb["rows"] if r["status"] != "match"}
        assert set(bad) == {"ProduceID", "PropagateID"}
        assert bad["ProduceID"]["actual"] == "SAIG25-PYTEST-9999" and bad["ProduceID"]["reason"]
        assert rb["checks"]["copySha256Now"] != rb["checks"]["copySha256Recorded"]
        assert_error(api.get(f"/artifacts/{art['id']}/download"), 500, "INTERNAL_ERROR")  # hash guard on download
    finally:
        path.chmod(0o644)
        path.write_bytes(png_case["copy"])
        path.chmod(0o444)
    assert api.post("/metadata/verify", json={"artifactId": art["id"]}).json()["status"] == "match"


def test_jpeg_with_exif_round_trip(api, tmp_path):
    src = jpeg_bytes(canvas(400, 260, seed=202, distractor=None), exif=True)
    w = api.upload_ok("photo.jpg", src, mime="image/jpeg")["work"]
    r = api.post("/metadata/write-copy", json={"workId": w["id"], "Label": "2", "ContentProducer": "JPEG-PRODUCER",
                                                "ProduceID": "J-1", "ContentPropagator": "PLATFORM-P", "PropagateID": "P-7", **AUTH})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["readback"]["status"] == "match", body["readback"]
    assert body["readback"]["checks"]["pixelStreamIdentical"] is True and body["readback"]["checks"]["preserved"] is True
    # explicitly supplied propagation elements are written as given, nothing is filled, and the
    # difference from Annex E 注1 (first write: propagator = producer) is stated, not hidden
    assert body["propagationFilled"] == []
    assert any(r.startswith("ContentPropagator、PropagateID 与生成方要素不同") for r in body["compliance"]["reasons"])
    copy = api.get(f"/artifacts/{body['artifact']['id']}/download").content
    p = tmp_path / "copy.jpg"
    p.write_bytes(copy)
    tags = exiftool_tags(p)
    assert exiftool_aigc(tags) == [{"Label": "2", "ContentProducer": "JPEG-PRODUCER", "ProduceID": "J-1", "ReservedCode1": "",
                                    "ContentPropagator": "PLATFORM-P", "PropagateID": "P-7", "ReservedCode2": ""}]
    assert tags.get("IFD0:Make") == "YinheTestCam" and tags.get("IFD0:Software") == "pytest-synth"
    assert containers.jpeg_scan_data(copy) == containers.jpeg_scan_data(src)
    assert sha(api.get(f"/works/{w['id']}/file").content) == w["sha256"] == sha(src)


@pytest.mark.parametrize("seed,patch,code,status", [
    (211, {"rightsConfirmed": False}, "RIGHTS_NOT_CONFIRMED", 403),
    (212, {"operator": ""}, "VALIDATION_ERROR", 422),
    (213, {"Label": "4"}, "VALIDATION_ERROR", 422),
    (214, {"ContentProducer": "有 空格"}, "VALIDATION_ERROR", 422),
    (215, {"ProduceID": 'q"uote'}, "VALIDATION_ERROR", 422),
    (216, {"ContentProducer": ""}, "VALIDATION_ERROR", 422),
])
def test_write_refusals(api, seed, patch, code, status):
    w = api.upload_ok(f"refuse-{seed}.png", plain_png(seed))["work"]
    body = {"workId": w["id"], **FIELDS, **AUTH, **patch}
    assert_error(api.post("/metadata/write-copy", json=body), status, code)
    assert api.get(f"/artifacts?workId={w['id']}").json()["items"] == []


def test_webp_is_not_written_and_says_so(api):
    w = api.upload_ok("x.webp", webp_bytes(220), mime="image/webp")["work"]
    err = assert_error(api.post("/metadata/write-copy", json={"workId": w["id"], **FIELDS, **AUTH}), 422, "UNSUPPORTED_FORMAT")
    assert "webp" in json.dumps(err["details"]).lower()


def test_verify_only_for_metadata_copies(api, png_case):
    assert_error(api.post("/metadata/verify", json={"artifactId": "art_nope"}), 404, "NOT_FOUND")


def test_reader_unavailable_and_timeout(api, png_case, settings, monkeypatch, tmp_path):
    from app.metadata import exiftool as reader

    monkeypatch.setattr(settings, "exiftool_path", tmp_path / "missing-exiftool")
    assert_error(api.post("/metadata/read", json={"workId": png_case["work"]["id"]}), 503, "READER_UNAVAILABLE")
    monkeypatch.undo()

    import subprocess

    def slow(*a, **kw):
        raise subprocess.TimeoutExpired(a[0] if a else "exiftool", kw.get("timeout", 30))

    monkeypatch.setattr(reader.subprocess, "run", slow)
    assert_error(api.post("/metadata/read", json={"workId": png_case["work"]["id"]}), 504, "UPSTREAM_TIMEOUT")
    # a failing reader during write-copy is recorded as an error readback, never as a match
    w = api.upload_ok("reader-down.png", plain_png(230))["work"]
    r = api.post("/metadata/write-copy", json={"workId": w["id"], **FIELDS, **AUTH})
    assert r.status_code == 201
    rb = r.json()["readback"]
    assert rb["status"] == "error" and rb["errorCode"] == "UPSTREAM_TIMEOUT"


def test_matrix_explicit_and_implicit_are_independent(api):
    """仅显式 / 仅隐式 / 两者都有 / 两者都无: pixel detection never looks at metadata and vice versa."""
    from app.metadata import aigc, service

    fields = aigc.build_fields(FIELDS)
    explicit_only = labelled_png(seed=241, text="AI生成", corner="右上")
    neither = png_bytes(canvas(seed=242))
    implicit_only = service.write_copy_bytes(neither, "png", fields)[0]
    both = service.write_copy_bytes(explicit_only, "png", fields)[0]
    ids = {}
    for name, data in [("explicit_only", explicit_only), ("implicit_only", implicit_only), ("both", both), ("neither", neither)]:
        ids[name] = api.upload_ok(f"{name}.png", data)["work"]["id"]
    drain()
    got = {k: api.work(v) for k, v in ids.items()}
    assert got["explicit_only"]["explicitStatus"] == "detected" and got["explicit_only"]["implicit"]["hasLabel"] is False
    assert got["both"]["explicitStatus"] == "detected" and got["both"]["implicit"]["hasLabel"] is True
    assert got["implicit_only"]["explicitStatus"] == "not_detected" and got["implicit_only"]["implicit"]["hasLabel"] is True
    assert got["neither"]["explicitStatus"] == "not_detected" and got["neither"]["implicit"]["hasLabel"] is False
    assert got["explicit_only"]["detection"]["location"] == got["both"]["detection"]["location"] == "右上"
    # an image carrying someone's implicit label can't receive another one
    assert_error(api.post("/metadata/write-copy", json={"workId": ids["implicit_only"], **FIELDS, **AUTH}), 409, "EXISTING_METADATA_LABEL")
