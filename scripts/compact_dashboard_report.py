"""Compact the published dashboard report without discarding decision-critical evidence."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Mapping


def _pick(source: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    if not isinstance(source, Mapping):
        return {}
    return {key: source[key] for key in keys if key in source and source[key] is not None}


def _compact_sanctions_match(match: Any) -> dict[str, Any]:
    if not isinstance(match, Mapping):
        return {}
    record = match.get("sanctions_record") if isinstance(match.get("sanctions_record"), Mapping) else {}
    subject = record.get("subject") if isinstance(record.get("subject"), Mapping) else {}
    designation = record.get("designation") if isinstance(record.get("designation"), Mapping) else {}
    compact_record = {
        "record_type": record.get("record_type"),
        "source_id": record.get("source_id"),
        "jurisdiction": record.get("jurisdiction"),
        "source_url": record.get("source_url"),
        "retrieved_at": record.get("retrieved_at"),
        "subject": _pick(subject, (
            "name", "authority_subject_type", "imo", "mmsi", "call_sign",
            "vessel_type", "flag",
        )),
        "designation": _pick(designation, ("programs", "reference", "remarks")),
    }
    return {
        "match_tier": match.get("match_tier"),
        "confidence_score": match.get("confidence_score"),
        "matched_fields": match.get("matched_fields", []),
        "sanctions_record": compact_record,
        "evidence_links": match.get("evidence_links", []),
        "human_review_required": match.get("human_review_required", True),
        "notice": match.get("notice"),
    }


def _compact_registry_link(value: Any) -> dict[str, Any]:
    return _pick(value, (
        "status", "match_basis", "gfw_vessel_id", "human_review_required",
        "notice", "source_url",
    ))


def _compact_ais_presence(value: Any) -> dict[str, Any]:
    return _pick(value, (
        "status", "match_basis", "gfw_vessel_id", "mmsi", "imo", "callsign",
        "name", "flag", "vessel_type", "presence_hours", "entry_timestamp",
        "exit_timestamp", "first_transmission", "last_transmission", "source_url",
        "retrieved_at", "coordinate_semantics", "human_review_required", "notice",
    ))


def _compact_vessel(vessel: Any) -> dict[str, Any]:
    if not isinstance(vessel, Mapping):
        return {}
    result = _pick(vessel, (
        "name", "imo", "mmsi", "callsign", "flag", "gfw_vessel_id",
        "triage_score", "triage_components", "triage_score_notice",
        "event_type", "event_id", "event_start", "event_end",
        "latitude", "longitude", "source_url", "retrieved_at",
        "evidence_links", "risk_flags", "confidence_score", "match_tier",
        "screening_status", "human_review_required", "related_events_total",
        "sanctions_matches_total", "brief_status",
    ))
    matches = vessel.get("sanctions_matches")
    result["sanctions_matches"] = [
        _compact_sanctions_match(item) for item in matches if isinstance(item, Mapping)
    ] if isinstance(matches, list) else []
    if isinstance(vessel.get("gfw_registry_link"), Mapping):
        result["gfw_registry_link"] = _compact_registry_link(vessel["gfw_registry_link"])
    if isinstance(vessel.get("gfw_ais_presence"), Mapping):
        result["gfw_ais_presence"] = _compact_ais_presence(vessel["gfw_ais_presence"])
    return result


def _compact_event(event: Any) -> dict[str, Any]:
    if not isinstance(event, Mapping):
        return {}
    result = _pick(event, (
        "start", "end", "id", "type", "record_type", "query_region",
        "source_url", "retrieved_at", "source_dataset", "api_version",
        "query_bbox", "query_start_date", "query_end_date_exclusive",
        "date", "detections", "lat", "lon", "boundingBox",
    ))
    position = event.get("position")
    if isinstance(position, Mapping):
        result["position"] = _pick(position, ("lat", "lon"))
    vessel = event.get("vessel")
    if isinstance(vessel, Mapping):
        result["vessel"] = _pick(vessel, ("id", "name", "imo", "ssvid", "mmsi", "flag", "type", "nextPort"))
    regions = event.get("regions")
    if isinstance(regions, Mapping):
        result["regions"] = _pick(regions, (
            "mpa", "mpaNoTake", "mpaNoTakePartial", "eez", "eez12Nm",
            "rfmo", "fao", "majorFao", "highSeas", "ebsa", "imma",
        ))
    distances = event.get("distances")
    if isinstance(distances, Mapping):
        result["distances"] = _pick(distances, (
            "startDistanceFromShoreKm", "endDistanceFromShoreKm",
            "startDistanceFromPortKm", "endDistanceFromPortKm",
        ))
    gap = event.get("gap")
    if isinstance(gap, Mapping):
        result["gap"] = _pick(gap, (
            "intentionalDisabling", "distanceKm", "durationHours",
            "impliedSpeedKnots", "positions12HoursBeforeSat", "positionsPerDaySatReception",
        ))
        for endpoint in ("offPosition", "onPosition"):
            if isinstance(gap.get(endpoint), Mapping):
                result["gap"][endpoint] = _pick(gap[endpoint], ("lat", "lon"))
    return result


def compact_report(report: Mapping[str, Any]) -> dict[str, Any]:
    """Keep all dashboard-consumed fields and strip bulky raw/duplicated payloads."""
    result = dict(report)
    vessels = report.get("flagged_vessels")
    events = report.get("events")
    result["flagged_vessels"] = [
        _compact_vessel(item) for item in vessels if isinstance(item, Mapping)
    ] if isinstance(vessels, list) else []
    result["events"] = [
        _compact_event(item) for item in events if isinstance(item, Mapping)
    ] if isinstance(events, list) else []
    # Full unresolved payloads and duplicate related-event objects are not consumed by
    # the dashboard; their aggregate counts and source-linked dossier summaries remain.
    result.pop("unresolved_events", None)
    result["dashboard_payload"] = {
        "schema_version": "1.0",
        "flagged_vessels_included": len(result["flagged_vessels"]),
        "events_included": len(result["events"]),
        "raw_authority_fields_removed": True,
        "unresolved_event_details_omitted": True,
        "note": "Compact dashboard view. Source-linked per-vessel dossiers contain the review summaries; source URLs remain available.",
    }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="site/data/latest_report.json")
    parser.add_argument("--output", default="site/data/latest_report.json")
    args = parser.parse_args()
    source = Path(args.input)
    target = Path(args.output)
    report = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(report, Mapping):
        raise SystemExit("Dashboard report root must be a JSON object")
    compacted = compact_report(report)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(compacted, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)
    print(json.dumps({
        "status": "success",
        "input_bytes": source.stat().st_size,
        "output_bytes": target.stat().st_size,
        "flagged_vessels": len(compacted["flagged_vessels"]),
        "events": len(compacted["events"]),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
