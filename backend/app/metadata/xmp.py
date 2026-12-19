"""Build / merge / parse XMP packets carrying TC260:AIGC.

Merging is done by inserting one rdf:Description before </rdf:RDF>, so every
existing XMP property stays byte-identical (TC260-PG-20259A §6 a): update by
property, never overwrite the packet wholesale).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

from .aigc import NS_PREFIX, NS_URI, PROPERTY

RDF_NS = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
XPACKET_ID = "W5M0MpCehiHzreSzNTczkc9d"


def _description(value: str) -> str:
    return (
        f'  <rdf:Description rdf:about="" xmlns:{NS_PREFIX}="{NS_URI}">\n'
        f"   <{NS_PREFIX}:{PROPERTY}>{escape(value)}</{NS_PREFIX}:{PROPERTY}>\n"
        "  </rdf:Description>\n"
    )


def new_packet(value: str, toolkit: str = "Yinhe 0.1") -> bytes:
    body = (
        f'<?xpacket begin="\ufeff" id="{XPACKET_ID}"?>\n'
        f'<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="{escape(toolkit)}">\n'
        f' <rdf:RDF xmlns:rdf="{RDF_NS}">\n'
        f"{_description(value)}"
        " </rdf:RDF>\n"
        "</x:xmpmeta>\n"
        + (" " * 99 + "\n") * 20
        + '<?xpacket end="w"?>'
    )
    return body.encode("utf-8")


class XmpMergeError(ValueError):
    pass


def merge_into(packet: bytes, value: str) -> bytes:
    text = packet.decode("utf-8")
    m = re.search(r"</rdf:RDF\s*>", text)
    if not m:
        # non-standard prefix for rdf
        m = re.search(r"</[A-Za-z0-9_]+:RDF\s*>", text)
    if not m:
        raise XmpMergeError("existing XMP has no rdf:RDF element")
    merged = text[: m.start()] + _description(value) + " " + text[m.start():]
    # keep total size close to original when there is padding to absorb the growth
    grow = len(merged.encode("utf-8")) - len(packet)
    pad = re.search(r"\n(\s+)\n?<\?xpacket end", merged)
    if pad and grow > 0 and len(pad.group(1)) > grow + 1:
        start = pad.start(1)
        merged = merged[:start] + pad.group(1)[grow:] + merged[pad.end(1):]
    return merged.encode("utf-8")


def find_aigc(packet: bytes) -> list[str]:
    """Return every TC260:AIGC value in the packet (XML-parsed, any prefix bound to NS_URI)."""
    text = packet.decode("utf-8", errors="replace")
    start = text.find("<x:xmpmeta")
    if start < 0:
        start = text.find("<rdf:RDF")
    end_tag = text.rfind("</x:xmpmeta>")
    xml = text[start: end_tag + len("</x:xmpmeta>")] if end_tag > 0 and start >= 0 else text[start:] if start >= 0 else text
    values: list[str] = []
    try:
        root = ET.fromstring(xml)
        for el in root.iter(f"{{{NS_URI}}}{PROPERTY}"):
            values.append(el.text or "")
        for el in root.iter(f"{{{RDF_NS}}}Description"):
            attr = el.attrib.get(f"{{{NS_URI}}}{PROPERTY}")
            if attr is not None:
                values.append(attr)
    except ET.ParseError:
        # fall back to a textual scan so a malformed packet with a label is still noticed
        for m in re.finditer(r"<(\w+):AIGC>(.*?)</\1:AIGC>", text, re.S):
            values.append(m.group(2))
    return values
