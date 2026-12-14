"""Conservative normalization and anomaly screening for decoded AIS JSONL.

This module does not decode raw NMEA/AIVDM sentences and does not establish
that an AIS position is true. It expects already-decoded AIS message objects.
"""
from __future__ import annotations

from datetime import datetime
from math import asin, cos, radians, sin, sqrt
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit

from .identity import is_valid_imo, normalize_imo

EARTH_RADIUS_NM = 3440.065


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def _is_http_url(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = urlsplit(value.strip())
        # Accessing .port also validates malformed port syntax.
        _ = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme.lower() in {"http", "https"}
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
    )


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result


def _distance_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = radians(lat1), radians(lat2)
    dp, dl = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_NM * asin(min(1.0, sqrt(a)))


def normalize_ais_observations(records: Iterable[Any]) -> dict[str, Any]:
    """Normalize decoded AIS records, retaining raw input and rejection reasons."""
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for index, raw in enumerate(records):
        if not isinstance(raw, Mapping):
            rejected.append({"input_index": index, "reasons": ["record_not_object"]})
            continue
        reasons: list[str] = []
        mmsi_raw = str(raw.get("mmsi", "")).strip()
        if not (mmsi_raw.isdigit() and len(mmsi_raw) == 9 and mmsi_raw != "000000000"):
            reasons.append("invalid_mmsi")

        lat = _number(raw.get("latitude", raw.get("lat")))
        lon = _number(raw.get("longitude", raw.get("lon")))
        if lat is None or not -90 <= lat <= 90:
            reasons.append("invalid_latitude")
        if lon is None or not -180 <= lon <= 180:
            reasons.append("invalid_longitude")

        position_time = _parse_time(raw.get("timestamp", raw.get("position_timestamp")))
        if position_time is None:
            reasons.append("invalid_or_missing_timezone_aware_timestamp")

        source_id = raw.get("source_id")
        if not isinstance(source_id, str) or not source_id.strip():
            reasons.append("missing_source_id")
        source_url = raw.get("source_url")
        if not _is_http_url(source_url):
            reasons.append("missing_or_invalid_source_url")

        sog = _number(raw.get("sog", raw.get("speed_over_ground")))
        if sog is not None and not 0 <= sog <= 102.3:
            reasons.append("speed_over_ground_out_of_range")
        cog = _number(raw.get("cog", raw.get("course_over_ground")))
        if cog is not None and not 0 <= cog <= 360:
            reasons.append("course_over_ground_out_of_range")

        received_value = raw.get("received_at")
        received_time = _parse_time(received_value)
        if received_value not in (None, "") and received_time is None:
            reasons.append("invalid_received_at_timestamp")
        if reasons:
            rejected.append({"input_index": index, "reasons": reasons})
            continue

        latency_seconds = None
        if received_time is not None:
            latency_seconds = (received_time - position_time).total_seconds()
        latency_status = (
            "clock_skew_or_future_position_timestamp"
            if latency_seconds is not None and latency_seconds < 0
            else "measured" if latency_seconds is not None else "not_available"
        )

        imo_raw = raw.get("imo", raw.get("imo_number"))
        normalized_imo = normalize_imo(str(imo_raw)) if imo_raw not in (None, "") else None
        imo_status = (
            "not_provided" if imo_raw in (None, "")
            else "valid" if normalized_imo and is_valid_imo(normalized_imo)
            else "invalid_or_bad_check_digit"
        )

        accepted.append({
            "mmsi": mmsi_raw,
            "imo": normalized_imo if imo_status == "valid" else None,
            "imo_status": imo_status,
            "timestamp": position_time.isoformat(),
            "received_at": received_time.isoformat() if received_time else None,
            "source_id": source_id.strip(),
            "source_url": source_url,
            "source_record_id": raw.get("source_record_id"),
            "latitude": lat,
            "longitude": lon,
            "sog_knots": sog,
            "cog_degrees": cog,
            "heading_degrees": _number(raw.get("heading")),
            "navigation_status": raw.get("navigation_status"),
            "message_type": raw.get("message_type", raw.get("ais_message_type")),
            "vessel_name": raw.get("vessel_name", raw.get("name")),
            "latency_seconds": latency_seconds,
            "latency_status": latency_status,
            "raw": dict(raw),
        })

    # Retain duplicate records for audit, but make exact repeats explicit.
    seen_duplicate_keys: set[tuple[Any, ...]] = set()
    duplicate_count = 0
    for row in accepted:
        duplicate_key = (
            row["mmsi"], row["timestamp"], row["latitude"], row["longitude"],
            row["source_id"], row["source_record_id"],
        )
        row["duplicate_observation"] = duplicate_key in seen_duplicate_keys
        if row["duplicate_observation"]:
            duplicate_count += 1
        seen_duplicate_keys.add(duplicate_key)

    accepted.sort(key=lambda row: (row["mmsi"], row["timestamp"], row["source_id"]))
    return {
        "schema_version": "1.0",
        "observations": accepted,
        "rejected_observations": rejected,
        "summary": {
            "input_count": len(accepted) + len(rejected),
            "accepted_count": len(accepted),
            "rejected_count": len(rejected),
            "duplicate_count": duplicate_count,
            "clock_skew_count": sum(
                row["latency_status"] == "clock_skew_or_future_position_timestamp"
                for row in accepted
            ),
        },
        "notice": "AIS positions are source-reported signals, not verified vessel locations.",
    }


def detect_ais_track_anomalies(
    observations: Iterable[Mapping[str, Any]],
    *,
    gap_hours: float = 6.0,
    max_speed_knots: float = 60.0,
) -> dict[str, Any]:
    """Flag long reporting gaps and physically implausible position transitions."""
    if gap_hours <= 0 or max_speed_knots <= 0:
        raise ValueError("gap_hours and max_speed_knots must be positive")

    tracks: dict[str, list[tuple[datetime, Mapping[str, Any]]]] = {}
    for row in observations:
        parsed = _parse_time(row.get("timestamp"))
        mmsi = str(row.get("mmsi", "")).strip()
        lat, lon = _number(row.get("latitude")), _number(row.get("longitude"))
        if parsed is None or not mmsi or lat is None or lon is None:
            continue
        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
            continue
        tracks.setdefault(mmsi, []).append((parsed, row))

    anomalies: list[dict[str, Any]] = []
    for mmsi, track in sorted(tracks.items()):
        track.sort(key=lambda item: item[0])
        for (time_a, a), (time_b, b) in zip(track, track[1:]):
            elapsed_hours = (time_b - time_a).total_seconds() / 3600
            if elapsed_hours <= 0:
                continue
            base = {
                "mmsi": mmsi,
                "from_timestamp": time_a.isoformat(),
                "to_timestamp": time_b.isoformat(),
                "from_source_id": a.get("source_id"),
                "to_source_id": b.get("source_id"),
                "from_source_url": a.get("source_url"),
                "to_source_url": b.get("source_url"),
                "human_review_required": True,
            }
            if elapsed_hours > gap_hours:
                anomalies.append({
                    **base, "anomaly_type": "ais_reporting_gap",
                    "gap_hours": round(elapsed_hours, 3),
                    "threshold_hours": gap_hours,
                    "interpretation": "reporting_gap_requires_context",
                })
            distance = _distance_nm(
                float(a["latitude"]), float(a["longitude"]),
                float(b["latitude"]), float(b["longitude"]),
            )
            speed = distance / elapsed_hours
            if speed > max_speed_knots:
                anomalies.append({
                    **base, "anomaly_type": "implausible_position_transition",
                    "distance_nm": round(distance, 3),
                    "elapsed_hours": round(elapsed_hours, 3),
                    "implied_speed_knots": round(speed, 3),
                    "threshold_knots": max_speed_knots,
                    "interpretation": "position_or_identity_data_requires_verification",
                })

    return {
        "schema_version": "1.0",
        "anomalies": anomalies,
        "summary": {
            "vessels_observed": len(tracks),
            "anomaly_count": len(anomalies),
            "reporting_gaps": sum(a["anomaly_type"] == "ais_reporting_gap" for a in anomalies),
            "implausible_transitions": sum(a["anomaly_type"] == "implausible_position_transition" for a in anomalies),
        },
        "notice": (
            "Flags are screening indicators, not proof of AIS manipulation or wrongdoing. "
            "Gaps may result from coverage, equipment, reception, weather, or legitimate operations."
        ),
    }
