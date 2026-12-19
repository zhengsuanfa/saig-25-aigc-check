"""Source register, evidence attachments, CSV export download and re-import check."""
from __future__ import annotations

import csv
import hashlib
import io

import pytest

from testkit import assert_error, make_session, plain_png

pytestmark = pytest.mark.api

PDF = b"%PDF-1.4\n% pytest evidence (synthetic)\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def src_body(work_id: str, **over) -> dict:
    body = {"workId": work_id, "sourceCategory": "自有素材", "creationMethod": "人工创作", "licenseScope": "仅限本项目测试",
            "rightsHolder": "墨以文化", "registrant": "张三", "contact": "13812345678", "registeredOn": "2025-12-18",
            "note": "首次登记"}
    body.update(over)
    return body


@pytest.fixture(scope="module")
def reg(client):
    api = make_session(client, "operator", "register")
    w1 = api.upload_ok("海报-1.png", plain_png(401))["work"]
    w2 = api.upload_ok("海报-2.png", plain_png(402))["work"]
    w3 = api.upload_ok("未登记.png", plain_png(403))["work"]
    return {"api": api, "w1": w1, "w2": w2, "w3": w3}


def test_options_are_public(public):
    r = public.get("/sources/options")
    assert r.status_code == 200
    assert "自有素材" in r.json()["sourceCategories"] and "AI 生成" in r.json()["creationMethods"]


@pytest.mark.parametrize("patch", [{"sourceCategory": "网上下载"}, {"creationMethod": "随便"}, {"registeredOn": "2025/12/18"},
                                   {"registrant": ""}, {"licenseScope": ""}, {"workId": None}])
def test_source_validation(reg, patch):
    assert_error(reg["api"].post("/sources", json=src_body(reg["w1"]["id"], **patch)), 422, "VALIDATION_ERROR")


def test_upsert_is_one_record_per_work(reg):
    api, w1 = reg["api"], reg["w1"]
    r1 = api.post("/sources", json=src_body(w1["id"]))
    assert r1.status_code == 201, r1.text
    s1 = r1.json()
    assert s1["contactMasked"] == "138****5678" and "contact" not in s1
    assert s1["disclaimer"] == "登记不代表权属认定"
    r2 = api.post("/sources", json=src_body(w1["id"], licenseScope="扩大到展览使用", note="=HYPERLINK(\"http://evil\",\"x\")"))
    assert r2.status_code == 201
    s2 = r2.json()
    assert s2["id"] == s1["id"] and s2["licenseScope"] == "扩大到展览使用" and s2["updatedAt"] >= s1["updatedAt"]
    assert len(api.get(f"/sources?workId={w1['id']}").json()["items"]) == 1
    assert api.work(w1["id"])["source"]["id"] == s1["id"]


def test_evidence_upload_checks_real_bytes(reg):
    api, w1 = reg["api"], reg["w1"]
    sid = api.get(f"/sources?workId={w1['id']}").json()["items"][0]["id"]
    r = api.post(f"/sources/{sid}/evidence", files={"file": ("授权书.pdf", PDF, "application/pdf")})
    assert r.status_code == 201, r.text
    ev = r.json()["evidence"]
    assert len(ev) == 1 and ev[0]["filename"] == "授权书.pdf" and ev[0]["mime"] == "application/pdf" and ev[0]["sha256"] == sha(PDF)
    dl = api.get(ev[0]["downloadUrl"].replace("/api/v1", ""))
    assert dl.content == PDF and dl.headers["x-content-sha256"] == sha(PDF)
    assert_error(api.post(f"/sources/{sid}/evidence", files={"file": ("fake.pdf", b"MZ\x90\x00 not a pdf", "application/pdf")}), 415, "UNSUPPORTED_TYPE")
    png = plain_png(404)
    r2 = api.post(f"/sources/{sid}/evidence", files={"file": ("截图.png", png, "image/png")})
    assert r2.status_code == 201 and len(r2.json()["evidence"]) == 2


def test_linked_copy_must_belong_to_the_work(reg):
    api = reg["api"]
    wc = api.post("/metadata/write-copy", json={"workId": reg["w1"]["id"], "Label": "1", "ContentProducer": "REG-TEST", "ProduceID": "R-1",
                                                "rightsConfirmed": True, "authorizationBasis": "pytest", "operator": "张三"})
    assert wc.status_code == 201, wc.text
    art = wc.json()["artifact"]
    assert_error(api.post("/sources", json=src_body(reg["w2"]["id"], linkedArtifactId=art["id"])), 422, "VALIDATION_ERROR")
    ok = api.post("/sources", json=src_body(reg["w1"]["id"], linkedArtifactId=art["id"], note="=HYPERLINK(\"http://evil\",\"x\")"))
    assert ok.status_code == 201 and ok.json()["linkedArtifact"]["sha256"] == art["sha256"]
    reg["artifact"] = art


def test_export_csv_download_and_reimport_round_trip(reg):
    api = reg["api"]
    assert api.post("/sources", json=src_body(reg["w2"]["id"], registrant="@李四", contact="lisi@example.com",
                                              sourceCategory="授权素材", creationMethod="AI 辅助生成")).status_code == 201
    x = api.post("/exports", json={"format": "csv"})
    assert x.status_code == 201, x.text
    exp = x.json()
    assert exp["rowCount"] == 3 and exp["filename"].startswith("登记表_") and exp["filename"].endswith(".csv")
    assert [u["code"] for u in exp["unregistered"]] == [reg["w3"]["code"]]

    dl = api.get(f"/exports/{exp['id']}/download")
    assert dl.status_code == 200 and dl.headers["content-type"].startswith("text/csv")
    data = dl.content
    assert sha(data) == exp["sha256"] == dl.headers["x-content-sha256"] and len(data) == exp["sizeBytes"]
    assert data.startswith(b"\xef\xbb\xbf")
    assert "filename*=UTF-8''" in dl.headers["content-disposition"]
    text = data.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    by_hash = {r["作品SHA256"]: r for r in rows}
    r1, r2, r3 = by_hash[reg["w1"]["sha256"]], by_hash[reg["w2"]["sha256"]], by_hash[reg["w3"]["sha256"]]
    assert r1["原文件名"] == "海报-1.png" and r1["来源类别"] == "自有素材" and r1["许可范围"] == "仅限本项目测试"
    assert r1["备注"].startswith("'=HYPERLINK")                  # formula neutralised
    assert r1["联系方式（脱敏）"] == "138****5678" and "13812345678" not in text
    assert r1["关联副本SHA256"] == reg["artifact"]["sha256"]
    assert r1["凭据附件（文件名:SHA256）"].startswith("授权书.pdf:" + sha(PDF))
    assert r2["登记人"] == "'@李四" and r2["联系方式（脱敏）"] == "l***@example.com" and "lisi@example.com" not in text
    assert r3["登记人"] == "" and r3["来源类别"] == ""
    assert all(r["声明"] == "登记不代表权属认定；检测不是法律意见；未检出不代表非 AI 生成" for r in rows)
    assert api.get("/exports").json()["items"][0]["id"] == exp["id"]

    # re-import the exported file: hashes match; the unregistered work is located by row and column
    imp = api.post("/exports/import", files={"file": ("登记表.csv", data, "text/csv")})
    assert imp.status_code == 200, imp.text
    res = imp.json()
    assert res["rowCount"] == 3 and res["matched"] == 3 and res["fileSha256"] == sha(data)
    row_of = {d["sha256"]: d["row"] for d in res["rows"]}
    missing = {(p["row"], p["column"]) for p in res["problems"]}
    assert (row_of[reg["w3"]["sha256"]], "登记人") in missing and (row_of[reg["w3"]["sha256"]], "来源类别") in missing
    assert not any(p["row"] in (row_of[reg["w1"]["sha256"]], row_of[reg["w2"]["sha256"]]) for p in res["problems"])
    assert next(d for d in res["rows"] if d["sha256"] == reg["w2"]["sha256"])["registrant"] == "@李四"   # guard removed on re-import

    # registered-only export re-imports clean
    only = api.post("/exports", json={"format": "csv", "onlyRegistered": True}).json()
    clean = api.get(f"/exports/{only['id']}/download").content
    res2 = api.post("/exports/import", files={"file": ("clean.csv", clean, "text/csv")}).json()
    assert res2["ok"] is True and res2["rowCount"] == 2 and res2["matched"] == 2 and res2["problems"] == []

    # blank out 登记人 of one row (proper CSV editing) -> located precisely
    rows_raw = list(csv.reader(io.StringIO(clean.decode("utf-8-sig"))))
    col = rows_raw[0].index("登记人")
    target = next(i for i, r in enumerate(rows_raw) if reg["w1"]["sha256"] in r)
    rows_raw[target][col] = ""
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\r\n").writerows(rows_raw)
    broken = ("\ufeff" + buf.getvalue()).encode("utf-8")
    res3 = api.post("/exports/import", files={"file": ("漏填.csv", broken, "text/csv")}).json()
    assert res3["ok"] is False
    assert {"row": target + 1, "column": "登记人", "problem": "必填项为空"} in res3["problems"]


def test_import_detects_foreign_hash_and_wrong_code(reg):
    api = reg["api"]
    only = api.post("/exports", json={"format": "csv", "onlyRegistered": True}).json()
    rows_raw = list(csv.reader(io.StringIO(api.get(f"/exports/{only['id']}/download").content.decode("utf-8-sig"))))
    hcol, ccol = rows_raw[0].index("作品SHA256"), rows_raw[0].index("作品编号")
    rows_raw[1][hcol] = "f" * 64
    rows_raw[2][ccol] = "J-99"
    buf = io.StringIO()
    csv.writer(buf).writerows(rows_raw)
    res = api.post("/exports/import", files={"file": ("x.csv", buf.getvalue().encode("utf-8"), "text/csv")}).json()
    cols = {(p["row"], p["column"]) for p in res["problems"]}
    assert (2, "作品SHA256") in cols and (3, "作品编号") in cols and res["matched"] == 0


def test_export_validation_and_import_garbage(reg):
    api = reg["api"]
    assert_error(api.post("/exports", json={"format": "xlsx"}), 422, "VALIDATION_ERROR")
    res = api.post("/exports/import", files={"file": ("x.csv", "作品编号".encode("gbk"), "text/csv")}).json()
    assert res["ok"] is False and res["problems"][0]["problem"] == "文件不是 UTF-8 编码"


def test_audit_trail_is_recorded_and_redacted(reg):
    from testkit import db

    api = reg["api"]
    conn = db()
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM audit WHERE workspace_id=? ORDER BY id", (api.workspace_id,))]
        everything = " ".join(str(v) for r in conn.execute("SELECT * FROM audit") for v in tuple(r))
    finally:
        conn.close()
    actions = {r["action"] for r in rows}
    assert {"session.create", "batch.upload", "source.upsert", "evidence.add", "metadata.write_copy", "export.create",
            "export.import_check"} <= actions
    assert all(r["request_id"] for r in rows if r["action"] != "session.create")
    assert "13812345678" not in everything and "lisi@example.com" not in everything
    assert api.token not in everything
