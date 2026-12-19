"""The 20-image blind test, end to end through the judge API:

    download blind-20.zip -> import -> seal refused while jobs pending -> real worker
    drains (local OCR) -> answer key still refused -> seal (predictions + original
    hashes) -> reviews refused -> answer key now downloadable -> isolated scoring.

The scenario runs once (module fixture) and records every response; the api-marked
tests check the contract at each step, and the single integration-marked test
checks the report and the accuracy. Nothing here special-cases any image.
"""
from __future__ import annotations

import hashlib
import io
import zipfile

import pytest

from testkit import FIXTURES, drain, make_session

ANSWER = FIXTURES / "answer-key.csv"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


@pytest.fixture(scope="module")
def blind(client):
    j = make_session(client, "judge", "盲测评委")
    rec: dict = {"api": j}
    zip_bytes = j.get("/judge/fixtures/blind-20.zip").content
    rec["zip_sha"] = sha(zip_bytes)
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        rec["zip_images"] = {n.split("/")[-1]: z.read(n) for n in z.namelist() if n.lower().endswith(".png")}
    rec["answer_before_import"] = j.get("/judge/fixtures/answer-key.csv")
    imp = j.post("/judge/blind/import", files=[("files", ("blind-20.zip", zip_bytes, "application/zip"))], data={"name": "盲测 20"})
    rec["import"] = imp
    batch = imp.json()
    rec["seal_pending"] = j.post(f"/judge/blind/{batch['id']}/seal")
    rec["drained"] = drain()
    rec["batch_after_drain"] = j.get(f"/batches/{batch['id']}")
    rec["answer_before_seal"] = j.get("/judge/fixtures/answer-key.csv")
    rec["seal"] = j.post(f"/judge/blind/{batch['id']}/seal")
    seal = rec["seal"].json()
    some_work = batch["items"][0]["workId"]
    rec["review_after_seal"] = j.post("/reviews", json={"workId": some_work, "decision": "present", "detectionId": None,
                                                        "bbox": {"x": 0.0, "y": 0.0, "w": 0.1, "h": 0.1}, "reviewer": "评委"})
    rec["answer_after_seal"] = j.get("/judge/fixtures/answer-key.csv")
    rec["seal_again"] = j.post(f"/judge/blind/{batch['id']}/seal")
    rec["score"] = j.post(f"/judge/seals/{seal['id']}/score")
    rec["batch"] = batch
    return rec


# ------------------------------------------------------------------ contract at each step (api)

@pytest.mark.api
def test_import_creates_20_works_from_the_zip(blind):
    imp = blind["import"]
    assert imp.status_code == 201, imp.text
    b = imp.json()
    assert b["kind"] == "blind" and b["name"] == "盲测 20"
    assert len(b["items"]) == 20 and all(i["outcome"] == "created" for i in b["items"])
    assert sorted(i["uploadName"] for i in b["items"]) == sorted(blind["zip_images"])
    assert b["jobs"]["total"] == 20 and b["jobs"]["queued"] == 20


@pytest.mark.api
def test_answer_key_refused_until_sealed(blind):
    for key in ("answer_before_import", "answer_before_seal"):
        r = blind[key]
        assert r.status_code == 409 and r.json()["error"]["code"] == "NOT_SEALED", (key, r.text)


@pytest.mark.api
def test_seal_refused_while_jobs_pending(blind):
    r = blind["seal_pending"]
    assert r.status_code == 409 and r.json()["error"]["code"] == "JOBS_PENDING"
    assert r.json()["error"]["details"]["pending"] == 20


@pytest.mark.api
def test_worker_finished_every_image(blind):
    assert blind["drained"] == 20
    b = blind["batch_after_drain"].json()
    assert b["progress"] == {"done": 20, "total": 20, "finished": True}
    assert b["jobs"]["succeeded"] == 20 and b["jobs"]["failed"] == 0


@pytest.mark.api
def test_seal_freezes_predictions_and_original_hashes(blind):
    r = blind["seal"]
    assert r.status_code == 201, r.text
    s = r.json()
    payload = s["payload"]
    assert len(s["payloadSha256"]) == 64 and payload["batchId"] == blind["batch"]["id"]
    assert "rapidocr" in payload["engine"]
    assert len(payload["items"]) == 20
    for it in payload["items"]:
        assert it["sha256"] == it["storedSha256"] == sha(blind["zip_images"][it["uploadName"]])
        assert it["machine"]["prediction"] in ("visible", "absent", "pending", "failed")
        assert it["human"]["prediction"] in ("visible", "absent", "pending", "failed")
        # the seal holds predictions only: no truth fields can have leaked in
        leaked = {"visible", "truth", "truthVisible", "truthLocation", "expectedLocation", "answer", "verdict", "correct"}
        assert not (leaked & (set(it) | set(it["machine"]) | set(it["human"]))), it
    assert blind["seal_again"].status_code == 409 and blind["seal_again"].json()["error"]["code"] == "ALREADY_SEALED"
    seals = blind["api"].get("/judge/seals").json()["items"]
    assert [x["id"] for x in seals] == [s["id"]]


@pytest.mark.api
def test_reviews_refused_after_seal(blind):
    r = blind["review_after_seal"]
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_SEALED"


@pytest.mark.api
def test_answer_key_downloadable_after_seal(blind):
    r = blind["answer_after_seal"]
    assert r.status_code == 200
    assert r.content == ANSWER.read_bytes() and r.headers["x-content-sha256"] == sha(r.content)


# ------------------------------------------------------------------ the accuracy measurement (integration)

@pytest.mark.integration
def test_blind20_report_and_accuracy(blind):
    r = blind["score"]
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["answerSource"] == "fixtures/answer-key.csv" and body["answerSha256"] == sha(ANSWER.read_bytes())
    rep = body["report"]
    assert rep["sealSha256"] == blind["seal"].json()["payloadSha256"]
    assert rep["rejectedAtImport"] == []
    assert "待复核与失败均计入分母" in rep["note"]
    for which in ("machine", "human"):
        m = rep[which]
        assert m["which"] == which and m["denominator"] == 20
        assert set(m["counts"]) == {"TP", "TN", "FP", "FN", "pending", "failed"}
        assert sum(m["counts"].values()) == 20, m["counts"]
        assert m["correct"] == m["counts"]["TP"] + m["counts"]["TN"]
        assert m["accuracy"] == round(m["correct"] / 20, 4)
        assert m["positives"] + m["negatives"] == 20
        assert len(m["rows"]) == 20 and {row["sha256"] for row in m["rows"]} == {sha(b) for b in blind["zip_images"].values()}
        assert m["unmatchedPredictions"] == []
        assert m["locationChecked"] == m["counts"]["TP"] - sum(1 for row in m["rows"] if row["verdict"] == "TP" and not row["truthLocation"])
        assert m["threshold"]["meetsBrief"] == (m["correct"] >= 18)
    # no human review happened before the seal, so both reports must agree
    assert rep["machine"]["counts"] == rep["human"]["counts"]

    m = rep["machine"]
    wrong = [(row["uploadName"], row["verdict"], row["prediction"], row["predictedLocation"], row["truthLocation"])
             for row in m["rows"] if not row["correct"] or row["locationMatch"] is False]
    print(f"\n[blind-20] machine correct {m['correct']}/20 accuracy={m['accuracy']} counts={m['counts']} "
          f"location {m['locationCorrect']}/{m['locationChecked']} strict={m['strictCorrect']} not-correct-or-misplaced={wrong}")
    assert m["correct"] >= 18, f"brief floor is 18/20; got {m['correct']}/20: {wrong}"
