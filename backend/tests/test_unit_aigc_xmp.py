"""GB 45438-2025 Annex E field rules (aigc.py), XMP build/merge (xmp.py) and the
write-copy guard (service.py)."""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET

import pytest

from app.errors import ApiError
from app.metadata import aigc, containers, service, xmp

from testkit import DC_TITLE, XMP_WITH_TITLE, canvas, chunk, jpeg_bytes, png_bytes, png_with_text_and_xmp, split_chunks, PNG_SIG

pytestmark = pytest.mark.unit

GOOD = {"Label": "1", "ContentProducer": "SAIG25-TEST-PRODUCER", "ProduceID": "SAIG25-0001", "ReservedCode1": ""}


# ------------------------------------------------------------------ aigc fields

def test_field_list_and_namespace():
    assert aigc.FIELDS == ["Label", "ContentProducer", "ProduceID", "ReservedCode1", "ContentPropagator", "PropagateID", "ReservedCode2"]
    assert aigc.NS_URI == "http://www.tc260.org.cn/ns/AIGC/1.0/" and aigc.NS_PREFIX == "TC260" and aigc.PROPERTY == "AIGC"
    assert set(aigc.LABEL_VALUES) == {"1", "2", "3"}


def test_propagator_defaults_to_producer_on_first_write():
    f = aigc.build_fields(GOOD)
    assert f["ContentPropagator"] == "SAIG25-TEST-PRODUCER"
    assert f["PropagateID"] == "SAIG25-0001"
    assert f["ReservedCode2"] == ""
    assert list(f) == aigc.FIELDS


def test_explicit_propagator_is_kept():
    f = aigc.build_fields({**GOOD, "ContentPropagator": "PLATFORM-X", "PropagateID": "PX-9"})
    assert (f["ContentPropagator"], f["PropagateID"]) == ("PLATFORM-X", "PX-9")
    assert aigc.propagation_fill({**GOOD, "ContentPropagator": "PLATFORM-X", "PropagateID": "PX-9"}) == []
    assert aigc.propagation_mismatch(f) == ["ContentPropagator", "PropagateID"]


def test_propagation_fill_reports_what_was_copied_and_the_clause():
    fill = aigc.propagation_fill(GOOD)
    assert [(x["field"], x["from"], x["value"]) for x in fill] == [
        ("ContentPropagator", "ContentProducer", GOOD["ContentProducer"]), ("PropagateID", "ProduceID", GOOD["ProduceID"])]
    assert aigc.FIRST_WRITE_BASIS.startswith("GB 45438-2025 附录 E b) 注1：生成合成服务提供者")
    assert "内容传播服务提供者要素与生成合成服务提供者要素一致" in aigc.FIRST_WRITE_BASIS
    assert "内容传播编号要素与内容制作编号要素一致" in aigc.FIRST_WRITE_BASIS
    # only the empty one is filled; an equal explicit value is not a mismatch
    one = aigc.propagation_fill({**GOOD, "PropagateID": "OWN-1"})
    assert [x["field"] for x in one] == ["ContentPropagator"]
    assert aigc.propagation_mismatch(aigc.build_fields({**GOOD, "ContentPropagator": GOOD["ContentProducer"]})) == []
    # an empty producer stays empty (nothing is invented) and is then reported as a missing required element
    blank = aigc.build_fields({**GOOD, "ContentProducer": ""})
    assert blank["ContentPropagator"] == ""
    assert {p["field"] for p in aigc.validate_fields(blank)} >= {"ContentProducer", "ContentPropagator"}


def test_valid_fields_have_no_problems():
    assert aigc.validate_fields(aigc.build_fields(GOOD)) == []
    for label in ("1", "2", "3"):
        assert aigc.validate_fields(aigc.build_fields({**GOOD, "Label": label})) == []


def test_required_fields_are_reported():
    probs = aigc.validate_fields(aigc.build_fields({"Label": "", "ContentProducer": "", "ProduceID": ""}))
    assert {p["field"] for p in probs} == {"Label", "ContentProducer", "ProduceID", "ContentPropagator", "PropagateID"}


@pytest.mark.parametrize("label", ["0", "4", "yes", "11"])
def test_label_must_be_1_2_or_3(label):
    probs = aigc.validate_fields(aigc.build_fields({**GOOD, "Label": label}))
    assert any(p["field"] == "Label" for p in probs)


@pytest.mark.parametrize("bad", ["HAS SPACE", 'quote"d', "back\\slash", "中文厂商", "tab\tx", "é"])
def test_annex_e_character_range(bad):
    probs = aigc.validate_fields(aigc.build_fields({**GOOD, "ContentProducer": bad}))
    assert any(p["field"] == "ContentProducer" and "附录 E" in p["problem"] for p in probs)


def test_annex_e_allows_printable_ascii_except_space_quote_backslash():
    allowed = "".join(chr(c) for c in range(0x21, 0x7F) if chr(c) not in '"\\')
    assert aigc.validate_fields(aigc.build_fields({**GOOD, "ReservedCode1": allowed[:200]})) == []


def test_overlong_value_reported():
    probs = aigc.validate_fields(aigc.build_fields({**GOOD, "ProduceID": "A" * 257}))
    assert any(p["field"] == "ProduceID" for p in probs)


def test_serialize_is_compact_json_in_annex_e_order():
    s = aigc.serialize(aigc.build_fields(GOOD))
    assert " " not in s
    assert list(json.loads(s)) == aigc.FIELDS
    assert s.startswith('{"Label":"1","ContentProducer":')


def test_parse_value_variants():
    fields, notes = aigc.parse_value(aigc.serialize(aigc.build_fields(GOOD)))
    assert fields == aigc.build_fields(GOOD) and notes == []
    wrapped, notes = aigc.parse_value(json.dumps({"AIGC": aigc.build_fields(GOOD)}))
    assert wrapped == aigc.build_fields(GOOD) and any("包装" in n for n in notes)
    assert aigc.parse_value("not json")[0] is None
    assert aigc.parse_value("[1,2]")[0] is None
    f, notes = aigc.parse_value('{"Label":"1","Extra":"x"}')
    assert f == {"Label": "1"} and any("Extra" in n for n in notes)


def test_provider_code_structure_is_only_a_structure_check():
    assert aigc.provider_code_status("") == "missing"
    assert aigc.provider_code_status("001A" + "B" * 18 + "1" + "C" * 4) == "structure_ok_unverified"
    assert aigc.provider_code_status("SAIG25-TEST-PRODUCER") == "not_a_registered_code_format"


# ------------------------------------------------------------------ XMP

def test_new_packet_round_trip_and_escaping():
    value = aigc.serialize(aigc.build_fields({**GOOD, "ReservedCode1": "a<b&c>d'"}))
    pkt = xmp.new_packet(value)
    assert xmp.find_aigc(pkt) == [value]
    text = pkt.decode("utf-8")
    root = ET.fromstring(text[text.index("<x:xmpmeta"): text.index("</x:xmpmeta>") + len("</x:xmpmeta>")])
    assert root.find(".//{%s}AIGC" % aigc.NS_URI).text == value
    assert "&amp;" in text and "&lt;" in text  # escaped in the packet, unescaped when parsed


def test_merge_keeps_existing_properties_byte_identical():
    value = aigc.serialize(aigc.build_fields(GOOD))
    original = XMP_WITH_TITLE.encode("utf-8")
    merged = xmp.merge_into(original, value)
    text = merged.decode("utf-8")
    # the original dc:title description is untouched, byte for byte
    title_desc = XMP_WITH_TITLE[XMP_WITH_TITLE.index("<rdf:Description"): XMP_WITH_TITLE.index("</rdf:Description>") + len("</rdf:Description>")]
    assert title_desc in text
    assert xmp.find_aigc(merged) == [value]
    xml = text[text.index("<x:xmpmeta"): text.index("</x:xmpmeta>") + len("</x:xmpmeta>")]
    root = ET.fromstring(xml)
    titles = [li.text for li in root.iter("{http://www.w3.org/1999/02/22-rdf-syntax-ns#}li")]
    assert titles == [DC_TITLE]
    # padding absorbs the growth: the packet does not grow when there is room
    assert len(merged) == len(original)
    assert text.endswith('<?xpacket end="w"?>')


def test_merge_without_rdf_is_refused():
    with pytest.raises(xmp.XmpMergeError):
        xmp.merge_into(b"<x:xmpmeta xmlns:x='adobe:ns:meta/'></x:xmpmeta>", "{}")


def test_find_aigc_attribute_form_and_malformed_packet():
    attr = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            '<rdf:Description rdf:about="" xmlns:t="%s" t:AIGC="{&quot;Label&quot;:&quot;2&quot;}"/></rdf:RDF></x:xmpmeta>' % aigc.NS_URI)
    assert xmp.find_aigc(attr.encode()) == ['{"Label":"2"}']
    broken = b'<x:xmpmeta><rdf:RDF><rdf:Description><TC260:AIGC>{"Label":"1"}</TC260:AIGC>'
    assert xmp.find_aigc(broken) == ['{"Label":"1"}']


# ------------------------------------------------------------------ write-copy guard

@pytest.fixture(scope="module")
def png_fields() -> bytes:
    return png_with_text_and_xmp(png_bytes(canvas(200, 140, seed=11, distractor=None)))


def test_write_copy_png_merges_and_keeps_other_chunks(png_fields):
    fields = aigc.build_fields(GOOD)
    out, info = service.write_copy_bytes(png_fields, "png", fields)
    assert info["mergedIntoExistingXmp"] is True
    before, after = split_chunks(png_fields), split_chunks(out)
    assert [c[2] for c in after if c[0] != b"iTXt"] == [c[2] for c in before if c[0] != b"iTXt"]
    scan = service.scan(out, "png")
    assert scan.aigc_values == [aigc.serialize(fields)] and scan.has_label
    assert service.pixel_stream(out, "png") == service.pixel_stream(png_fields, "png")


def test_write_copy_twice_is_refused(png_fields):
    out, _ = service.write_copy_bytes(png_fields, "png", aigc.build_fields(GOOD))
    with pytest.raises(ApiError) as ei:
        service.write_copy_bytes(out, "png", aigc.build_fields({**GOOD, "ProduceID": "OTHER"}))
    assert ei.value.code == "EXISTING_METADATA_LABEL" and ei.value.status == 409


def test_write_copy_jpeg_new_packet():
    jpg = jpeg_bytes(canvas(200, 140, seed=12, distractor=None))
    out, info = service.write_copy_bytes(jpg, "jpeg", aigc.build_fields(GOOD))
    assert info["mergedIntoExistingXmp"] is False
    assert service.pixel_stream(out, "jpeg") == service.pixel_stream(jpg, "jpeg")
    assert containers.jpeg_exif_payload(out) == containers.jpeg_exif_payload(jpg)


def test_other_label_carriers_block_writing():
    base = png_bytes(canvas(60, 40, seed=13, distractor=None))
    chunks = split_chunks(base)
    tagged = PNG_SIG + chunks[0][2] + chunk(b"tEXt", b"AIGC\x00{\"Label\":\"1\"}") + b"".join(c[2] for c in chunks[1:])
    assert service.scan(tagged, "png").text_chunk_labels == ["tEXt:AIGC"]
    with pytest.raises(ApiError) as ei:
        service.write_copy_bytes(tagged, "png", aigc.build_fields(GOOD))
    assert ei.value.code == "EXISTING_METADATA_LABEL"


def test_unsupported_and_broken_inputs():
    with pytest.raises(ApiError) as ei:
        service.write_copy_bytes(b"RIFF0000WEBPVP8 ", "webp", aigc.build_fields(GOOD))
    assert ei.value.code == "UNSUPPORTED_FORMAT"
    with pytest.raises(ApiError) as ei:
        service.scan(png_bytes(canvas(60, 40, seed=14, distractor=None))[:-20], "png")
    assert ei.value.code == "DECODE_FAILED"
