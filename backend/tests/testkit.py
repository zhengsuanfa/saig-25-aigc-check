"""Shared helpers for the backend tests: API wrapper, worker drain, image makers,
an independent PNG chunk builder and an ExifTool runner that shares no code
with app/metadata.

Every test image here is drawn by these helpers at test time (no blind-20
images are used as detector inputs).
"""
from __future__ import annotations

import io
import json
import random
import shutil
import struct
import subprocess
import zlib
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = BACKEND_DIR.parent
FIXTURES = REPO_DIR / "docs" / "fixtures"
EXIFTOOL = BACKEND_DIR / "vendor" / "exiftool" / "exiftool"
TC260_NS = "http://www.tc260.org.cn/ns/AIGC/1.0/"
AIGC_FIELDS = ["Label", "ContentProducer", "ProduceID", "ReservedCode1", "ContentPropagator", "PropagateID", "ReservedCode2"]

CORNERS = ("左上", "右上", "左下", "右下")


# --------------------------------------------------------------------------- API

class Api:
    """TestClient wrapper that adds the /api/v1 prefix and the bearer token."""

    def __init__(self, client, token: str | None = None, info: dict | None = None):
        self.client = client
        self.token = token
        self.info = info or {}

    @property
    def workspace_id(self) -> str | None:
        return self.info.get("workspaceId")

    @property
    def demo_code(self) -> str | None:
        return self.info.get("demoCode")

    def headers(self, extra: dict | None = None) -> dict:
        h = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        h.update(extra or {})
        return h

    def request(self, method: str, path: str, headers: dict | None = None, **kw):
        return self.client.request(method, "/api/v1" + path, headers=self.headers(headers), **kw)

    def get(self, path: str, **kw):
        return self.request("GET", path, **kw)

    def post(self, path: str, **kw):
        return self.request("POST", path, **kw)

    def put(self, path: str, **kw):
        return self.request("PUT", path, **kw)

    def delete(self, path: str, **kw):
        return self.request("DELETE", path, **kw)

    # convenience
    def upload(self, name: str, data: bytes, mime: str = "image/png"):
        return self.post("/works", files={"file": (name, data, mime)})

    def upload_ok(self, name: str, data: bytes, mime: str = "image/png") -> dict:
        r = self.upload(name, data, mime)
        assert r.status_code == 201, r.text
        return r.json()

    def work(self, work_id: str) -> dict:
        r = self.get(f"/works/{work_id}")
        assert r.status_code == 200, r.text
        return r.json()


def make_session(client, role: str = "operator", name: str = "") -> Api:
    r = client.post("/api/v1/sessions", json={"role": role, "name": name})
    assert r.status_code == 201, r.text
    body = r.json()
    return Api(client, body["token"], body)


def error_of(resp) -> dict:
    body = resp.json()
    assert "error" in body, body
    return body["error"]


def assert_error(resp, status: int, code: str) -> dict:
    assert resp.status_code == status, f"expected {status} {code}, got {resp.status_code}: {resp.text[:600]}"
    err = error_of(resp)
    assert err["code"] == code, err
    assert err["requestId"], err
    assert resp.headers.get("x-request-id") == err["requestId"]
    return err


def drain(max_jobs: int = 10_000) -> int:
    """Run the real worker loop inline until the (shared, per-test-run) queue is empty."""
    from app import worker
    from app.db import connect

    conn = connect()
    try:
        return worker.drain(conn, worker_id="pytest-inline", max_jobs=max_jobs)
    finally:
        conn.close()


def db():
    from app.db import connect

    return connect()


# --------------------------------------------------------------------------- images

def font(size: int) -> ImageFont.FreeTypeFont:
    from app.watermark import font_path

    return ImageFont.truetype(font_path(), size=size)


def canvas(w: int = 960, h: int = 640, seed: int = 0, distractor: str | None = "城市剪影 2026") -> Image.Image:
    """Dark-top / light-bottom gradient, soft shapes in the middle band, optional non-label text in the centre."""
    rng = random.Random(seed)
    top, bottom = (46, 92, 118), (204, 178, 120)
    im = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(im)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3)))
    for _ in range(6):
        r = rng.randint(h // 14, h // 7)
        x = rng.randint(int(w * 0.35), int(w * 0.65))
        y = rng.randint(int(h * 0.3), int(h * 0.7))
        d.ellipse([x - r, y - r, x + r, y + r], fill=rng.choice([(90, 140, 120), (230, 150, 90), (120, 110, 160)]))
    if distractor:
        f = font(26)
        tb = d.textbbox((0, 0), distractor, font=f)
        d.text(((w - (tb[2] - tb[0])) // 2, h // 2 - 13), distractor, font=f, fill=(250, 250, 250))
    return im


def draw_label(im: Image.Image, text: str, corner: str, size: int = 34, style: str = "dark_plate",
               alpha: int = 255, margin: int = 24, color: tuple | None = None) -> dict:
    """Draw `text` in a corner (or "中央"). Returns the label box in normalized coordinates."""
    w, h = im.size
    f = font(size)
    over = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    tb = d.textbbox((0, 0), text, font=f)
    tw, th = tb[2] - tb[0], tb[3] - tb[1]
    pad = max(4, size // 3)
    bw, bh = tw + 2 * pad, th + 2 * pad
    if corner == "中央":
        x, y = (w - bw) // 2, (h - bh) // 2
    else:
        x = margin if corner[0] == "左" else w - margin - bw
        y = margin if corner[1] == "上" else h - margin - bh
    if style == "dark_plate":
        d.rounded_rectangle([x, y, x + bw, y + bh], radius=6, fill=(20, 26, 48, 230))
        fill = (255, 255, 255, 255)
    elif style == "light_plate":
        d.rounded_rectangle([x, y, x + bw, y + bh], radius=6, fill=(255, 255, 255, 235))
        fill = (20, 20, 20, 255)
    elif style == "plain":
        fill = (color or (255, 255, 255)) + (alpha,)
    else:
        raise ValueError(style)
    d.text((x + pad - tb[0], y + pad - tb[1]), text, font=f, fill=fill)
    im.paste(Image.alpha_composite(im.convert("RGBA"), over).convert("RGB"))
    return {"x": x / w, "y": y / h, "w": bw / w, "h": bh / h}


def png_bytes(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def jpeg_bytes(im: Image.Image, quality: int = 90, exif: bool = True) -> bytes:
    buf = io.BytesIO()
    kw: dict[str, Any] = {}
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "YinheTestCam"      # Make
        ex[0x0110] = "Model-Q"           # Model
        ex[0x0131] = "pytest-synth"      # Software
        kw["exif"] = ex.tobytes()
    im.convert("RGB").save(buf, "JPEG", quality=quality, **kw)
    return buf.getvalue()


def plain_png(seed: int = 0, w: int = 320, h: int = 200) -> bytes:
    """Small unique image without any text (cheap to OCR)."""
    rng = random.Random(seed)
    im = Image.new("RGB", (w, h), (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255)))
    d = ImageDraw.Draw(im)
    for _ in range(8):
        x, y = rng.randint(0, w), rng.randint(0, h)
        r = rng.randint(8, 40)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255)))
    return png_bytes(im)


def labelled_png(seed: int = 0, text: str = "AI生成", corner: str = "右下", size: int = 34) -> bytes:
    im = canvas(seed=seed)
    draw_label(im, text, corner, size=size)
    return png_bytes(im)


def gif_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (10, 200, 30)).save(buf, "GIF")
    return buf.getvalue()


def webp_bytes(seed: int = 0) -> bytes:
    buf = io.BytesIO()
    Image.open(io.BytesIO(plain_png(seed))).save(buf, "WEBP", quality=80)
    return buf.getvalue()


# ---- independent PNG chunk builder (does not use app.metadata.containers)

PNG_SIG = b"\x89PNG\r\n\x1a\n"


def chunk(ctype: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + ctype + body + struct.pack(">I", zlib.crc32(ctype + body) & 0xFFFFFFFF)


def split_chunks(data: bytes) -> list[tuple[bytes, bytes, bytes]]:
    """[(type, body, raw)] by plain struct parsing."""
    assert data.startswith(PNG_SIG)
    out, i = [], 8
    while i < len(data):
        n = struct.unpack(">I", data[i:i + 4])[0]
        t = data[i + 4:i + 8]
        out.append((t, data[i + 8:i + 8 + n], data[i:i + 12 + n]))
        i += 12 + n
    return out


DC_TITLE = "几何测试卡 pytest"
XMP_WITH_TITLE = (
    '<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
    'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title><rdf:Alt><rdf:li xml:lang="x-default">' + DC_TITLE + '</rdf:li>'
    '</rdf:Alt></dc:title></rdf:Description></rdf:RDF></x:xmpmeta>\n' + (" " * 80 + "\n") * 8 + '<?xpacket end="w"?>'
)
TEXT_COMMENT = b"Comment\x00pytest: keep this tEXt chunk"


def png_with_text_and_xmp(png: bytes) -> bytes:
    """Insert a tEXt 'Comment' and an XMP iTXt carrying dc:title right after IHDR."""
    out = bytearray(PNG_SIG)
    for t, _body, raw in split_chunks(png):
        out += raw
        if t == b"IHDR":
            out += chunk(b"tEXt", TEXT_COMMENT)
            out += chunk(b"iTXt", b"XML:com.adobe.xmp\x00\x00\x00\x00\x00" + XMP_WITH_TITLE.encode("utf-8"))
    return bytes(out)


def corrupt_png(png: bytes) -> bytes:
    """Truncated in the middle of the pixel data."""
    return png[: len(png) // 2]


# --------------------------------------------------------------------------- ExifTool (test-side, independent)

def perl() -> str:
    return "/usr/bin/perl" if Path("/usr/bin/perl").exists() else (shutil.which("perl") or "perl")


def exiftool_tags(path: Path) -> dict:
    out = subprocess.run([perl(), str(EXIFTOOL), "-j", "-G1", "-a", "-u", "-charset", "filename=utf8", str(path)],
                         capture_output=True, timeout=60)
    assert out.returncode == 0, out.stderr.decode("utf-8", "replace")
    return json.loads(out.stdout.decode("utf-8"))[0]


def exiftool_aigc(tags: dict) -> list[dict]:
    """Every XMP-TC260 AIGC value the reader reports, parsed as JSON. ExifTool derives the
    tag name from the property name ('AIGC' is reported as 'Aigc'), so compare case-insensitively."""
    vals = [v for k, v in tags.items() if k.upper() == "XMP-TC260:AIGC"]
    return [json.loads(v) if isinstance(v, str) else v for v in vals]
