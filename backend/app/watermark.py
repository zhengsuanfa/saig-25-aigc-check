"""Authorized visible label on a NEW copy. The original bytes are never touched.

Rules applied (GB 45438-2025 5.2): text contains an AI element and 生成/合成;
placed at an edge or corner; text height >= 5% of the shortest side; legible
contrast (WCAG ratio >= 4.5 between text and its plate is enforced here).
Existing metadata (EXIF, ICC, XMP, PNG text chunks) is carried into the copy
so re-encoding never strips someone else's implicit label.
"""
from __future__ import annotations

import io
import os
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .imaging import open_image

from .errors import ApiError
from .metadata import containers

FONT_CANDIDATES = [
    os.environ.get("YINHE_LABEL_FONT", ""),
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
]
POSITIONS = {"左上", "右上", "左下", "右下", "上中", "下中"}
FORBIDDEN_WORDS = ["备案", "认证", "合规", "官方", "审核通过", "已核验", "许可证", "监制"]


def font_path() -> str:
    for p in FONT_CANDIDATES:
        if p and Path(p).exists():
            return p
    raise ApiError("UPSTREAM_FAILED", "未找到可渲染中文的字体，请设置 YINHE_LABEL_FONT")


@dataclass
class LabelParams:
    text: str
    position: str
    margin_px: int
    height_ratio: float
    style: str  # auto | dark | light
    plate_opacity: float


def _lum(c: tuple[int, int, int]) -> float:
    def ch(v: float) -> float:
        v = v / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = c[:3]
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast_ratio(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return round((la + 0.05) / (lb + 0.05), 2)


def render(data: bytes, fmt: str, p: LabelParams) -> tuple[bytes, dict]:
    src = open_image(data)
    info = dict(src.info)
    exif = src.getexif()
    orientation = exif.get(0x0112, 1)
    img = ImageOps.exif_transpose(src)
    if orientation != 1:
        exif[0x0112] = 1
    mode = img.mode
    canvas = img.convert("RGBA")
    w, h = canvas.size
    shortest = min(w, h)
    text_h = max(12, int(round(shortest * p.height_ratio)))
    font = ImageFont.truetype(font_path(), size=text_h)
    draw = ImageDraw.Draw(canvas)
    tb = draw.textbbox((0, 0), p.text, font=font)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    pad_x, pad_y = int(text_h * 0.45), int(text_h * 0.3)
    bw, bh = tw + 2 * pad_x, th + 2 * pad_y
    m = p.margin_px
    if bw + 2 * m > w or bh + 2 * m > h:
        raise ApiError("VALIDATION_ERROR", "标识尺寸或边距超出画面，请减小字号或边距", details={"labelPx": [bw, bh], "imagePx": [w, h]})
    xs = {"左": m, "右": w - m - bw, "中": (w - bw) // 2}
    ys = {"上": m, "下": h - m - bh}
    pos = p.position
    x = xs["中"] if pos in ("上中", "下中") else xs[pos[0]]
    y = ys[pos[0]] if pos in ("上中", "下中") else ys[pos[1]]
    region = canvas.crop((x, y, x + bw, y + bh)).convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
    style = p.style
    if style == "auto":
        style = "dark" if _lum(region) > 0.35 else "light"
    plate_rgb = (18, 32, 28) if style == "dark" else (250, 252, 250)
    text_rgb = (255, 255, 255) if style == "dark" else (12, 40, 30)
    a = p.plate_opacity
    eff_plate = tuple(int(plate_rgb[i] * a + region[i] * (1 - a)) for i in range(3))
    ratio = contrast_ratio(text_rgb, eff_plate)
    if ratio < 4.5:
        raise ApiError("VALIDATION_ERROR", "标识对比度不足（< 4.5:1），请提高底板不透明度或更换样式", details={"contrastRatio": ratio})
    over = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(over)
    od.rounded_rectangle([x, y, x + bw, y + bh], radius=int(text_h * 0.25), fill=plate_rgb + (int(255 * a),))
    od.text((x + pad_x - tb[0], y + pad_y - tb[1]), p.text, font=font, fill=text_rgb + (255,))
    out_img = Image.alpha_composite(canvas, over)
    if mode not in ("RGBA", "LA", "P"):
        out_img = out_img.convert("RGB")
    buf = io.BytesIO()
    save_kw: dict = {}
    if info.get("icc_profile"):
        save_kw["icc_profile"] = info["icc_profile"]
    if len(exif):
        save_kw["exif"] = exif.tobytes()
    if fmt == "jpeg":
        out_img.convert("RGB").save(buf, "JPEG", quality=95, subsampling=0, **save_kw)
    elif fmt == "png":
        out_img.save(buf, "PNG", **save_kw)
    else:
        raise ApiError("UNSUPPORTED_FORMAT", details={"format": fmt, "supported": ["png", "jpeg"]})
    out = buf.getvalue()
    out = _carry_metadata(data, out, fmt)
    geometry = {"x": x / w, "y": y / h, "w": bw / w, "h": bh / h}
    return out, {"bbox": {k: round(v, 5) for k, v in geometry.items()}, "textHeightPx": th, "shortestSidePx": shortest,
                 "textHeightRatio": round(th / shortest, 4), "contrastRatio": ratio, "style": style}


def _carry_metadata(original: bytes, new: bytes, fmt: str) -> bytes:
    """Copy XMP and (PNG) text chunks from the original into the re-encoded copy verbatim."""
    if fmt == "png":
        old = containers.png_chunks(original)
        keep = [c for c in old if c.type in (b"tEXt", b"zTXt", b"iTXt")]
        if not keep:
            return new
        chunks = containers.png_chunks(new)
        out = bytearray(containers.PNG_SIG)
        for c in chunks:
            if c.type in (b"tEXt", b"zTXt", b"iTXt"):
                continue
            out += c.raw
            if c.type == b"IHDR":
                for k in keep:
                    out += k.raw
        return bytes(out)
    if fmt == "jpeg":
        packet = containers.jpeg_get_xmp(original)
        if packet is not None:
            return containers.jpeg_set_xmp(new, packet)
    return new
