"""Build an auditable vessel investigation from stored AIS and sanctions JSONL.

Only exact MMSI matches are treated as identifier matches. Name-only similarities
are separated as review candidates and never presented as sanctions matches.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

from .identity import is_valid_imo, normalize_imo, normalize_vessel_name
from .identity_history import build_vessel_history
from .ais import detect_ais_track_anomalies


def build_vessel_investigation(
    mmsi: str,
    track: Iterable[Mapping[str, Any]],
    sanctions_records: Iterable[Mapping[str, Any]] = (),
    *,
    imo: str | None = None,
    identity_observations: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    if not (isinstance(mmsi, str) and mmsi.isdigit() and len(mmsi) == 9 and mmsi != "000000000"):
        raise ValueError("MMSI must be a valid nine-digit string")

    normalized_imo = normalize_imo(imo) if imo else None
    if imo and (not normalized_imo or not is_valid_imo(normalized_imo)):
        raise ValueError("IMO must be a valid seven-digit IMO number with a correct check digit")

    observations = [dict(row) for row in track if str(row.get("mmsi", "")) == mmsi]
    observations.sort(key=lambda row: str(row.get("timestamp", "")))
    latest = observations[-1] if observations else None
    names = {
        normalized
        for normalized in (normalize_vessel_name(row.get("vessel_name")) for row in observations)
        if normalized
    }

    identity_rows = []
    if normalized_imo:
        identity_rows = [
            dict(row) for row in identity_observations
            if normalize_imo(str(row.get("imo", ""))) == normalized_imo
        ]
    identity_history = (
        build_vessel_history(identity_rows) if normalized_imo and identity_rows
        else {
            "vessels": [], "rejected_observations": [],
            "summary": {"vessels_with_valid_imo": 0, "accepted_observations": 0,
                        "rejected_observations": 0, "reported_changes_requiring_review": 0},
            "notice": "No identity-history observations supplied for this IMO.",
        }
    )
    track_screening = detect_ais_track_anomalies(observations)

    exact_matches: list[dict[str, Any]] = []
    name_candidates: list[dict[str, Any]] = []
    for index, record in enumerate(sanctions_records):
        if not isinstance(record, Mapping):
            continue
        subject = record.get("subject")
        if not isinstance(subject, Mapping):
            continue
        record_mmsi = subject.get("mmsi")
        if record_mmsi is not None and str(record_mmsi).strip() == mmsi:
            exact_matches.append({
                "match_type": "exact_mmsi",
                "confidence": "strong_identifier_match",
                "human_review_required": True,
                "source_id": record.get("source_id"),
                "jurisdiction": record.get("jurisdiction"),
                "source_url": record.get("source_url"),
                "retrieved_at": record.get("retrieved_at"),
                "subject": dict(subject),
                "designation": record.get("designation"),
                "record_index": index,
            })
            continue

        authority_type = str(subject.get("authority_subject_type") or "").strip().casefold()
        if authority_type not in {"vessel", "ship"}:
            continue
        candidate_name = normalize_vessel_name(subject.get("name"))
        if candidate_name and candidate_name in names:
            name_candidates.append({
                "match_type": "name_only_candidate",
                "confidence": "low",
                "human_review_required": True,
                "not_a_sanctions_match": True,
                "reason": "Name similarity alone cannot establish vessel identity.",
                "source_id": record.get("source_id"),
                "jurisdiction": record.get("jurisdiction"),
                "source_url": record.get("source_url"),
                "retrieved_at": record.get("retrieved_at"),
                "subject": dict(subject),
                "designation": record.get("designation"),
                "record_index": index,
            })

    return {
        "schema_version": "1.0",
        "vessel_query": {"mmsi": mmsi, "imo": normalized_imo},
        "track": {
            "observation_count": len(observations),
            "first_observed_at": observations[0].get("timestamp") if observations else None,
            "last_observed_at": latest.get("timestamp") if latest else None,
            "latest_reported_position": (
                {
                    "latitude": latest.get("latitude"),
                    "longitude": latest.get("longitude"),
                    "position_timestamp": latest.get("timestamp"),
                    "received_at": latest.get("received_at"),
                    "source_id": latest.get("source_id"),
                    "source_url": latest.get("source_url"),
                } if latest else None
            ),
            "observations": observations,
        },
        "ais_track_screening": track_screening,
        "identity_history": identity_history,
        "sanctions_screening": {
            "exact_identifier_matches": exact_matches,
            "name_only_review_candidates": name_candidates,
            "exact_match_count": len(exact_matches),
            "name_candidate_count": len(name_candidates),
            "screening_scope": "Only supplied JSONL records were checked; absence of a match is not proof of non-designation.",
        },
        "human_review_required": bool(
            exact_matches or name_candidates or track_screening["summary"]["anomaly_count"]
            or identity_history["summary"]["reported_changes_requiring_review"]
        ),
        "notice": (
            "AIS reports are source-reported observations, not verified positions. "
            "Exact MMSI matches require review and source validation. Name-only candidates "
            "are not sanctions matches. This report is not a legal determination."
        ),
    }
