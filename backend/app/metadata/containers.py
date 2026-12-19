"""Byte-level PNG chunk and JPEG segment handling.

Writes never re-encode pixels: only the XMP carrier is inserted or extended,
every other chunk/segment is copied byte-for-byte.
  PNG : iTXt chunk, keyword "XML:com.adobe.xmp", uncompressed, placed right after IHDR
  JPEG: APP1 segment, "http://ns.adobe.com/xap/1.0/\\0" + packet, placed after APP0/APP1(Exif)
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass

PNG_SIG = b"\x89PNG\r\n\x1a\n"
XMP_KEYWORD = b"XML:com.adobe.xmp"
JPEG_XMP_SIG = b"http://ns.adobe.com/xap/1.0/\x00"
JPEG_EXT_XMP_SIG = b"http://ns.adobe.com/xmp/extension/\x00"
MAX_JPEG_SEGMENT = 65533


class ContainerError(ValueError):
    """The file structure is broken (bad CRC, truncated, missing markers)."""


@dataclass
class PngChunk:
    type: bytes
    data: bytes
    raw: bytes  # length + type + data + crc, as found in the file


def png_chunks(data: bytes) -> list[PngChunk]:
    if not data.startswith(PNG_SIG):
        raise ContainerError("not a PNG signature")
    out: list[PngChunk] = []
    i = len(PNG_SIG)
    while i < len(data):
        if i + 8 > len(data):
            raise ContainerError("truncated chunk header")
        length = struct.unpack(">I", data[i:i + 4])[0]
        ctype = data[i + 4:i + 8]
        end = i + 12 + length
        if end > len(data):
            raise ContainerError(f"truncated {ctype!r} chunk")
        body = data[i + 8:i + 8 + length]
        crc = struct.unpack(">I", data[i + 8 + length:end])[0]
        if zlib.crc32(ctype + body) & 0xFFFFFFFF != crc:
            raise ContainerError(f"CRC mismatch in {ctype.decode('latin-1')} chunk")
        out.append(PngChunk(ctype, body, data[i:end]))
        i = end
        if ctype == b"IEND":
            break
    if not out or out[0].type != b"IHDR" or out[-1].type != b"IEND":
        raise ContainerError("PNG must start with IHDR and end with IEND")
    return out


def png_make_chunk(ctype: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + ctype + body + struct.pack(">I", zlib.crc32(ctype + body) & 0xFFFFFFFF)


def png_itxt_parse(body: bytes) -> tuple[bytes, bytes]:
    """Return (keyword, text bytes) of an iTXt chunk (inflating if compressed)."""
    kw, rest = body.split(b"\x00", 1)
    comp_flag, comp_method = rest[0], rest[1]
    rest = rest[2:]
    _lang, rest = rest.split(b"\x00", 1)
    _tkw, text = rest.split(b"\x00", 1)
    if comp_flag:
        text = zlib.decompress(text)
    return kw, text


def png_text_entries(chunks: list[PngChunk]) -> list[tuple[str, bytes, bytes]]:
    """(chunk type, keyword, text) for tEXt / zTXt / iTXt."""
    out = []
    for c in chunks:
        try:
            if c.type == b"tEXt":
                kw, text = c.data.split(b"\x00", 1)
                out.append(("tEXt", kw, text))
            elif c.type == b"zTXt":
                kw, rest = c.data.split(b"\x00", 1)
                out.append(("zTXt", kw, zlib.decompress(rest[1:])))
            elif c.type == b"iTXt":
                kw, text = png_itxt_parse(c.data)
                out.append(("iTXt", kw, text))
        except (ValueError, IndexError, zlib.error) as exc:
            raise ContainerError(f"malformed {c.type.decode()} chunk: {exc}")
    return out


def png_get_xmp(data: bytes) -> bytes | None:
    for ctype, kw, text in png_text_entries(png_chunks(data)):
        if kw == XMP_KEYWORD:
            return text
    return None


def png_set_xmp(data: bytes, packet: bytes) -> bytes:
    """Insert (or replace the existing XMP iTXt with) the given packet; other chunks untouched."""
    chunks = png_chunks(data)
    body = XMP_KEYWORD + b"\x00" + b"\x00\x00" + b"\x00" + b"\x00" + packet
    new_chunk = png_make_chunk(b"iTXt", body)
    out = bytearray(PNG_SIG)
    replaced = False
    for c in chunks:
        is_xmp = False
        if c.type == b"iTXt":
            try:
                is_xmp = png_itxt_parse(c.data)[0] == XMP_KEYWORD
            except Exception:
                is_xmp = False
        if is_xmp:
            if not replaced:
                out += new_chunk
                replaced = True
            continue
        out += c.raw
        if c.type == b"IHDR" and not replaced and not any(
            x.type == b"iTXt" and x.data.startswith(XMP_KEYWORD + b"\x00") for x in chunks
        ):
            out += new_chunk
            replaced = True
    return bytes(out)


def png_pixel_stream(data: bytes) -> bytes:
    """Concatenated IDAT payload (compressed pixel stream)."""
    return b"".join(c.data for c in png_chunks(data) if c.type == b"IDAT")


@dataclass
class JpegSegment:
    marker: int
    payload: bytes  # without marker and length
    raw: bytes


def jpeg_segments(data: bytes) -> tuple[list[JpegSegment], bytes]:
    """Segments before SOS, and the remaining bytes starting at the SOS marker."""
    if data[:2] != b"\xff\xd8":
        raise ContainerError("missing SOI")
    i = 2
    segs: list[JpegSegment] = []
    while i < len(data):
        if data[i] != 0xFF:
            raise ContainerError(f"expected marker at {i}")
        while i < len(data) and data[i] == 0xFF:
            i += 1
        if i >= len(data):
            raise ContainerError("truncated marker")
        marker = data[i]
        i += 1
        if marker == 0xDA:  # SOS
            rest = data[i - 2:]
            if b"\xff\xd9" not in rest:
                raise ContainerError("missing EOI (truncated scan data)")
            return segs, rest
        if marker in (0x01,) or 0xD0 <= marker <= 0xD7:
            segs.append(JpegSegment(marker, b"", bytes([0xFF, marker])))
            continue
        if i + 2 > len(data):
            raise ContainerError("truncated segment length")
        length = struct.unpack(">H", data[i:i + 2])[0]
        if length < 2 or i + length > len(data):
            raise ContainerError("bad segment length")
        payload = data[i + 2:i + length]
        segs.append(JpegSegment(marker, payload, bytes([0xFF, marker]) + data[i:i + length]))
        i += length
    raise ContainerError("no SOS marker")


def jpeg_get_xmp(data: bytes) -> bytes | None:
    segs, _ = jpeg_segments(data)
    for s in segs:
        if s.marker == 0xE1 and s.payload.startswith(JPEG_XMP_SIG):
            return s.payload[len(JPEG_XMP_SIG):]
    return None


def jpeg_has_extended_xmp(data: bytes) -> bool:
    segs, _ = jpeg_segments(data)
    return any(s.marker == 0xE1 and s.payload.startswith(JPEG_EXT_XMP_SIG) for s in segs)


def jpeg_exif_payload(data: bytes) -> bytes | None:
    segs, _ = jpeg_segments(data)
    for s in segs:
        if s.marker == 0xE1 and s.payload.startswith(b"Exif\x00\x00"):
            return s.payload
    return None


def jpeg_set_xmp(data: bytes, packet: bytes) -> bytes:
    payload = JPEG_XMP_SIG + packet
    if len(payload) + 2 > MAX_JPEG_SEGMENT:
        raise ContainerError("XMP packet exceeds one APP1 segment (extended XMP not supported)")
    seg = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    segs, rest = jpeg_segments(data)
    out = bytearray(b"\xff\xd8")
    placed = False
    # place after leading APP0 / Exif APP1 segments, or replace existing XMP APP1
    for idx, s in enumerate(segs):
        if s.marker == 0xE1 and s.payload.startswith(JPEG_XMP_SIG):
            if not placed:
                out += seg
                placed = True
            continue
        lead = s.marker == 0xE0 or (s.marker == 0xE1 and s.payload.startswith(b"Exif\x00\x00"))
        if not placed and not lead and not any(
            x.marker == 0xE1 and x.payload.startswith(JPEG_XMP_SIG) for x in segs[idx:]
        ):
            out += seg
            placed = True
        out += s.raw
    if not placed:
        out += seg
    out += rest
    return bytes(out)


def jpeg_scan_data(data: bytes) -> bytes:
    _, rest = jpeg_segments(data)
    return rest
