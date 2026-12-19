"""Byte-level PNG chunk / JPEG segment handling (app/metadata/containers.py)."""
from __future__ import annotations

import io
import struct

import pytest
from PIL import Image

from app.metadata import containers as C

from testkit import PNG_SIG, TEXT_COMMENT, XMP_WITH_TITLE, canvas, chunk, jpeg_bytes, png_bytes, png_with_text_and_xmp, split_chunks

pytestmark = pytest.mark.unit

PACKET = b'<?xpacket begin="" id="x"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"></rdf:RDF></x:xmpmeta><?xpacket end="w"?>'


@pytest.fixture(scope="module")
def png() -> bytes:
    return png_with_text_and_xmp(png_bytes(canvas(240, 160, seed=3, distractor=None)))


@pytest.fixture(scope="module")
def plain_png() -> bytes:
    return png_bytes(canvas(240, 160, seed=4, distractor=None))


@pytest.fixture(scope="module")
def jpg() -> bytes:
    return jpeg_bytes(canvas(240, 160, seed=5, distractor=None), exif=True)


# ------------------------------------------------------------------ PNG

def test_png_chunks_are_byte_preserving(png):
    chunks = C.png_chunks(png)
    assert chunks[0].type == b"IHDR" and chunks[-1].type == b"IEND"
    assert C.PNG_SIG + b"".join(c.raw for c in chunks) == png
    assert [c.type for c in chunks][:3] == [b"IHDR", b"tEXt", b"iTXt"]


def test_png_text_entries_and_get_xmp(png):
    entries = C.png_text_entries(C.png_chunks(png))
    assert ("tEXt", b"Comment", TEXT_COMMENT.split(b"\x00", 1)[1]) in entries
    assert C.png_get_xmp(png) == XMP_WITH_TITLE.encode("utf-8")


def test_png_crc_mismatch_is_rejected(plain_png):
    chunks = split_chunks(plain_png)
    idx = next(i for i, c in enumerate(chunks) if c[0] == b"IDAT")
    t, body, raw = chunks[idx]
    bad_body = bytes([body[0] ^ 0xFF]) + body[1:]
    bad_raw = raw[:8] + bad_body + raw[8 + len(body):]  # same (now wrong) CRC
    data = PNG_SIG + b"".join(c[2] for c in chunks[:idx]) + bad_raw + b"".join(c[2] for c in chunks[idx + 1:])
    with pytest.raises(C.ContainerError, match="CRC mismatch"):
        C.png_chunks(data)


@pytest.mark.parametrize("cut", [1, 5, 13, 200])
def test_png_truncated_is_rejected(plain_png, cut):
    with pytest.raises(C.ContainerError):
        C.png_chunks(plain_png[:-cut])


def test_png_bad_signature_and_missing_ihdr():
    with pytest.raises(C.ContainerError, match="signature"):
        C.png_chunks(b"GIF89a" + b"\x00" * 40)
    with pytest.raises(C.ContainerError, match="IHDR"):
        C.png_chunks(PNG_SIG + chunk(b"IEND", b""))


def test_png_set_xmp_inserts_after_ihdr_and_keeps_every_other_chunk(plain_png):
    out = C.png_set_xmp(plain_png, PACKET)
    before, after = split_chunks(plain_png), split_chunks(out)
    assert after[0][2] == before[0][2]                      # IHDR byte-identical
    assert after[1][0] == b"iTXt" and after[1][1].startswith(b"XML:com.adobe.xmp\x00")
    assert [c[2] for c in after[2:]] == [c[2] for c in before[1:]]  # the rest byte-identical, same order
    assert C.png_get_xmp(out) == PACKET
    assert C.png_pixel_stream(out) == C.png_pixel_stream(plain_png)


def test_png_set_xmp_replaces_existing_packet_in_place(png):
    out = C.png_set_xmp(png, PACKET)
    after = split_chunks(out)
    xmp_chunks = [c for c in after if c[0] == b"iTXt" and c[1].startswith(b"XML:com.adobe.xmp\x00")]
    assert len(xmp_chunks) == 1
    assert C.png_get_xmp(out) == PACKET
    before = split_chunks(png)
    assert [c[0] for c in after] == [c[0] for c in before]
    assert [c[2] for c in after if c[0] != b"iTXt"] == [c[2] for c in before if c[0] != b"iTXt"]


def test_png_decoded_pixels_unchanged_after_set_xmp(plain_png):
    out = C.png_set_xmp(plain_png, PACKET)
    a, b = Image.open(io.BytesIO(plain_png)), Image.open(io.BytesIO(out))
    assert a.size == b.size and a.tobytes() == b.tobytes()


def test_png_malformed_text_chunk_is_reported():
    base = png_bytes(canvas(40, 30, seed=1, distractor=None))
    chunks = split_chunks(base)
    bad = PNG_SIG + chunks[0][2] + chunk(b"zTXt", b"key\x00\x00not-zlib") + b"".join(c[2] for c in chunks[1:])
    with pytest.raises(C.ContainerError, match="malformed zTXt"):
        C.png_text_entries(C.png_chunks(bad))


# ------------------------------------------------------------------ JPEG

def test_jpeg_segments_are_byte_preserving(jpg):
    segs, rest = C.jpeg_segments(jpg)
    assert b"\xff\xd8" + b"".join(s.raw for s in segs) + rest == jpg
    assert rest.startswith(b"\xff\xda") and rest.endswith(b"\xff\xd9")
    assert C.jpeg_exif_payload(jpg).startswith(b"Exif\x00\x00")
    assert C.jpeg_get_xmp(jpg) is None


def test_jpeg_set_xmp_places_app1_after_exif_and_keeps_scan(jpg):
    out = C.jpeg_set_xmp(jpg, PACKET)
    segs_before, rest_before = C.jpeg_segments(jpg)
    segs_after, rest_after = C.jpeg_segments(out)
    assert rest_after == rest_before                                   # entropy-coded scan identical
    xmp_idx = [i for i, s in enumerate(segs_after) if s.marker == 0xE1 and s.payload.startswith(C.JPEG_XMP_SIG)]
    assert len(xmp_idx) == 1
    lead = [s for s in segs_after[: xmp_idx[0]]]
    assert all(s.marker == 0xE0 or s.payload.startswith(b"Exif\x00\x00") for s in lead)
    others_after = [s.raw for i, s in enumerate(segs_after) if i not in xmp_idx]
    assert others_after == [s.raw for s in segs_before]
    assert C.jpeg_get_xmp(out) == PACKET
    a, b = Image.open(io.BytesIO(jpg)), Image.open(io.BytesIO(out))
    assert a.tobytes() == b.tobytes()


def test_jpeg_set_xmp_twice_keeps_single_app1(jpg):
    once = C.jpeg_set_xmp(jpg, PACKET)
    second = PACKET + b"\n"
    twice = C.jpeg_set_xmp(once, second)
    segs, rest = C.jpeg_segments(twice)
    assert sum(1 for s in segs if s.marker == 0xE1 and s.payload.startswith(C.JPEG_XMP_SIG)) == 1
    assert C.jpeg_get_xmp(twice) == second
    assert rest == C.jpeg_segments(jpg)[1]


def test_jpeg_oversize_packet_is_refused(jpg):
    with pytest.raises(C.ContainerError, match="extended XMP"):
        C.jpeg_set_xmp(jpg, b"x" * 70000)


def test_jpeg_truncated_scan_is_rejected(jpg):
    with pytest.raises(C.ContainerError, match="EOI"):
        C.jpeg_segments(jpg[: len(jpg) * 2 // 3])


def test_jpeg_missing_soi_and_bad_length_are_rejected(jpg):
    with pytest.raises(C.ContainerError, match="SOI"):
        C.jpeg_segments(b"\x00" + jpg)
    broken = b"\xff\xd8\xff\xe0" + struct.pack(">H", 60000) + b"JFIF\x00"
    with pytest.raises(C.ContainerError, match="length"):
        C.jpeg_segments(broken)
    with pytest.raises(C.ContainerError):
        C.jpeg_segments(b"\xff\xd8\xff\xe0")
