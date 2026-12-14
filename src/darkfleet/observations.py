"""Validate prepared maritime observations before downstream processing.

This layer checks structural provenance and identifiers. It does not establish
that a source is authoritative or that a reported fact is true.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Mapping
from urllib.parse import urlparse

from .identity import is_valid_imo, normalize_imo


def _valid_timestamp(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None and parsed.utcoffset() is not None


def _valid_source_url(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    parsed = urlparse(value.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def validate_observations(
    observations: Iterable[Any],
) -> dict[str, Any]:
    """Separate structurally acceptable observations from rejected records."""
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for index, item in enumerate(observations):
        reasons: list[str] = []
        if not isinstance(item, Mapping):
            rejected.append({"input_index": index, "reasons": ["record_not_object"]})
            continue

        source_id = item.get("source_id")
        if not isinstance(source_id, str) or not source_id.strip():
            reasons.append("missing_source_id")
        if not _valid_source_url(item.get("source_url")):
            reasons.append("invalid_or_missing_http_source_url")
        if not _valid_timestamp(item.get("observed_at")):
            reasons.append("invalid_or_missing_timezone_aware_observed_at")

        raw_imo = item.get("imo", item.get("vessel_imo"))
        if raw_imo is not None and str(raw_imo).strip():
            imo = normalize_imo(str(raw_imo))
            if not imo or not is_valid_imo(imo):
                reasons.append("invalid_imo")
        else:
            imo = None
            reasons.append("missing_imo_or_vessel_imo")

        if reasons:
            rejected.append({"input_index": index, "reasons": reasons})
            continue

        record = dict(item)
        # Preserve the input key; expose a canonical IMO for downstream consumers.
        record["normalized_imo"] = imo
        accepted.append(record)

    return {
        "schema_version": "1.0",
        "accepted_observations": accepted,
        "rejected_observations": rejected,
        "summary": {
            "input_count": len(accepted) + len(rejected),
            "accepted_count": len(accepted),
            "rejected_count": len(rejected),
        },
        "notice": (
            "Structural validation only. It does not verify source authenticity, "
            "the truth of an observation, legal ownership, or wrongdoing."
        ),
    }
