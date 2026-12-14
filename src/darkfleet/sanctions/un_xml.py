"""Streaming parser for the UN Security Council Consolidated List XML."""
from __future__ import annotations
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, BinaryIO, Iterator

def _tag(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1].upper()

def _text(element: ET.Element | None) -> str | None:
    if element is None or element.text is None:
        return None
    value = element.text.strip()
    return value or None

def _first(parent: ET.Element, *names: str) -> str | None:
    wanted = {name.upper() for name in names}
    for node in parent.iter():
        if node is not parent and _tag(node) in wanted:
            value = _text(node)
            if value:
                return value
    return None

def _children(parent: ET.Element, container_name: str, item_name: str) -> list[ET.Element]:
    result = []
    for container in parent:
        if _tag(container) == container_name.upper():
            result.extend(child for child in container if _tag(child) == item_name.upper())
    return result

def _objects(parent: ET.Element, container_name: str, item_name: str) -> list[dict[str, str]]:
    result = []
    for item in _children(parent, container_name, item_name):
        values = {_tag(child).lower(): value for child in item
                  if (value := _text(child))}
        if values:
            result.append(values)
    return result

def _record(entry: ET.Element, kind: str, source_url: str, retrieved_at: str) -> dict[str, Any]:
    individual = kind == "INDIVIDUAL"
    reference = _first(entry, "REFERENCE_NUMBER")
    first = _first(entry, "FIRST_NAME")
    second = _first(entry, "SECOND_NAME")
    name = _first(entry, "NAME_ORIGINAL_SCRIPT", "ENTITY_NAME") or " ".join(
        part for part in (first, second) if part
    ) or _first(entry, "THIRD_NAME", "FOURTH_NAME")
    aliases = _objects(entry, "INDIVIDUAL_ALIAS" if individual else "ENTITY_ALIAS", "ALIAS")
    addresses = _objects(entry, "INDIVIDUAL_ADDRESS" if individual else "ENTITY_ADDRESS", "ADDRESS")
    documents = _objects(entry, "INDIVIDUAL_DOCUMENT" if individual else "ENTITY_DOCUMENT", "DOCUMENT")
    committees = []
    for node in entry.iter():
        if _tag(node) in {"UN_LIST_TYPE", "LIST_TYPE"}:
            value = _text(node)
            if value and value not in committees:
                committees.append(value)
    raw = {}
    for node in entry.iter():
        if node is not entry:
            value = _text(node)
            if value:
                raw.setdefault(_tag(node).lower(), []).append(value)
    return {
        "record_type": "sanctions_designation",
        "source_id": "un_sc_consolidated",
        "jurisdiction": "UN",
        "source_url": source_url,
        "retrieved_at": retrieved_at,
        "subject": {
            "name": name,
            "authority_subject_type": "Individual" if individual else "Entity",
            "reference": reference,
            "aliases": aliases,
            "addresses": addresses,
            "documents": documents,
            "is_vessel_designation": False,
        },
        "designation": {
            "committees_or_regimes": committees,
            "listed_on": _first(entry, "LISTED_ON"),
            "last_day_updated": _first(entry, "LAST_DAY_UPDATED"),
            "remarks": _first(entry, "COMMENTS1"),
        },
        "raw_source_record": raw,
    }

def iter_un_consolidated_xml(stream: BinaryIO, *, source_url: str,
                             retrieved_at: str | None = None) -> Iterator[dict[str, Any]]:
    """Yield individual/entity entries from an XML stream."""
    timestamp = retrieved_at or datetime.now(timezone.utc).isoformat()
    root = None
    for event, element in ET.iterparse(stream, events=("start", "end")):
        if event == "start" and root is None:
            root = element
        elif event == "end" and _tag(element) in {"INDIVIDUAL", "ENTITY"}:
            yield _record(element, _tag(element), source_url, timestamp)
            element.clear()
            if root is not None:
                root.clear()
