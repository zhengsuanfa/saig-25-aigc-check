"""Upload validation: real type from magic bytes, size limit, decode limit, corruption."""
from __future__ import annotations

import io
import warnings
from dataclasses import dataclass

from PIL import Image, ImageOps

from .config import get_settings
from .errors import ApiError

SUPPORTED = {
    "png": "image/png",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
}
EXT = {"png": ".png", "jpeg": ".jpg", "webp": ".webp"}

# The only Pillow decoders ever run on uploaded or stored bytes. Every other format plugin
# (PSD, TIFF, PDF, EPS, GIF, BMP, JPEG 2000, FITS, …) stays unreachable here even if sniffing changed.
PIL_FORMATS = ("PNG", "JPEG", "WEBP")


def open_image(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data), formats=PIL_FORMATS)


def sniff_format(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


@dataclass
class ImageInfo:
    format: str
    mime: str
    width: int
    height: int


def validate_image(data: bytes, max_bytes: int | None = None) -> ImageInfo:
    s = get_settings()
    limit = max_bytes or s.max_upload_bytes
    if len(data) == 0:
        raise ApiError("DECODE_FAILED", "文件为空")
    if len(data) > limit:
        raise ApiError("PAYLOAD_TOO_LARGE", details={"limitBytes": limit, "sizeBytes": len(data)})
    fmt = sniff_format(data)
    if fmt is None:
        raise ApiError("UNSUPPORTED_TYPE", details={"supported": sorted(SUPPORTED)})
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with open_image(data) as im:
                width, height = im.size
                if width * height > s.max_pixels:
                    raise ApiError("IMAGE_TOO_LARGE", details={"pixels": width * height, "limit": s.max_pixels})
                im.verify()
            with open_image(data) as im2:
                im2.load()
    except ApiError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ApiError("IMAGE_TOO_LARGE")
    except Exception as exc:  # truncated, bad CRC, broken huffman, etc.
        raise ApiError("DECODE_FAILED", details={"reason": type(exc).__name__, "detail": str(exc)[:200]})
    return ImageInfo(format=fmt, mime=SUPPORTED[fmt], width=width, height=height)


def open_rgb(data: bytes) -> Image.Image:
    """Decode for analysis: apply EXIF orientation, flatten alpha on mid-grey."""
    im = open_image(data)
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        im = im.convert("RGBA")
        bg = Image.new("RGBA", im.size, (128, 128, 128, 255))
        bg.alpha_composite(im)
        return bg.convert("RGB")
    return im.convert("RGB")
