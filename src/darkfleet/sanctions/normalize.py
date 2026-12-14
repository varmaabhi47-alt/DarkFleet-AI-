"""Normalize sanctions CSV rows without erasing source-specific evidence."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Mapping


IMO_RE = re.compile(r"\bIMO\s*[:#]?\s*(\d{7})\b", re.IGNORECASE)
MMSI_RE = re.compile(r"\bMMSI\s*[:#]?\s*(\d{9})\b", re.IGNORECASE)


def _first(row: Mapping[str, Any], *names: str) -> str | None:
    lowered = {str(k).strip().lower(): v for k, v in row.items()}
    for name in names:
        value = lowered.get(name.lower())
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def normalize_csv_row(
    row: Mapping[str, Any],
    *,
    source_id: str,
    jurisdiction: str,
    source_url: str,
    retrieved_at: str | None = None,
) -> dict[str, Any]:
    """Create a common envelope while retaining every original source field.

    This deliberately does not declare a vessel from a name alone. Subject type
    comes from the authority's own type field when one is available.
    """
    raw = {str(k): (None if v is None else str(v)) for k, v in row.items()}
    name = _first(row, "SDN_Name", "Name", "Name 1", "Primary Name", "Entity Name")
    subject_type = _first(row, "SDN_Type", "Type", "Subject Type", "Entity Type")
    remarks = _first(row, "Remarks", "Additional Information", "Other Information")
    identifiers_text = " ".join(
        str(v) for v in row.values() if v is not None
    ) + " " + (remarks or "")

    imo_match = IMO_RE.search(identifiers_text)
    mmsi_match = MMSI_RE.search(identifiers_text)

    timestamp = retrieved_at or datetime.now(timezone.utc).isoformat()
    return {
        "record_type": "sanctions_designation",
        "source_id": source_id,
        "jurisdiction": jurisdiction,
        "source_url": source_url,
        "retrieved_at": timestamp,
        "subject": {
            "name": name,
            "authority_subject_type": subject_type,
            "imo": imo_match.group(1) if imo_match else None,
            "mmsi": mmsi_match.group(1) if mmsi_match else None,
        },
        "designation": {
            "programs": _first(row, "Program", "Programs", "Regime"),
            "reference": _first(row, "ent_num", "Unique ID", "Unique Id", "Reference"),
            "remarks": remarks,
        },
        "raw_source_record": raw,
    }
