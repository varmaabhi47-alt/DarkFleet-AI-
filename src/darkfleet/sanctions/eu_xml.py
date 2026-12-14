"""Streaming parser for European Commission EU financial-sanctions XML 1.1.

Preserves explicit subject types and source XML structure. This financial list
must not be interpreted as a list of vessel designations.
"""
from __future__ import annotations
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, BinaryIO, Iterator

def _tag(node: ET.Element) -> str:
    return node.tag.rsplit("}", 1)[-1]

def _attrs(node: ET.Element) -> dict[str, str]:
    return {key.rsplit("}", 1)[-1]: value for key, value in node.attrib.items()}

def _node(node: ET.Element) -> dict[str, Any]:
    return {"tag": _tag(node), "attributes": _attrs(node),
            "text": (node.text or "").strip() or None,
            "children": [_node(child) for child in list(node)]}

def _first_text(entry: ET.Element, *names: str) -> str | None:
    wanted = {name.casefold() for name in names}
    for node in entry.iter():
        if node is entry or _tag(node).casefold() not in wanted:
            continue
        value = (node.text or "").strip()
        if value:
            return value
        for key, item in _attrs(node).items():
            if key.casefold() in {"value", "code", "name"} and item.strip():
                return item.strip()
    return None

def _first_attribute(entry: ET.Element, *names: str) -> str | None:
    wanted = {name.casefold() for name in names}
    for node in entry.iter():
        for key, value in _attrs(node).items():
            if key.casefold() in wanted and value.strip():
                return value.strip()
    return None


def _subject_type(entry: ET.Element) -> tuple[str, str | None]:
    value = _first_text(entry, "subjectType", "subject_type", "typeOfSubject")
    if value is None:
        value = next((v for k, v in _attrs(entry).items()
                      if k.casefold() in {"subjecttype", "subject_type", "typeofsubject"}), None)
    if value is None:
        return "Unknown", None
    normalized = value.strip().casefold()
    if normalized in {"p", "person", "individual", "natural person"}:
        return "Individual", value
    if normalized in {"e", "entity", "organisation", "organization", "legal person"}:
        return "Entity", value
    if normalized in {"g", "group"}:
        return "Group", value
    return "Unknown", value

def _nodes(entry: ET.Element, names: set[str]) -> list[dict[str, Any]]:
    return [_node(n) for n in entry.iter()
            if n is not entry and _tag(n).casefold() in names]

def _record(entry: ET.Element, source_url: str, retrieved_at: str,
            generation_date: str | None) -> dict[str, Any]:
    kind, raw_kind = _subject_type(entry)
    attrs = _attrs(entry)
    eu_ref = next((v for k, v in attrs.items()
                   if k.casefold() in {"eureferencenumber", "eu_reference_number"}), None)
    if eu_ref is None:
        eu_ref = _first_text(entry, "euReferenceNumber", "eu_reference_number")
    logical_id = next((v for k, v in attrs.items()
                       if k.casefold() in {"logicalid", "logical_id"}), None)
    return {
        "record_type": "sanctions_designation",
        "source_id": "eu_consolidated_financial_sanctions",
        "jurisdiction": "EU",
        "source_url": source_url,
        "retrieved_at": retrieved_at,
        "source_generation_date": generation_date,
        "subject": {
            "name": _first_text(entry, "wholeName", "whole_name", "name") or _first_attribute(entry, "wholeName", "name"),
            "authority_subject_type": kind,
            "raw_subject_type": raw_kind,
            "eu_reference_number": eu_ref,
            "logical_id": logical_id,
            "is_vessel_designation": False,
            "vessel_designation_status": "not_established_by_this_financial_sanctions_dataset",
            "names_and_aliases": _nodes(entry, {"namealias", "name", "alias"}),
            "addresses": _nodes(entry, {"address"}),
            "birth_details": _nodes(entry, {"birthdate", "birth_date"}),
            "identifiers": _nodes(entry, {"identification", "identifier", "document"}),
            "citizenships": _nodes(entry, {"citizenship", "nationality"}),
        },
        "designation": {
            "legal_basis_and_regulations": _nodes(entry, {"regulation", "legalbasis", "legal_basis"}),
            "remarks": _first_text(entry, "remark", "remarks", "comment"),
        },
        "raw_source_record": _node(entry),
    }

def iter_eu_financial_sanctions_xml(stream: BinaryIO, *, source_url: str,
                                    retrieved_at: str | None = None) -> Iterator[dict[str, Any]]:
    """Yield sanctionEntity records; never guess a missing subject type."""
    timestamp = retrieved_at or datetime.now(timezone.utc).isoformat()
    root_attrs: dict[str, str] = {}
    root_seen = False
    for event, element in ET.iterparse(stream, events=("start", "end")):
        if event == "start" and not root_seen:
            root_attrs = _attrs(element)
            root_seen = True
        elif event == "end" and _tag(element).casefold() == "sanctionentity":
            generation = next((v for k, v in root_attrs.items()
                               if k.casefold() in {"generationdate", "generation_date"}), None)
            yield _record(element, source_url, timestamp, generation)
            element.clear()
