"""Streaming parser for OFAC's standard SDN XML export.

The parser keeps the authority's subject type and raw identifier labels. It
only labels an identifier as IMO or MMSI when the source idType explicitly
identifies it; generic vessel-registration IDs are never guessed to be IMO.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, BinaryIO, Iterator


def _tag(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1].lower()


def _direct(parent: ET.Element, name: str) -> ET.Element | None:
    for child in parent:
        if _tag(child) == name.lower():
            return child
    return None


def _value(parent: ET.Element, name: str) -> str | None:
    element = _direct(parent, name)
    if element is None or element.text is None:
        return None
    value = element.text.strip()
    return value or None


def _children(parent: ET.Element, container_name: str, item_name: str) -> list[ET.Element]:
    container = _direct(parent, container_name)
    if container is None:
        return []
    return [child for child in container if _tag(child) == item_name.lower()]


def _record(entry: ET.Element, source_url: str, retrieved_at: str) -> dict[str, Any]:
    sdn_type = _value(entry, "sdnType")
    is_vessel = (sdn_type or "").casefold() == "vessel"

    programs = [
        (program.text or "").strip()
        for program in _children(entry, "programList", "program")
        if program.text and program.text.strip()
    ]
    aliases = []
    for aka in _children(entry, "akaList", "aka"):
        aliases.append({
            "first_name": _value(aka, "firstName"),
            "last_name": _value(aka, "lastName"),
            "type": _value(aka, "type"),
            "category": _value(aka, "category"),
        })

    identifiers = []
    imo = None
    mmsi = None
    for identifier in _children(entry, "idList", "id"):
        id_type = _value(identifier, "idType")
        id_number = _value(identifier, "idNumber")
        identifiers.append({"type": id_type, "number": id_number})
        kind = (id_type or "").casefold()
        if id_number and ("imo" in kind or "international maritime organization number" in kind):
            candidate = re.sub(r"[^0-9]", "", id_number)
            if len(candidate) == 7:
                imo = candidate
        if id_number and "mmsi" in kind:
            candidate = re.sub(r"[^0-9]", "", id_number)
            if len(candidate) == 9:
                mmsi = candidate

    vessel_info = _direct(entry, "vesselInfo")
    vessel = {}
    if vessel_info is not None and is_vessel:
        for key in ("callSign", "vesselType", "vesselFlag", "tonnage", "grossRegisteredTonnage"):
            vessel[key] = _value(vessel_info, key)

    primary_name = _value(entry, "lastName") or _value(entry, "firstName")
    raw = {
        "uid": _value(entry, "uid"),
        "first_name": _value(entry, "firstName"),
        "last_name": _value(entry, "lastName"),
        "sdn_type": sdn_type,
        "programs": programs,
        "aliases": aliases,
        "identifiers": identifiers,
        "vessel_info": vessel,
    }
    return {
        "record_type": "sanctions_designation",
        "source_id": "ofac_sdn",
        "jurisdiction": "US",
        "source_url": source_url,
        "retrieved_at": retrieved_at,
        "subject": {
            "name": primary_name,
            "authority_subject_type": sdn_type,
            "imo": imo if is_vessel else None,
            "mmsi": mmsi if is_vessel else None,
            "aliases": aliases,
            "call_sign": vessel.get("callSign"),
            "vessel_type": vessel.get("vesselType"),
            "flag": vessel.get("vesselFlag"),
            "tonnage": vessel.get("tonnage") or vessel.get("grossRegisteredTonnage"),
        },
        "designation": {
            "programs": programs,
            "reference": _value(entry, "uid"),
            "remarks": _value(entry, "remarks"),
        },
        "raw_source_record": raw,
    }


def iter_ofac_sdn_xml(
    stream: BinaryIO,
    *,
    source_url: str,
    retrieved_at: str | None = None,
) -> Iterator[dict[str, Any]]:
    """Yield records from an OFAC SDN XML stream without loading the whole file."""
    timestamp = retrieved_at or datetime.now(timezone.utc).isoformat()
    root: ET.Element | None = None
    for event, element in ET.iterparse(stream, events=("start", "end")):
        if event == "start" and root is None:
            root = element
        elif event == "end" and _tag(element) == "sdnentry":
            yield _record(element, source_url, timestamp)
            element.clear()
            if root is not None:
                root.clear()
