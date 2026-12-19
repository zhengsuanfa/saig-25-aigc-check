"""Small pure units: upload validation, rate limiter, redaction, storage path guard,
WCAG contrast, effective status, and the isolated scorer on synthetic data."""
from __future__ import annotations

import pytest

from app import storage
from app.auth import RateLimiter, hash_token
from app.common import effective_status, redact
from app.errors import ERROR_CODES, ApiError
from app.imaging import PIL_FORMATS, open_image, sniff_format, validate_image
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


def test_only_png_jpeg_webp_decoders_are_reachable():
    """Pillow advisories in other format plugins (PSD, TIFF, PDF, GIF, BMP, JPEG 2000 …) cannot be reached:
    every decode of uploaded or stored bytes goes through the allowlist, independent of magic-byte sniffing."""
    import io
    from PIL import Image, UnidentifiedImageError
    assert PIL_FORMATS == ("PNG", "JPEG", "WEBP")
    for data, fmt in ((plain_png(5), "PNG"), (jpeg_bytes(canvas(40, 30, distractor=None)), "JPEG"), (webp_bytes(5), "WEBP")):
        with open_image(data) as im:
            assert im.format == fmt
    for fmt in ("GIF", "BMP", "TIFF", "TGA"):
        buf = io.BytesIO()
        Image.new("RGB", (16, 16), (200, 30, 30)).save(buf, fmt)
        assert Image.open(io.BytesIO(buf.getvalue())).format == fmt  # unrestricted Pillow would decode it
        with pytest.raises(UnidentifiedImageError):
            open_image(buf.getvalue())
    # the app modules decode only through open_image
    import pathlib, re
    app = pathlib.Path(__file__).resolve().parents[1] / "app"
    offenders = [str(f.relative_to(app)) for f in app.rglob("*.py")
                 if f.name != "imaging.py" and re.search(r"Image\.open\(", f.read_text(encoding="utf-8"))]
    assert offenders == []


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


@pytest.mark.parametrize("written,canonical", [
    # centre, as a teacher may write it by hand
    ("居中", "中央"), ("中间", "中央"), ("正中", "中央"), ("中心", "中央"), ("正中间", "中央"), ("画面中央", "中央"),
    ("center", "中央"), ("Centre", "中央"), ("middle", "中央"), ("Middle Center", "中央"), ("C", "中央"),
    # corners
    ("左上角", "左上"), ("左上方", "左上"), ("上左", "左上"), ("top-left", "左上"), ("Top Left", "左上"),
    ("upper_left", "左上"), ("TL", "左上"), ("left top corner", "左上"),
    ("右上角", "右上"), ("top-right", "右上"), ("右下角", "右下"), ("bottom right", "右下"), ("BR", "右下"),
    ("左下角", "左下"), ("Bottom-Left", "左下"), ("lower left", "左下"),
    # edges
    ("顶部居中", "上中"), ("中上", "上中"), ("top center", "上中"), ("底部居中", "下中"), ("bottom-middle", "下中"),
    ("左侧居中", "左中"), ("middle-left", "左中"), ("右侧", "右中"),
    # already canonical, padded
    ("  右下 ", "右下"), ("中央", "中央"),
])
def test_scorer_normalizes_hand_written_locations(written, canonical):
    assert scoring.normalize_location(written) == canonical
    assert canonical in scoring.CANONICAL_LOCATIONS


@pytest.mark.parametrize("unreadable", ["左右", "top bottom", "nowhere", "随便", "左上/右下"])
def test_scorer_keeps_unreadable_locations_unmatched(unreadable):
    # no guessing: an unreadable or contradictory location only equals itself, never a canonical name
    assert scoring.normalize_location(unreadable) == unreadable.strip()
    assert not any(scoring.locations_match(c, unreadable) for c in scoring.CANONICAL_LOCATIONS)


def test_scorer_location_synonyms_count_as_match_but_wrong_place_does_not():
    key = ("id,visible,expectedLocation,sha256\n"
           f"a.png,1,居中,{'a' * 64}\nb.png,1,左上角,{'b' * 64}\nc.png,1,top-right,{'c' * 64}\nd.png,1,中心,{'d' * 64}\n").encode("utf-8")
    sealed = [_item("a" * 64, "visible", loc="中央"), _item("b" * 64, "visible", loc="左上"),
              _item("c" * 64, "visible", loc="右上"), _item("d" * 64, "visible", loc="右下")]
    m = scoring.score(sealed, scoring.parse_answer_key(key), "machine")
    assert (m["locationChecked"], m["locationCorrect"]) == (4, 3)
    assert [r["locationMatch"] for r in m["rows"]] == [True, True, True, False]
    assert [r["truthLocationNormalized"] for r in m["rows"]] == ["中央", "左上", "右上", "中央"]
    assert [r["truthLocation"] for r in m["rows"]] == ["居中", "左上角", "top-right", "中心"]   # raw answer kept as written
    assert m["strictCorrect"] == 3 and m["counts"]["TP"] == 4
    assert scoring.locations_match(None, "") is False and scoring.locations_match(None, None) is False


@pytest.mark.parametrize("bad", [
    b"id,visible,expectedLocation,sha256\nx.png,maybe,,%s\n" % (b"a" * 64),
    b"id,visible,expectedLocation,sha256\nx.png,1,,short\n",
])
def test_answer_key_parser_rejects_bad_rows(bad):
    with pytest.raises(ValueError):
        scoring.parse_answer_key(bad)
