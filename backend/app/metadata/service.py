"""Implicit-label write (to a new copy only) and internal inspection.

The internal inspector is used only to refuse unsafe writes (existing label,
broken file). The verification of a written copy is done by an independent
reader (ExifTool, separate Perl process) in exiftool.py.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..errors import ApiError
from . import aigc, containers, xmp


@dataclass
class LabelScan:
    format: str
    xmp_present: bool = False
    aigc_values: list[str] = field(default_factory=list)       # TC260:AIGC in XMP
    text_chunk_labels: list[str] = field(default_factory=list)  # PNG tEXt/zTXt/iTXt keyword containing AIGC
    exif_usercomment_label: bool = False                        # EXIF UserComment with {"AIGC":...}
    extended_xmp: bool = False

    @property
    def has_label(self) -> bool:
        return bool(self.aigc_values or self.text_chunk_labels or self.exif_usercomment_label)

    def as_dict(self) -> dict:
        parsed = []
        for v in self.aigc_values:
            fields, notes = aigc.parse_value(v)
            parsed.append({"raw": v, "fields": fields, "notes": notes})
        return {
            "format": self.format,
            "xmpPresent": self.xmp_present,
            "aigcXmp": parsed,
            "textChunkLabels": self.text_chunk_labels,
            "exifUserCommentLabel": self.exif_usercomment_label,
            "extendedXmp": self.extended_xmp,
            "hasLabel": self.has_label,
            "labelCount": len(self.aigc_values) + len(self.text_chunk_labels) + int(self.exif_usercomment_label),
        }


def scan(data: bytes, fmt: str) -> LabelScan:
    try:
        if fmt == "png":
            res = LabelScan("png")
            chunks = containers.png_chunks(data)
            for ctype, kw, text in containers.png_text_entries(chunks):
                if kw == containers.XMP_KEYWORD:
                    res.xmp_present = True
                    res.aigc_values += xmp.find_aigc(text)
                elif b"AIGC" in kw.upper():
                    res.text_chunk_labels.append(f"{ctype}:{kw.decode('latin-1')}")
            for c in chunks:
                if c.type == b"eXIf" and b'"AIGC"' in c.data:
                    res.exif_usercomment_label = True
            return res
        if fmt == "jpeg":
            res = LabelScan("jpeg")
            packet = containers.jpeg_get_xmp(data)
            if packet is not None:
                res.xmp_present = True
                res.aigc_values += xmp.find_aigc(packet)
            res.extended_xmp = containers.jpeg_has_extended_xmp(data)
            exif = containers.jpeg_exif_payload(data)
            if exif and re.search(rb'"AIGC"\s*:', exif):
                res.exif_usercomment_label = True
            return res
    except containers.ContainerError as exc:
        raise ApiError("DECODE_FAILED", f"文件结构损坏：{exc}", details={"reason": str(exc)})
    raise ApiError("UNSUPPORTED_FORMAT", details={"format": fmt, "supported": ["png", "jpeg"]})


def write_copy_bytes(data: bytes, fmt: str, fields: dict[str, str]) -> tuple[bytes, dict]:
    """Return new file bytes with the TC260:AIGC XMP property added. Never mutates input."""
    if fmt not in ("png", "jpeg"):
        raise ApiError("UNSUPPORTED_FORMAT", details={"format": fmt, "supported": ["png", "jpeg"],
                                                       "gap": "WebP/TIFF/GIF/HEIF 的 XMP 载体尚未实现"})
    before = scan(data, fmt)
    if before.has_label:
        raise ApiError("EXISTING_METADATA_LABEL", details={"existing": before.as_dict()})
    if before.extended_xmp:
        raise ApiError("UNSUPPORTED_FORMAT", "JPEG 含扩展 XMP，本工具不改写以免破坏原有字段")
    value = aigc.serialize(fields)
    try:
        if fmt == "png":
            existing = containers.png_get_xmp(data)
            packet = xmp.merge_into(existing, value) if existing is not None else xmp.new_packet(value)
            out = containers.png_set_xmp(data, packet)
        else:
            existing = containers.jpeg_get_xmp(data)
            packet = xmp.merge_into(existing, value) if existing is not None else xmp.new_packet(value)
            out = containers.jpeg_set_xmp(data, packet)
    except (containers.ContainerError, xmp.XmpMergeError) as exc:
        raise ApiError("DECODE_FAILED", f"无法安全写入：{exc}")
    after = scan(out, fmt)
    if len(after.aigc_values) != 1:
        raise ApiError("INTERNAL_ERROR", "写入后自检未找到唯一的 TC260:AIGC")
    carrier = "PNG iTXt 'XML:com.adobe.xmp' → XMP TC260:AIGC" if fmt == "png" else "JPEG APP1 XMP → TC260:AIGC"
    return out, {"carrier": carrier, "mergedIntoExistingXmp": existing is not None, "value": value}


def pixel_stream(data: bytes, fmt: str) -> bytes:
    if fmt == "png":
        return containers.png_pixel_stream(data)
    if fmt == "jpeg":
        return containers.jpeg_scan_data(data)
    return b""
