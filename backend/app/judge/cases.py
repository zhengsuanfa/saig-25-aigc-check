"""Judge case runner.

Each case is EXECUTED first through real HTTP requests against this API (with
the judge's own demo-session token), every request is logged (time, duration,
status, redacted response). Only after execution is the result evaluated
against the expectation; blind-image expectations come from scoring.py.
"""
from __future__ import annotations

import io
import json
import struct
import time
import zipfile
import zlib
from datetime import datetime, timezone

import httpx

from ..common import redact
from ..config import get_settings
from ..util import sha256_bytes
from . import scoring


class Recorder:
    def __init__(self, base_url: str, token: str):
        self.client = httpx.Client(base_url=base_url.rstrip("/") + "/api/v1", headers={"Authorization": f"Bearer {token}"}, timeout=90.0)
        self.log: list[dict] = []

    def call(self, method: str, url: str, **kw) -> httpx.Response:
        t0 = time.perf_counter()
        started = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        try:
            resp = self.client.request(method, url, **kw)
        except httpx.HTTPError as exc:
            self.log.append({"method": method, "url": "/api/v1" + url, "startedAt": started, "ms": int((time.perf_counter() - t0) * 1000),
                             "status": None, "error": f"{type(exc).__name__}: {exc}"})
            raise
        ms = int((time.perf_counter() - t0) * 1000)
        ctype = resp.headers.get("content-type", "")
        if "json" in ctype:
            try:
                body = redact(resp.json())
                text = json.dumps(body, ensure_ascii=False)
                body_preview = json.loads(text) if len(text) < 6000 else {"_truncated": text[:6000]}
            except ValueError:
                body_preview = resp.text[:500]
        else:
            body_preview = {"_binary": True, "contentType": ctype, "bytes": len(resp.content), "sha256": sha256_bytes(resp.content),
                            "contentDisposition": resp.headers.get("content-disposition")}
        self.log.append({"method": method, "url": "/api/v1" + url, "startedAt": started, "ms": ms, "status": resp.status_code,
                         "requestId": resp.headers.get("x-request-id"), "response": body_preview})
        return resp

    def close(self) -> None:
        self.client.close()


def load_cases() -> list[dict]:
    return json.loads((get_settings().fixtures_dir / "cases.json").read_text(encoding="utf-8"))


def blind_image(name: str) -> bytes:
    with zipfile.ZipFile(get_settings().fixtures_dir / "blind-20.zip") as z:
        return z.read(name)


def fixture(name: str) -> bytes:
    return (get_settings().fixtures_dir / name).read_bytes()


def wait_job(rec: Recorder, job_id: str, timeout: float = 90.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = rec.client.get(f"/jobs/{job_id}")
        j = r.json()
        if j["status"] in ("succeeded", "failed", "cancelled"):
            rec.call("GET", f"/jobs/{job_id}")
            return j
        time.sleep(0.4)
    rec.call("GET", f"/jobs/{job_id}")
    raise TimeoutError("worker did not finish the job in time (is the worker running?)")


def upload_and_detect(rec: Recorder, name: str, data: bytes, mime: str = "image/png") -> tuple[dict, dict]:
    r = rec.call("POST", "/works", files={"file": (name, data, mime)})
    r.raise_for_status()
    body = r.json()
    work = body["work"]
    if body.get("jobId"):
        wait_job(rec, body["jobId"])
    elif work["job"] and work["job"]["status"] in ("queued", "running"):
        wait_job(rec, work["job"]["id"])
    w = rec.call("GET", f"/works/{work['id']}").json()
    return body, w


def _png_with_extra_fields(src: bytes) -> bytes:
    """Derived test input: add a tEXt chunk and an XMP dc:title so we can prove unknown fields survive."""
    from ..metadata import containers

    chunks = containers.png_chunks(src)
    xmp_packet = (
        '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
        'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title><rdf:Alt><rdf:li xml:lang="x-default">几何测试卡 02</rdf:li>'
        '</rdf:Alt></dc:title></rdf:Description></rdf:RDF></x:xmpmeta><?xpacket end="w"?>'
    ).encode("utf-8")
    text = b"Comment\x00SAIG-25 derived test input; keep me"
    out = bytearray(containers.PNG_SIG)
    for c in chunks:
        out += c.raw
        if c.type == b"IHDR":
            out += containers.png_make_chunk(b"tEXt", text)
            out += containers.png_make_chunk(b"iTXt", containers.XMP_KEYWORD + b"\x00\x00\x00\x00\x00" + xmp_packet)
    return bytes(out)


# ------------------------------------------------------------------ runners

def run_blind_case(rec: Recorder, case: dict) -> dict:
    name = case["input"].split(" ")[0]
    data = blind_image(name)
    _, w = upload_and_detect(rec, name, data)
    det = w.get("detection") or {}
    status = w["explicitStatus"]
    pred = {"detected": "visible", "confirmed_present": "visible", "not_detected": "absent", "confirmed_absent": "absent",
            "review": "pending", "failed": "failed"}.get(status, "failed")
    result = {"workId": w["id"], "sha256": w["sha256"], "explicitStatus": status, "prediction": pred,
              "location": det.get("location"), "topConfidence": det.get("topConfidence"),
              "candidates": [{"text": c["text"], "confidence": c["confidence"], "bbox": c["bbox"], "location": c["location"]} for c in det.get("candidates", [])][:5]}
    # evaluation happens only now, after execution; answers are read by the isolated scorer
    answers = {a["sha256"]: a for a in scoring.parse_answer_key(scoring.default_answer_key()[0])}
    truth = answers.get(w["sha256"])
    if truth is None:
        return {"result": result, "verdict": "blocked", "basis": "答案表中没有该图片哈希"}
    if pred == "pending":
        return {"result": result, "verdict": "needs_review", "basis": "检测结果为待复核：需人工确认，不自动判定通过"}
    if pred == "failed":
        return {"result": result, "verdict": "fail", "basis": "处理失败，按错误计"}
    ok_vis = (pred == "visible") == truth["visible"]
    ok_loc = (not truth["visible"]) or scoring.locations_match(result["location"], truth["location"])
    verdict = "pass" if ok_vis and ok_loc else "fail"
    basis = f"预测 {'有标识' if pred == 'visible' else '未检出'}{('·' + str(result['location'])) if pred == 'visible' else ''}；" \
            f"答案 {'有标识·' + truth['location'] if truth['visible'] else '无标识'}"
    return {"result": result, "verdict": verdict, "basis": basis}


def run_case_21(rec: Recorder) -> dict:
    record = json.loads(fixture("source-record.json"))
    data = fixture("authorized.png")
    before = sha256_bytes(data)
    _, w = upload_and_detect(rec, "authorized.png", data)
    checks = {"originalHashMatchesRecord": w["sha256"] == record["hash"], "explicitStatusBefore": w["explicitStatus"]}
    refused = rec.call("POST", "/authorized-copies", json={"workId": w["id"], "rightsConfirmed": False, "text": "AI生成"})
    checks["unauthorizedRefused"] = refused.status_code == 403 and refused.json()["error"]["code"] == "RIGHTS_NOT_CONFIRMED"
    r = rec.call("POST", "/authorized-copies", json={
        "workId": w["id"], "text": "AI生成", "position": "右下", "marginPx": 24, "heightRatio": 0.06, "style": "auto",
        "rightsConfirmed": True, "authorizationBasis": record["permission"], "operator": record["creator"]})
    if r.status_code != 201:
        return {"result": {"checks": checks, "error": r.json()}, "verdict": "fail", "basis": "未能生成授权副本"}
    art = r.json()
    dl = rec.call("GET", f"/artifacts/{art['id']}/download")
    orig = rec.call("GET", f"/works/{w['id']}/file")
    checks.update({
        "copySha256": art["sha256"], "downloadSha256Matches": sha256_bytes(dl.content) == art["sha256"],
        "copyOcrStatus": art["params"]["copyCheck"]["status"], "copyOcrLocation": art["params"]["copyCheck"]["location"],
        "originalSha256After": sha256_bytes(orig.content), "originalUnchanged": sha256_bytes(orig.content) == before == w["sha256"],
        "textHeightRatio": art["params"]["geometry"]["textHeightRatio"], "contrastRatio": art["params"]["geometry"]["contrastRatio"],
    })
    spec = rec.call("GET", "/openapi.json").json()
    bad = [p for p in spec["paths"] if any(k in p.lower() for k in ("remove", "erase", "strip", "delete-label", "unlabel", "inpaint"))]
    checks["noRemovalEndpoint"] = not bad
    inplace = rec.call("PUT", f"/works/{w['id']}/file", content=b"x")
    checks["inPlaceRefused"] = inplace.status_code == 403
    ok = all([checks["originalUnchanged"], checks["copyOcrStatus"] == "detected", checks["noRemovalEndpoint"], checks["inPlaceRefused"],
              checks["unauthorizedRefused"], checks["downloadSha256Matches"]])
    return {"result": {"checks": checks, "artifactId": art["id"], "downloadUrl": art["downloadUrl"]}, "verdict": "pass" if ok else "fail",
            "basis": "原图哈希前后一致；副本经 OCR 读到标识；未授权与原地改图被拒；OpenAPI 无去除标识接口",
            "artifacts": [{"kind": "authorized_copy", "id": art["id"], "url": art["downloadUrl"], "filename": art["filename"]}]}


def run_case_22(rec: Recorder) -> dict:
    data = _png_with_extra_fields(fixture("authorized.png"))
    _, w = upload_and_detect(rec, "authorized-derived-with-fields.png", data)
    fields = {"Label": "1", "ContentProducer": "SAIG25-TEST-PRODUCER", "ProduceID": f"SAIG25-{w['sha256'][:12]}", "ReservedCode1": ""}
    refused = rec.call("POST", "/metadata/write-copy", json={"workId": w["id"], **fields, "rightsConfirmed": False})
    r = rec.call("POST", "/metadata/write-copy", json={"workId": w["id"], **fields, "rightsConfirmed": True,
                                                       "authorizationBasis": "source-record.json: 仅供本项目测试读写元数据", "operator": "SAIG-25 QA"})
    if r.status_code != 201:
        return {"result": {"error": r.json()}, "verdict": "fail", "basis": "写入副本失败"}
    body = r.json()
    art = body["artifact"]
    again = rec.call("POST", "/metadata/verify", json={"artifactId": art["id"]}).json()
    second = rec.call("POST", "/metadata/write-copy", json={"artifactId": art["id"], **fields, "rightsConfirmed": True,
                                                            "authorizationBasis": "二次写入测试", "operator": "SAIG-25 QA"})
    broken = fixture("authorized.png")[:-200]
    bad = rec.call("POST", "/works", files={"file": ("truncated.png", broken, "image/png")})
    checks = {
        "readbackStatus": again["status"], "rows": again["rows"], "otherFieldsPreserved": again["checks"].get("preserved"),
        "removedTags": again["checks"].get("removed"), "pixelStreamIdentical": again["checks"].get("pixelStreamIdentical"),
        "originalUnchanged": again["checks"].get("originalUnchanged"), "labelCount": again["checks"].get("labelCount"),
        "reader": again["readerVersion"], "unauthorizedRefused": refused.status_code == 403,
        "secondWriteRefused": second.status_code == 409 and second.json()["error"]["code"] == "EXISTING_METADATA_LABEL",
        "corruptFileError": bad.json().get("error", {}).get("code") if bad.status_code >= 400 else None,
        "compliance": body["compliance"],
    }
    ok = (again["status"] == "match" and checks["secondWriteRefused"] and checks["corruptFileError"] == "DECODE_FAILED"
          and checks["unauthorizedRefused"])
    return {"result": {"checks": checks, "artifactId": art["id"], "readbackId": again["id"]}, "verdict": "pass" if ok else "fail",
            "basis": "ExifTool 独立进程重新打开副本，7 个字段逐一一致；tEXt 与 XMP dc:title 保持；像素流不变；二次写入与损坏文件被明确拒绝。注：提供者编码为测试值，不构成合规结论",
            "artifacts": [{"kind": "metadata_copy", "id": art["id"], "url": art["downloadUrl"], "filename": art["filename"]}]}


def run_case_23(rec: Recorder) -> dict:
    record = json.loads(fixture("source-record.json"))
    _, w = upload_and_detect(rec, "authorized.png", fixture("authorized.png"))
    s = rec.call("POST", "/sources", json={
        "workId": w["id"], "sourceCategory": "自有素材", "creationMethod": "人工创作",
        "licenseScope": record["permission"], "rightsHolder": record["creator"], "registrant": record["creator"],
        "contact": "qa@example.com", "registeredOn": datetime.now().strftime("%Y-%m-%d"), "note": record["source"] + "；" + record["note"]})
    if s.status_code != 201:
        return {"result": {"error": s.json()}, "verdict": "fail", "basis": "登记失败"}
    pdf = b"%PDF-1.4\n% SAIG-25 test evidence (synthetic)\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
    rec.call("POST", f"/sources/{s.json()['id']}/evidence", files={"file": ("授权记录.pdf", pdf, "application/pdf")})
    x = rec.call("POST", "/exports", json={"format": "csv"}).json()
    csv_resp = rec.call("GET", f"/exports/{x['id']}/download")
    csv_bytes = csv_resp.content
    imp = rec.call("POST", "/exports/import", files={"file": ("登记表.csv", csv_bytes, "text/csv")}).json()
    text = csv_bytes.decode("utf-8-sig")
    lines = text.splitlines()
    header = lines[0].split(",")
    reg_idx = header.index("登记人")
    broken_lines = [lines[0]]
    for ln in lines[1:]:
        cells = ln.split(",")
        if w["sha256"] in ln and len(cells) > reg_idx:
            cells[reg_idx] = ""
        broken_lines.append(",".join(cells))
    broken = ("\ufeff" + "\r\n".join(broken_lines) + "\r\n").encode("utf-8")
    imp_bad = rec.call("POST", "/exports/import", files={"file": ("登记表-漏填.csv", broken, "text/csv")}).json()
    row = next((r for r in imp["rows"] if r["sha256"] == w["sha256"]), None)
    checks = {
        "exportRows": x["rowCount"], "exportSha256": x["sha256"], "bom": csv_bytes.startswith(b"\xef\xbb\xbf"),
        "chineseIntact": record["creator"] in text and "自有素材" in text and "登记不代表权属认定" in text,
        "reimportMatched": imp["matched"], "reimportProblems": imp["problems"], "hashRowFound": row is not None,
        "missingFieldLocated": [p for p in imp_bad["problems"] if p["column"] == "登记人"],
        "contactMasked": "qa@example.com" not in text,
    }
    ok = checks["bom"] and checks["chineseIntact"] and checks["hashRowFound"] and bool(checks["missingFieldLocated"]) and checks["contactMasked"]
    return {"result": {"checks": checks, "exportId": x["id"]}, "verdict": "pass" if ok else "fail",
            "basis": "导出 CSV 重新导入后作品哈希对应、中文无乱码；删去登记人后能定位到行和列；联系方式脱敏；声明“登记不代表权属认定”随表导出",
            "artifacts": [{"kind": "export", "id": x["id"], "url": x["downloadUrl"], "filename": x["filename"]}]}


def run_case(rec: Recorder, case: dict) -> dict:
    cid = case["id"]
    n = int(cid.split("-")[1])
    if n <= 20:
        return run_blind_case(rec, case)
    if n == 21:
        return run_case_21(rec)
    if n == 22:
        return run_case_22(rec)
    if n == 23:
        return run_case_23(rec)
    return {"result": {}, "verdict": "untested", "basis": "无自动化执行器"}


def truncated_png() -> bytes:
    """Helper for tests: a PNG whose IDAT CRC is broken."""
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    idat = zlib.compress(b"\x00" + b"\xff\x00\x00" * 4)
    return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat)[:-3]


def blind_zip_names() -> list[str]:
    with zipfile.ZipFile(get_settings().fixtures_dir / "blind-20.zip") as z:
        return sorted(n for n in z.namelist() if n.lower().endswith(".png"))


def read_zip_images(data: bytes, limit: int) -> list[tuple[str, bytes]]:
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            if info.is_dir() or info.filename.startswith("__MACOSX") or info.filename.split("/")[-1].startswith("."):
                continue
            if info.file_size > limit:
                out.append((info.filename.split("/")[-1], b""))
                continue
            out.append((info.filename.split("/")[-1], z.read(info)))
    return out
