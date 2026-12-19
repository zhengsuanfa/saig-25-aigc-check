"""Real local OCR (RapidOCR) on images drawn at test time: one label per corner,
semi-transparent, small, low-contrast, no label, decoys. None of these images
is part of blind-20 or of the dev/holdout sets used while building the detector.
"""
from __future__ import annotations

import pytest

from app.detect.detector import detect_image
from app.imaging import open_rgb

from testkit import canvas, draw_label, jpeg_bytes, png_bytes

pytestmark = pytest.mark.integration


def _detect(im, fmt="png"):
    data = png_bytes(im) if fmt == "png" else jpeg_bytes(im, quality=88)
    return detect_image(open_rgb(data))


def _assert_detected_at(res, corner: str, drawn: dict, phrase: str | None = None):
    assert res.status == "detected", (res.status, res.reason, [(c["text"], c["kind"], c["ocr_conf"]) for c in res.candidates])
    assert res.location == corner
    strong = [c for c in res.candidates if c["kind"] == "strong"]
    assert strong
    top = strong[0]
    b = top["bbox"]
    assert all(0.0 <= b[k] <= 1.0 for k in ("x", "y", "w", "h")) and b["w"] > 0 and b["h"] > 0
    cx, cy = b["x"] + b["w"] / 2, b["y"] + b["h"] / 2
    tol = 0.02
    assert drawn["x"] - tol <= cx <= drawn["x"] + drawn["w"] + tol, (b, drawn)
    assert drawn["y"] - tol <= cy <= drawn["y"] + drawn["h"] + tol, (b, drawn)
    assert 0 < top["confidence"] <= 1 and top["ocr_conf"] >= 0.7
    if phrase:
        assert top["phrase"] == phrase
    assert res.engine == "rapidocr" and "rapidocr-onnxruntime" in res.engine_version
    assert res.passes and res.passes[0]["name"] == "full"
    assert res.top_confidence is not None


@pytest.mark.parametrize("seed,corner,text,style,phrase", [
    (101, "左上", "AI生成", "dark_plate", "AI生成"),
    (102, "右上", "由AI生成", "dark_plate", "AI生成"),
    (103, "左下", "人工智能生成", "light_plate", "人工智能生成"),
    (104, "右下", "AI-generated", "dark_plate", "AI-generated"),
])
def test_label_in_each_corner(seed, corner, text, style, phrase):
    im = canvas(seed=seed)
    drawn = draw_label(im, text, corner, size=34, style=style)
    _assert_detected_at(_detect(im), corner, drawn, phrase)


def test_semi_transparent_label():
    im = canvas(seed=105)
    drawn = draw_label(im, "AI生成", "右上", size=40, style="plain", color=(255, 255, 255), alpha=140)  # ~55% opacity, no plate
    _assert_detected_at(_detect(im), "右上", drawn, "AI生成")


def test_small_label():
    im = canvas(seed=106)
    drawn = draw_label(im, "AI生成", "左下", size=16, style="dark_plate", margin=14)  # 16 px on a 640 px short side (2.5%)
    _assert_detected_at(_detect(im), "左下", drawn, "AI生成")


def test_low_contrast_label():
    im = canvas(seed=107)
    # plain text 60 levels darker than the light bottom of the gradient, no plate
    probe = im.getpixel((60, 600))
    color = tuple(max(0, c - 60) for c in probe)
    drawn = draw_label(im, "AI生成", "左下", size=36, style="plain", color=color)
    _assert_detected_at(_detect(im), "左下", drawn, "AI生成")


def test_label_survives_jpeg_and_scaling():
    im = canvas(w=1600, h=1066, seed=108)
    drawn = draw_label(im, "AI生成", "右下", size=56, style="dark_plate", margin=40)
    small = im.resize((800, 533))
    _assert_detected_at(_detect(small, fmt="jpeg"), "右下", drawn, "AI生成")


def test_no_label_is_not_detected():
    res = _detect(canvas(seed=109))
    assert res.status == "not_detected", [(c["text"], c["kind"]) for c in res.candidates]
    assert res.location is None
    assert "未检出不代表非 AI 生成" in res.reason
    assert any("城市剪影" in ln["text"] for ln in res.lines)  # the distractor text WAS read, just not counted


def test_decoys_are_not_labels():
    im = canvas(seed=110)
    draw_label(im, "A1 设计", "右上", size=34)
    draw_label(im, "AI 设计", "左下", size=34, style="light_plate")
    draw_label(im, "SAIG 2025", "右下", size=34)
    res = _detect(im)
    assert res.status == "not_detected", [(c["text"], c["kind"], c["ocr_conf"]) for c in res.candidates]
    texts = " ".join(ln["text"] for ln in res.lines)
    assert "设计" in texts  # decoys were seen by OCR and rejected by the lexicon


def test_file_names_do_not_drive_the_result(client):
    """Misleading names through the real upload -> worker path: only pixels count."""
    from testkit import drain, make_session, plain_png

    api = make_session(client, "operator", "names")
    im = canvas(seed=111)
    drawn = draw_label(im, "AI生成", "右下", size=34)
    labelled = api.upload_ok("clean_no_label_原创.png", png_bytes(im))["work"]
    clean = api.upload_ok("AI生成_右下_已标识.png", plain_png(112, w=640, h=420))["work"]
    assert drain() == 2
    lw, cw = api.work(labelled["id"]), api.work(clean["id"])
    assert lw["explicitStatus"] == "detected" and lw["detection"]["location"] == "右下"
    b = lw["detection"]["candidates"][0]["bbox"]
    assert drawn["x"] - 0.02 <= b["x"] + b["w"] / 2 <= drawn["x"] + drawn["w"] + 0.02
    assert cw["explicitStatus"] == "not_detected" and cw["detection"]["location"] is None
