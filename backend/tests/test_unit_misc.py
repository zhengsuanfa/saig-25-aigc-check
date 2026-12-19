"""Small pure units: upload validation, rate limiter, redaction, storage path guard,
WCAG contrast, effective status, and the isolated scorer on synthetic data."""
from __future__ import annotations

import pytest

from app import storage
from app.auth import RateLimiter, hash_token
from app.common import effective_status, redact
from app.errors import ERROR_CODES, ApiError
from app.imaging import sniff_format, validate_image
from app.judge import scoring
from app.watermark import FORBIDDEN_WORDS, contrast_ratio

from testkit import corrupt_png, gif_bytes, jpeg_bytes, canvas, plain_png, webp_bytes

pytestmark = pytest.mark.unit


# ------------------------------------------------------------------ imaging

def test_sniff_by_magic_bytes_not_name():
    assert sniff_format(plain_png(1)) == "png"
    assert sniff_format(jpeg_bytes(canvas(40, 30, distractor=None))) == "jpeg"
    assert sniff_format(webp_bytes(1)) == "webp"
    assert sniff_format(gif_bytes()) is None
    assert sniff_format(b"hello") is None


@pytest.mark.parametrize("data,code", [
    (b"", "DECODE_FAILED"),
    (b"just some text pretending to be .png", "UNSUPPORTED_TYPE"),
    (gif_bytes(), "UNSUPPORTED_TYPE"),
    (corrupt_png(plain_png(2)), "DECODE_FAILED"),
    (b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "DECODE_FAILED"),
], ids=["empty", "text", "gif", "truncated-png", "png-signature-only"])
def test_validate_image_errors(data, code):
    with pytest.raises(ApiError) as ei:
        validate_image(data)
    assert ei.value.code == code
    assert ei.value.status == ERROR_CODES[code][0]


def test_validate_image_size_and_pixel_limits(settings, monkeypatch):
    data = plain_png(3)
    with pytest.raises(ApiError) as ei:
        validate_image(data, max_bytes=len(data) - 1)
    assert ei.value.code == "PAYLOAD_TOO_LARGE" and ei.value.status == 413
    monkeypatch.setattr(settings, "max_pixels", 1000)
    with pytest.raises(ApiError) as ei:
        validate_image(data)
    assert ei.value.code == "IMAGE_TOO_LARGE"


def test_validate_image_ok():
    info = validate_image(plain_png(4, w=321, h=123))
    assert (info.format, info.mime, info.width, info.height) == ("png", "image/png", 321, 123)


def test_truncated_jpeg_is_decode_failed():
    jpg = jpeg_bytes(canvas(200, 140, distractor=None))
    with pytest.raises(ApiError) as ei:
        validate_image(jpg[: len(jpg) // 2])
    assert ei.value.code == "DECODE_FAILED"


# ------------------------------------------------------------------ auth / common / storage

def test_rate_limiter_window_and_reset():
    rl = RateLimiter()
    for _ in range(3):
        rl.check("b", "c", 3)
    with pytest.raises(ApiError) as ei:
        rl.check("b", "c", 3)
    assert ei.value.code == "RATE_LIMITED" and ei.value.details["retryAfterSeconds"] >= 1
    rl.check("b", "other-client", 3)  # keyed per client
    rl.reset()
    rl.check("b", "c", 3)


def test_token_hash_is_sha256_hex():
    assert len(hash_token("x")) == 64 and hash_token("x") != hash_token("y")


def test_redact_masks_secrets_recursively():
    out = redact({"token": "t", "a": [{"Authorization": "Bearer x", "contact": "1", "ok": 1}]})
    assert out == {"token": "***", "a": [{"Authorization": "***", "contact": "***", "ok": 1}]}


def test_storage_refuses_path_escape():
    with pytest.raises(ValueError):
        storage.absolute("../../etc/passwd")
    with pytest.raises(ValueError):
        storage.ws_dir("../x")


def test_effective_status_precedence():
    det = {"status": "detected", "created_at": "2025-01-01T00:00:01.000Z"}
    rev = {"decision": "absent", "created_at": "2025-01-01T00:00:02.000Z"}
    newer_job = {"status": "queued", "created_at": "2025-01-01T00:00:03.000Z"}
    failed_job = {"status": "failed", "created_at": "2025-01-01T00:00:03.000Z"}
    assert effective_status(None, None, None) == "queued"
    assert effective_status(det, None, None) == "detected"
    assert effective_status(det, rev, None) == "confirmed_absent"
    assert effective_status(det, None, newer_job) == "queued"
    assert effective_status(None, None, failed_job) == "failed"
    assert effective_status(det, {"decision": "uncertain", "created_at": rev["created_at"]}, None) == "review"


# ------------------------------------------------------------------ watermark rules

def test_contrast_ratio():
    assert contrast_ratio((0, 0, 0), (255, 255, 255)) == 21.0
    assert contrast_ratio((120, 120, 120), (120, 120, 120)) == 1.0


def test_forbidden_endorsement_words_listed():
    for w in ("备案", "认证", "官方"):
        assert w in FORBIDDEN_WORDS


# ------------------------------------------------------------------ isolated scorer (synthetic predictions + key)

def _item(sha: str, machine: str, human: str | None = None, loc: str | None = None) -> dict:
    return {"uploadName": sha[:4] + ".png", "sha256": sha,
            "machine": {"prediction": machine, "location": loc}, "human": {"prediction": human or machine, "location": loc}}


def test_scorer_counts_pending_and_failed_in_denominator():
    key = ("\ufeffid,visible,expectedLocation,sha256\n"
           f"a.png,1,右下,{'a' * 64}\nb.png,0,,{'b' * 64}\nc.png,1,左上,{'c' * 64}\n"
           f"d.png,0,,{'d' * 64}\ne.png,1,右上,{'e' * 64}\nf.png,0,,{'f' * 64}\n").encode("utf-8")
    answers = scoring.parse_answer_key(key)
    sealed = [
        _item("a" * 64, "visible", loc="右下"),          # TP, location ok
        _item("b" * 64, "visible", human="absent"),      # FP (machine) -> TN (human)
        _item("c" * 64, "absent"),                       # FN
        _item("d" * 64, "pending"),                      # pending
        _item("e" * 64, "visible", loc="左下"),          # TP, wrong location
        # f is missing from the seal -> failed
        _item("9" * 64, "absent"),                       # not in key -> unmatched
    ]
    m = scoring.score(sealed, answers, "machine")
    assert m["denominator"] == 6
    assert m["counts"] == {"TP": 2, "TN": 0, "FP": 1, "FN": 1, "pending": 1, "failed": 1}
    assert sum(m["counts"].values()) == m["denominator"]
    assert m["correct"] == 2 and m["accuracy"] == round(2 / 6, 4)
    assert (m["locationChecked"], m["locationCorrect"]) == (2, 1)
    assert m["strictCorrect"] == 1
    assert m["unmatchedPredictions"] == ["9999.png"]
    assert m["positives"] == 3 and m["negatives"] == 3
    assert m["threshold"]["meetsBrief"] is False
    h = scoring.score(sealed, answers, "human")
    assert h["counts"]["FP"] == 0 and h["counts"]["TN"] == 1 and h["correct"] == 3


@pytest.mark.parametrize("bad", [
    b"id,visible,expectedLocation,sha256\nx.png,maybe,,%s\n" % (b"a" * 64),
    b"id,visible,expectedLocation,sha256\nx.png,1,,short\n",
])
def test_answer_key_parser_rejects_bad_rows(bad):
    with pytest.raises(ValueError):
        scoring.parse_answer_key(bad)
