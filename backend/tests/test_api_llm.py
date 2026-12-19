"""SAIG endpoints against a fake gateway installed only for these tests (no network, no cost):
consent, default-off switch, eligibility, separate storage, error mapping, multi-turn assist,
masking of what is sent, and the separately reported SAIG blind score."""
from __future__ import annotations

import base64
import json
import time

import httpx
import pytest

from app.llm import service
from app.llm.client import SaigClient
from app.llm.config import LlmSettings
from testkit import assert_error, drain, labelled_png, make_session, plain_png

pytestmark = pytest.mark.api

KEY = "sk-fake-test-key-000000000000"
CONSENT = {"externalUpload": True, "cost": True}


class FakeSaig:
    def __init__(self):
        self.requests: list[dict] = []
        self.mode = "ok"
        self.vision_answer = {"hasVisibleLabel": True, "labels": [{"text": "AI生成", "location": "右下", "confidence": 0.93}],
                              "explanation": "右下角可见“AI生成”字样。"}
        self.assist_answer = {"summary": "本地 OCR 在右下角识别到“AI生成”，置信度偏低，需人工放大核对。该作品构成侵权。",
                              "points": ["放大右下角核对笔画"], "uncertainties": []}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host == "saig.invalid"
        body = json.loads(request.content) if request.content else {}
        self.requests.append({"path": request.url.path, "body": body})
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "text-m"}, {"id": "vision-m"}]}, headers={"x-request-id": "up-models"})
        if self.mode == "401":
            return httpx.Response(401, json={"error": "bad key"})
        if self.mode == "500":
            return httpx.Response(500, text="boom")
        msgs = body["messages"]
        is_vision = any(isinstance(m["content"], list) for m in msgs)
        if self.mode == "garbage":
            text = "我觉得有标识"
        elif is_vision:
            text = json.dumps(self.vision_answer, ensure_ascii=False)
        elif msgs[-1]["content"] == "只回复 SAIG OK":
            text = "SAIG OK"
        else:
            text = json.dumps(self.assist_answer, ensure_ascii=False)
        return httpx.Response(200, json={"model": body["model"], "choices": [{"message": {"content": text}}]},
                              headers={"x-request-id": f"up-{len(self.requests)}"})


@pytest.fixture
def fake():
    f = FakeSaig()
    service.set_client(SaigClient(LlmSettings(base_url="https://saig.invalid/v1", api_key=KEY, text_model="text-m", vision_model="vision-m",
                                              max_retries=1, max_repairs=1, rate_per_min=100), transport=httpx.MockTransport(f),
                                  sleep=lambda s: None))
    yield f
    service.set_client(None)


def _pending_work(api, seed=880):
    w = api.upload_ok("pending.png", labelled_png(seed=seed, text="AI生成", corner="右下"))["work"]
    drain()
    assert api.post("/reviews", json={"workId": w["id"], "decision": "uncertain", "reviewer": "QA"}).status_code == 201
    return api.work(w["id"])


# ------------------------------------------------------------------ status, ping, not configured

def test_not_configured_is_reported_and_refused(operator):
    service.set_client(None)
    st = operator.get("/llm/status").json()
    assert st["state"] == "not_configured" and st["label"] == "未配置" and st["keyConfigured"] is False
    ready = operator.get("/ready").json()["components"]
    assert ready["llm"]["state"] == "not_configured" and ready["externalServices"]["label"] == "未配置"
    assert_error(operator.post("/llm/ping", json={"consent": CONSENT}), 503, "LLM_NOT_CONFIGURED")


def test_status_probe_uses_unbilled_models_call_and_hides_key(operator, fake):
    st = operator.get("/llm/status?probe=true").json()
    assert st["state"] == "available" and st["label"] == "真实可用" and st["probe"]["textModelListed"] is True
    assert KEY not in json.dumps(st) and [r["path"] for r in fake.requests] == ["/v1/models"]


def test_ping_needs_consent_then_goes_through_backend(operator, fake, public):
    assert_error(public.post("/llm/ping", json={"consent": CONSENT}), 401, "UNAUTHENTICATED")
    assert_error(operator.post("/llm/ping", json={}), 403, "CONSENT_REQUIRED")
    assert fake.requests == []
    r = operator.post("/llm/ping", json={"consent": CONSENT})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True and body["reply"] == "SAIG OK" and body["upstreamRequestId"] and body["requestId"]
    assert fake.requests[0]["body"]["messages"] == [{"role": "user", "content": "只回复 SAIG OK"}]
    assert operator.get("/llm/status").json()["lastCall"]["status"] == "ok"


@pytest.mark.parametrize("mode,status,code", [("401", 502, "LLM_AUTH"), ("500", 502, "LLM_UPSTREAM")])
def test_upstream_errors_are_classified_and_logged(operator, fake, mode, status, code):
    fake.mode = mode
    err = assert_error(operator.post("/llm/ping", json={"consent": CONSENT}), status, code)
    assert err["requestId"] and err["details"]["attempts"] == (1 if mode == "401" else 2)
    assert operator.get("/llm/status").json()["state"] == "upstream_error"
    assert KEY not in json.dumps(err)


# ------------------------------------------------------------------ second opinion

def test_second_opinion_default_off_consent_and_eligibility(operator, fake):
    pending = _pending_work(operator)
    clean = operator.upload_ok("clean.png", plain_png(881, w=640, h=420))["work"]
    labelled = operator.upload_ok("labelled.png", labelled_png(seed=882, text="AI生成", corner="左上"))["work"]
    drain()
    assert operator.get("/settings/second-opinion").json()["enabled"] is False
    assert_error(operator.post("/second-opinions", json={"workId": pending["id"], "consent": CONSENT}), 409, "FEATURE_DISABLED")
    assert operator.put("/settings/second-opinion", json={"enabled": True}).json()["enabled"] is True
    assert_error(operator.post("/second-opinions", json={"workId": labelled["id"], "consent": CONSENT}), 409, "NOT_ELIGIBLE")
    assert_error(operator.post("/second-opinions", json={"workId": clean["id"], "consent": CONSENT}), 409, "NOT_ELIGIBLE")
    assert_error(operator.post("/second-opinions", json={"workId": pending["id"]}), 403, "CONSENT_REQUIRED")
    assert fake.requests == []   # nothing left the machine before consent

    r = operator.post("/second-opinions", json={"workId": pending["id"], "consent": CONSENT})
    assert r.status_code == 201, r.text
    op = r.json()
    assert op["status"] == "ok" and op["result"]["prediction"] == "visible" and op["result"]["topLocation"] == "右下"
    assert op["result"]["meta"]["source"].startswith("SAIG vision-m") and "不改变本地" in op["note"]
    sent = fake.requests[-1]["body"]
    assert sent["model"] == "vision-m"
    img = [p for p in sent["messages"][1]["content"] if p["type"] == "image_url"][0]["image_url"]["url"]
    sent_png = base64.b64decode(img.split(",", 1)[1])
    assert sent_png[:8] == b"\x89PNG\r\n\x1a\n"
    assert b"iTXt" not in sent_png and b"tEXt" not in sent_png and b"x:xmpmeta" not in sent_png  # pixels only
    assert "pending.png" not in json.dumps(sent, ensure_ascii=False)  # the file name is not sent
    # the local conclusion is untouched
    after = operator.work(pending["id"])
    assert after["explicitStatus"] == pending["explicitStatus"] == "review"
    listed = operator.get(f"/second-opinions?workId={pending['id']}").json()
    assert listed["counts"]["ok"] == 1 and listed["items"][0]["consent"]["externalUpload"] is True


def test_second_opinion_schema_failure_is_explicit(operator, fake):
    pending = _pending_work(operator, seed=883)
    operator.put("/settings/second-opinion", json={"enabled": True})
    fake.mode = "garbage"
    err = assert_error(operator.post("/second-opinions", json={"workId": pending["id"], "consent": CONSENT}), 502, "LLM_SCHEMA_INVALID")
    assert err["details"]["repairs"] == 1
    row = operator.get(f"/second-opinions?workId={pending['id']}").json()["items"][0]
    assert row["status"] == "failed" and row["errorCode"] == "LLM_SCHEMA_INVALID" and row["result"] is None


# ------------------------------------------------------------------ assist

def test_review_note_guarded_multi_turn_and_limit(operator, fake, monkeypatch):
    pending = _pending_work(operator, seed=884)
    assert_error(operator.post("/assist/review-note", json={"workId": pending["id"]}), 403, "CONSENT_REQUIRED")
    r = operator.post("/assist/review-note", json={"workId": pending["id"], "consent": CONSENT})
    assert r.status_code == 200, r.text
    note = r.json()
    assert "构成侵权" not in note["result"]["summary"] and note["guardDropped"][0]["reason"] == "legal_conclusion"
    assert "不是法律意见" in note["disclaimer"] and note["turn"] == 1
    first = fake.requests[-1]["body"]["messages"]
    assert first[0]["role"] == "system" and "不给出法律结论" in first[0]["content"] and "识别片段" in first[1]["content"]
    assert not any(isinstance(m["content"], list) for m in first)   # text only, no image
    # follow-up keeps the conversation
    r2 = operator.post("/assist/review-note", json={"workId": pending["id"], "threadId": note["threadId"], "question": "该看哪里？", "consent": CONSENT})
    assert r2.status_code == 200 and r2.json()["turn"] == 2
    msgs = fake.requests[-1]["body"]["messages"]
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"] and msgs[-1]["content"] == "该看哪里？"
    from app.routers import llm as llm_router
    monkeypatch.setattr(llm_router, "MAX_TURNS", 2)
    assert_error(operator.post("/assist/review-note", json={"workId": pending["id"], "threadId": note["threadId"], "question": "再问", "consent": CONSENT}), 409, "CONFLICT")
    th = operator.get(f"/assist/threads?workId={pending['id']}").json()["items"]
    assert len(th) == 1 and len(th[0]["results"]) == 2


def test_source_summary_sends_masked_fields_only(operator, fake):
    w = operator.upload_ok("src.png", plain_png(885))["work"]
    drain()
    assert_error(operator.post("/assist/source-summary", json={"workId": w["id"], "consent": CONSENT}), 409, "CONFLICT")
    src = {"workId": w["id"], "sourceCategory": "自有素材", "creationMethod": "人工创作", "licenseScope": "仅本单位使用",
           "rightsHolder": "张三丰", "registrant": "李四", "contact": "13800138000", "registeredOn": "2026-12-19", "note": "测试"}
    assert operator.post("/sources", json=src).status_code in (200, 201)
    r = operator.post("/assist/source-summary", json={"workId": w["id"], "consent": CONSENT})
    assert r.status_code == 200, r.text
    sent = json.dumps(fake.requests[-1]["body"], ensure_ascii=False)
    assert "13800138000" not in sent and "张三丰" not in sent and "李四" not in sent and "张**" in sent


def test_other_workspace_cannot_use_my_work(client, fake):
    a = make_session(client, "operator", "a")
    b = make_session(client, "operator", "b")
    w = _pending_work(a, seed=886)
    assert_error(b.post("/assist/review-note", json={"workId": w["id"], "consent": CONSENT}), 404, "NOT_FOUND")
    b.put("/settings/second-opinion", json={"enabled": True})
    assert_error(b.post("/second-opinions", json={"workId": w["id"], "consent": CONSENT}), 404, "NOT_FOUND")


# ------------------------------------------------------------------ blind: separate SAIG report

def _wait_opinions(api, batch_id, n, timeout=20):
    end = time.time() + timeout
    while time.time() < end:
        c = api.get(f"/second-opinions?batchId={batch_id}").json()["counts"]
        if c["ok"] + c["failed"] >= n:
            return c
        time.sleep(0.1)
    raise AssertionError(c)


def test_blind_saig_set_is_sealed_and_scored_separately(judge, fake):
    a = labelled_png(seed=887, text="AI生成", corner="右下")
    b = plain_png(888, w=640, h=420)
    imp = judge.post("/judge/blind/import", files=[("files", ("A.png", a, "image/png")), ("files", ("B.png", b, "image/png"))])
    batch = imp.json()
    drain()
    assert_error(judge.post(f"/judge/blind/{batch['id']}/second-opinions", json={"scope": "all", "consent": CONSENT}), 409, "FEATURE_DISABLED")
    judge.put("/settings/second-opinion", json={"enabled": True})
    assert_error(judge.post(f"/judge/blind/{batch['id']}/second-opinions", json={"scope": "all"}), 403, "CONSENT_REQUIRED")
    fake.vision_answer = {"hasVisibleLabel": True, "labels": [{"text": "AI生成", "location": "右下", "confidence": 0.9}], "explanation": "可见"}
    dry = judge.post(f"/judge/blind/{batch['id']}/second-opinions", json={"scope": "all", "dryRun": True})
    assert dry.json()["wouldSend"] == 2 and fake.requests == []   # the cost preview sends nothing
    q = judge.post(f"/judge/blind/{batch['id']}/second-opinions", json={"scope": "all", "consent": CONSENT})
    assert q.status_code == 202 and q.json()["queued"] == 2 and q.json()["paidCalls"] == 2
    assert _wait_opinions(judge, batch["id"], 2)["ok"] == 2
    seal = judge.post(f"/judge/blind/{batch['id']}/seal").json()
    items = {i["uploadName"]: i for i in seal["payload"]["items"]}
    assert seal["payload"]["saigRequested"] is True
    assert items["A.png"]["machine"]["prediction"] == "visible" and items["B.png"]["machine"]["prediction"] == "absent"
    assert items["A.png"]["saig"]["prediction"] == "visible" and items["B.png"]["saig"]["prediction"] == "visible"
    import hashlib
    key = ("id,visible,expectedLocation,sha256\n"
           f"A.png,1,右下,{hashlib.sha256(a).hexdigest()}\nB.png,0,,{hashlib.sha256(b).hexdigest()}\n").encode()
    rep = judge.post(f"/judge/seals/{seal['id']}/score", files={"answer": ("k.csv", key, "text/csv")}).json()["report"]
    assert rep["machine"]["counts"]["TP"] == 1 and rep["machine"]["counts"]["TN"] == 1 and rep["machine"]["correct"] == 2
    assert rep["saig"]["counts"]["FP"] == 1 and rep["saig"]["correct"] == 1 and rep["saig"]["denominator"] == 2
    assert "单独报告" in rep["saig"]["source"]


def test_blind_eligible_scope_counts_unrequested_as_pending(judge, fake):
    a = labelled_png(seed=889, text="AI生成", corner="左上")
    imp = judge.post("/judge/blind/import", files=[("files", ("A.png", a, "image/png"))]).json()
    drain()
    judge.put("/settings/second-opinion", json={"enabled": True})
    q = judge.post(f"/judge/blind/{imp['id']}/second-opinions", json={"scope": "eligible", "consent": CONSENT}).json()
    assert q["queued"] == 0   # nothing pending or low-confidence: nothing is uploaded
    seal = judge.post(f"/judge/blind/{imp['id']}/seal").json()
    assert "saigRequested" not in seal["payload"]   # no opinion exists -> no SAIG set at all
    assert fake.requests == []


def test_blind_batch_over_the_minute_budget_waits_instead_of_failing(judge, monkeypatch):
    f = FakeSaig()
    c = SaigClient(LlmSettings(base_url="https://saig.invalid/v1", api_key=KEY, text_model="text-m", vision_model="vision-m",
                               max_retries=0, max_repairs=0, rate_per_min=1), transport=httpx.MockTransport(f), sleep=lambda s: None)
    service.set_client(c)
    waits: list = []

    def fake_sleep(seconds):          # instead of waiting a real minute, open the client's window
        waits.append(seconds)
        c._window.clear()
    monkeypatch.setattr(service, "_sleep", fake_sleep)
    try:
        a, b = labelled_png(seed=891, text="AI生成", corner="右下"), plain_png(892, w=640, h=420)
        imp = judge.post("/judge/blind/import", files=[("files", ("A.png", a, "image/png")), ("files", ("B.png", b, "image/png"))]).json()
        drain()
        judge.put("/settings/second-opinion", json={"enabled": True})
        q = judge.post(f"/judge/blind/{imp['id']}/second-opinions", json={"scope": "all", "consent": CONSENT})
        assert q.status_code == 202 and q.json()["queued"] == 2
        counts = _wait_opinions(judge, imp["id"], 2)
        assert counts["ok"] == 2 and counts["failed"] == 0 and waits   # paced by the window, not failed
        items = judge.get(f"/second-opinions?batchId={imp['id']}").json()["items"]
        assert all(i["errorCode"] is None for i in items)
    finally:
        service.set_client(None)
