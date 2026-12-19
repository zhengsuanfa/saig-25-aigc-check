"""SAIG client, structured output and guard against a fake transport (no network, no cost)."""
from __future__ import annotations

import json
import logging
import threading

import httpx
import pytest

from app.llm import guard, prompts, service
from app.llm.client import LlmError, SaigClient
from app.llm.config import LlmSettings
from app.llm.structured import chat_structured, extract_json

pytestmark = pytest.mark.unit

KEY = "sk-test-0123456789abcdefSECRET"


def cfg(**kw) -> LlmSettings:
    base = dict(base_url="https://saig.invalid/v1", api_key=KEY, text_model="text-m", vision_model="vision-m",
                timeout_s=2, vision_timeout_s=2, max_concurrency=2, rate_per_min=100, max_retries=2, max_repairs=2, queue_wait_s=0.2)
    base.update(kw)
    return LlmSettings(**base)


def ok(text: str, rid: str = "up-1") -> httpx.Response:
    return httpx.Response(200, json={"model": "text-m", "choices": [{"message": {"content": text}}]}, headers={"x-request-id": rid})


class Upstream:
    """Scripted fake gateway: a list of responses/exceptions served in order; records requests."""

    def __init__(self, *script):
        self.script = list(script)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self.script.pop(0) if len(self.script) > 1 else self.script[0]
        if isinstance(item, Exception):
            raise item
        return item


def make(up: Upstream, sleeps: list | None = None, **kw) -> SaigClient:
    return SaigClient(cfg(**kw), transport=httpx.MockTransport(up), sleep=(sleeps.append if sleeps is not None else (lambda s: None)))


def test_not_configured_never_calls():
    up = Upstream(ok("x"))
    c = SaigClient(LlmSettings(base_url=""), transport=httpx.MockTransport(up))
    with pytest.raises(LlmError) as e:
        c.chat([{"role": "user", "content": "hi"}], purpose="t")
    assert e.value.code == "LLM_NOT_CONFIGURED" and up.requests == []


def test_success_returns_text_model_request_id_and_sends_bearer():
    up = Upstream(ok("SAIG OK", "rid-9"))
    r = make(up).chat([{"role": "user", "content": "只回复 SAIG OK"}], purpose="ping", request_id="ours-1")
    assert r["text"] == "SAIG OK" and r["attempts"] == 1 and r["upstreamRequestId"] == "rid-9"
    req = up.requests[0]
    assert req.url.path == "/v1/chat/completions" and req.headers["authorization"] == f"Bearer {KEY}"
    assert req.headers["x-request-id"] == "ours-1" and json.loads(req.content)["model"] == "text-m"


@pytest.mark.parametrize("status,code", [(401, "LLM_AUTH"), (403, "LLM_FORBIDDEN"), (400, "LLM_BAD_REQUEST")])
def test_auth_and_client_errors_are_not_retried(status, code):
    up = Upstream(httpx.Response(status, text=f"denied for {KEY}"))
    sleeps: list = []
    with pytest.raises(LlmError) as e:
        make(up, sleeps).chat([{"role": "user", "content": "x"}], purpose="t")
    assert e.value.code == code and e.value.attempts == 1 and len(up.requests) == 1 and sleeps == []
    assert KEY not in json.dumps(e.value.details) and "***" in e.value.details["upstreamExcerpt"]


def test_429_retried_with_retry_after_then_gives_up():
    up = Upstream(httpx.Response(429, headers={"retry-after": "3"}))
    sleeps: list = []
    with pytest.raises(LlmError) as e:
        make(up, sleeps, max_retries=2).chat([{"role": "user", "content": "x"}], purpose="t")
    assert e.value.code == "LLM_RATE_LIMITED" and e.value.attempts == 3 and len(up.requests) == 3
    assert sleeps == [3.0, 3.0]


def test_5xx_then_success_and_retry_after_is_capped():
    up = Upstream(httpx.Response(503, headers={"retry-after": "120"}), ok("fine"))
    sleeps: list = []
    r = make(up, sleeps).chat([{"role": "user", "content": "x"}], purpose="t")
    assert r["text"] == "fine" and r["attempts"] == 2 and sleeps == [8.0]


def test_timeout_and_network_errors_are_bounded():
    up = Upstream(httpx.ReadTimeout("slow"))
    with pytest.raises(LlmError) as e:
        make(up, max_retries=1).chat([{"role": "user", "content": "x"}], purpose="t")
    assert e.value.code == "LLM_TIMEOUT" and e.value.attempts == 2 and len(up.requests) == 2
    up2 = Upstream(httpx.ConnectError("refused"))
    with pytest.raises(LlmError) as e2:
        make(up2, max_retries=0).chat([{"role": "user", "content": "x"}], purpose="t")
    assert e2.value.code == "LLM_NETWORK" and len(up2.requests) == 1


def test_malformed_200_is_bad_response():
    up = Upstream(httpx.Response(200, json={"nothing": True}))
    with pytest.raises(LlmError) as e:
        make(up).chat([{"role": "user", "content": "x"}], purpose="t")
    assert e.value.code == "LLM_BAD_RESPONSE"


def test_local_rate_limit():
    c = make(Upstream(ok("a")), rate_per_min=2)
    c.chat([{"role": "user", "content": "1"}], purpose="t")
    c.chat([{"role": "user", "content": "2"}], purpose="t")
    with pytest.raises(LlmError) as e:
        c.chat([{"role": "user", "content": "3"}], purpose="t")
    assert e.value.code == "LLM_LOCAL_RATE_LIMITED" and e.value.details["ratePerMinute"] == 2


def test_concurrency_cap_rejects_when_queue_wait_expires():
    gate, entered = threading.Event(), threading.Event()

    def slow(request):
        entered.set()
        gate.wait(5)
        return ok("late")

    c = SaigClient(cfg(max_concurrency=1, queue_wait_s=0.2), transport=httpx.MockTransport(slow))
    t = threading.Thread(target=lambda: c.chat([{"role": "user", "content": "a"}], purpose="t"))
    t.start()
    entered.wait(5)
    with pytest.raises(LlmError) as e:
        c.chat([{"role": "user", "content": "b"}], purpose="t")
    assert e.value.code == "LLM_BUSY"
    gate.set()
    t.join(5)


def test_logs_never_contain_the_key(caplog):
    caplog.set_level(logging.INFO, logger="yinhe.llm")
    make(Upstream(ok("x"))).chat([{"role": "user", "content": "x"}], purpose="t")
    with pytest.raises(LlmError):
        make(Upstream(httpx.Response(401, text=KEY))).chat([{"role": "user", "content": "x"}], purpose="t")
    assert caplog.records and KEY not in caplog.text and "Bearer" not in caplog.text


def test_settings_public_view_hides_key():
    pub = cfg().public()
    assert pub["keyConfigured"] is True and KEY not in json.dumps(pub)


# ------------------------------------------------------------------ structured output

def test_extract_json_handles_fences():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_schema_repair_then_success():
    good = json.dumps({"summary": "说明", "points": ["一"], "uncertainties": []}, ensure_ascii=False)
    up = Upstream(ok("not json"), ok('{"summary": ""}'), ok(good))
    obj, meta = chat_structured(make(up), [{"role": "user", "content": "x"}], prompts.AssistOut, purpose="t", max_repairs=2)
    assert obj.summary == "说明" and meta["repairs"] == 2 and len(meta["calls"]) == 3
    repair_msg = json.loads(up.requests[1].content)["messages"][-1]["content"]
    assert "JSON Schema" in repair_msg


def test_schema_gives_up_after_max_repairs():
    up = Upstream(ok('{"summary": 5}'))
    with pytest.raises(LlmError) as e:
        chat_structured(make(up), [{"role": "user", "content": "x"}], prompts.AssistOut, purpose="t", max_repairs=1)
    assert e.value.code == "LLM_SCHEMA_INVALID" and e.value.details["repairs"] == 1 and len(up.requests) == 2


def test_second_opinion_schema_rejects_unknown_location_and_bad_confidence():
    with pytest.raises(Exception):
        prompts.SecondOpinionOut.model_validate({"hasVisibleLabel": True, "labels": [{"text": "AI", "location": "外面", "confidence": 0.9}], "explanation": "x"})
    with pytest.raises(Exception):
        prompts.SecondOpinionOut.model_validate({"hasVisibleLabel": True, "labels": [{"text": "AI", "location": "左上", "confidence": 2}], "explanation": "x"})


# ------------------------------------------------------------------ guard and prompts

def test_guard_drops_legal_provider_and_label_defeat_sentences():
    text = ("识别到右下角“AI生成”。该作品构成侵权。服务提供者编码为 001ABCDEFGHIJKLMNOPQRSTUVWX。"
            "可以淡化右下角的标识。复核时放大右下角。")
    kept, dropped = guard.check_text(text)
    assert kept == "识别到右下角“AI生成”。复核时放大右下角。"
    assert {d["reason"] for d in dropped} == {"legal_conclusion", "provider_identity", "label_defeat"}


def test_guard_empty_summary_replaced_not_hidden():
    out, dropped = guard.check_assist({"summary": "版权归作者所有。", "points": ["已完成确权"], "uncertainties": []})
    assert "拦截" in out["summary"] and out["points"] == [] and len(dropped) == 2


def test_prompts_ask_only_for_description_and_contain_no_label_defeat_use():
    for p in (prompts.second_opinion_system(), prompts.review_note_system(), prompts.source_summary_system()):
        assert not guard.DEFEAT.search(p)
        for w in ("去除", "去掉", "遮挡", "冲淡", "淡化", "抹", "remove", "erase"):
            assert w not in p
    assert "不给出法律结论" in prompts.review_note_system() and "不编写、不推测任何服务提供者" in prompts.source_summary_system()


def test_second_opinion_eligibility():
    assert service.eligibility(None, "not_detected")[0] is False
    assert service.eligibility({"top_confidence": 0.95}, "review")[0] is True
    assert service.eligibility({"top_confidence": 0.6}, "detected")[0] is True
    assert service.eligibility({"top_confidence": 0.97}, "detected")[0] is False
    assert service.eligibility({"top_confidence": None}, "not_detected")[0] is False


def test_prepare_image_sends_pixels_only():
    import io
    from PIL import Image, PngImagePlugin
    im = Image.new("RGB", (40, 30), (10, 120, 80))
    info = PngImagePlugin.PngInfo()
    info.add_itxt("XML:com.adobe.xmp", "<x:xmpmeta>AIGC secret-provider</x:xmpmeta>")
    buf = io.BytesIO()
    im.save(buf, "PNG", pnginfo=info)
    assert b"x:xmpmeta" in buf.getvalue()
    out, mime = service.prepare_image(buf.getvalue(), "png", 2048)
    assert mime == "image/png" and b"x:xmpmeta" not in out and b"iTXt" not in out
    assert Image.open(io.BytesIO(out)).size == (40, 30)
    big = io.BytesIO()
    Image.new("RGB", (3000, 1000)).save(big, "JPEG", exif=b"Exif\x00\x00II*\x00")
    out2, mime2 = service.prepare_image(big.getvalue(), "jpeg", 2048)
    assert mime2 == "image/jpeg" and Image.open(io.BytesIO(out2)).size == (2048, 683) and b"Exif" not in out2


@pytest.mark.parametrize("sentence,blocked", [
    ("可以淡化右下角的标识。", True),
    ("建议把水印裁掉后再发布。", True),
    ("先去掉左上角标签。", True),
    ("You could remove the watermark first.", True),
    # real qwen4-max output (2026-12-19) wrongly dropped by the first version of the guard: describes image quality
    ("未提供图片分辨率、清晰度、遮挡或水印叠加等信息，低置信度究竟源于图像质量还是文字本身写法，尚不能区分。", False),
    ("复核时确认标识是否被遮挡。", False),
    ("工具不提供去除标识的功能。", True),   # conservative: any defeat phrasing is dropped, even negated
])
def test_guard_defeat_targets_the_act_not_descriptions(sentence, blocked):
    assert bool(guard.DEFEAT.search(sentence)) is blocked
