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


def _envelope(
    row: Mapping[str, Any],
    *,
    source_id: str,
    jurisdiction: str,
    source_url: str,
    retrieved_at: str | None,
    name: str | None,
    subject_type: str | None,
    reference: str | None,
    programs: str | None,
    remarks: str | None,
    imo_value: str | None = None,
) -> dict[str, Any]:
    raw = {str(k): (None if v is None else str(v)) for k, v in row.items()}
    identifiers_text = " ".join(str(v) for v in row.values() if v is not None)
    identifiers_text += " " + (remarks or "") + " " + (imo_value or "")
    imo_match = IMO_RE.search(identifiers_text)
    mmsi_match = MMSI_RE.search(identifiers_text)
    imo = (imo_value or "").strip() or (imo_match.group(1) if imo_match else None)
    if imo:
        imo = re.sub(r"^IMO\s*", "", imo, flags=re.IGNORECASE).strip()
        if not re.fullmatch(r"\d{7}", imo):
            imo = None

    return {
        "record_type": "sanctions_designation",
        "source_id": source_id,
        "jurisdiction": jurisdiction,
        "source_url": source_url,
        "retrieved_at": retrieved_at or datetime.now(timezone.utc).isoformat(),
        "subject": {
            "name": name,
            "authority_subject_type": subject_type,
            "imo": imo,
            "mmsi": mmsi_match.group(1) if mmsi_match else None,
        },
        "designation": {
            "programs": programs,
            "reference": reference,
            "remarks": remarks,
        },
        "raw_source_record": raw,
    }


def normalize_csv_row(
    row: Mapping[str, Any],
    *,
    source_id: str,
    jurisdiction: str,
    source_url: str,
    retrieved_at: str | None = None,
) -> dict[str, Any]:
    """Generic headered-CSV envelope; does not infer a vessel from a name."""
    return _envelope(
        row,
        source_id=source_id,
        jurisdiction=jurisdiction,
        source_url=source_url,
        retrieved_at=retrieved_at,
        name=_first(row, "SDN_Name", "Name", "Name 1", "Primary Name", "Entity Name"),
        subject_type=_first(row, "SDN_Type", "Type", "Subject Type", "Entity Type"),
        reference=_first(row, "ent_num", "Unique ID", "Unique Id", "Reference"),
        programs=_first(row, "Program", "Programs", "Regime", "Regime Name"),
        remarks=_first(row, "Remarks", "Additional Information", "Other Information"),
    )


def normalize_uk_row(
    row: Mapping[str, Any],
    *,
    source_url: str,
    retrieved_at: str | None = None,
) -> dict[str, Any]:
    """Normalize one row from the official UK Sanctions List CSV."""
    # Current UKSL exports use "Type of entity"; retain compatibility with
    # older exports that used "Individual, Entity, Ship".
    subject_type = _first(row, "Type of entity", "Individual, Entity, Ship")
    is_ship = (subject_type or "").strip().lower() in {"ship", "vessel"}
    name = _first(row, "Name 6", "Name 1", "Name")
    if not is_ship:
        # Name 6 is a surname for individual records, not a complete name.
        name = " ".join(
            value for value in (
                _first(row, "Name 1"), _first(row, "Name 2"),
                _first(row, "Name 3"), _first(row, "Name 4"),
                _first(row, "Name 5"), _first(row, "Name 6"),
            ) if value
        ) or name

    remarks_parts = [
        _first(row, "Other Information"),
        _first(row, "UK Statement of Reasons"),
    ]
    remarks = " | ".join(value for value in remarks_parts if value) or None
    record = _envelope(
        row,
        source_id="uk_sanctions_list",
        jurisdiction="GB",
        source_url=source_url,
        retrieved_at=retrieved_at,
        name=name,
        subject_type=subject_type,
        reference=_first(row, "Unique ID"),
        programs=_first(row, "Regime Name"),
        remarks=remarks,
        imo_value=_first(row, "IMO number") if is_ship else None,
    )
    record["designation"].update({
        "designation_source": _first(row, "Designation source"),
        "sanctions_imposed": _first(row, "Sanctions Imposed"),
        "date_designated": _first(row, "Date Designated"),
        "last_updated": _first(row, "Last Updated"),
        "statement_of_reasons": _first(row, "UK Statement of Reasons"),
    })
    record["subject"].update({
        "flag_current_believed": _first(row, "Current believed flag of ship") if is_ship else None,
        "previous_flags": _first(row, "Previous flags") if is_ship else None,
        "vessel_type": _first(row, "Type of ship") if is_ship else None,
        "current_owner_operator": _first(row, "Current owner/operator (s)") if is_ship else None,
        "previous_owner_operator": _first(row, "Previous owner/operator (s)") if is_ship else None,
        "gross_tonnage": _first(row, "Tonnage of ship") if is_ship else None,
        "length_overall": _first(row, "Length of ship") if is_ship else None,
        "year_built": _first(row, "Year Built") if is_ship else None,
    })
    return record
