"""Run event-driven sanctions screening and write full vessel dossiers.

Designed for both the bounded AIS workflow and the scheduled maritime pipeline.
Only official-source JSONL snapshots are screened; no paid service is required.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
from typing import Any
from datetime import datetime, timezone
from darkfleet.event_intelligence import (
    _read_jsonl, build_vessel_dossiers, compare_designation_snapshots,
    screen_observed_vessel,
)

from darkfleet.identity import is_valid_imo, normalize_imo
from darkfleet.identity_resolution import SanctionsMatcher

SANCTIONS_NAMES = (
    "uk_sanctions_list.jsonl", "ofac_sdn.jsonl", "un_sc_consolidated.jsonl",
    "eu_financial_sanctions.jsonl", "australia_sanctions_vessels.jsonl",
)

def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    return value if isinstance(value, dict) else {}

def _gfw_registry_observations(path: Path) -> list[dict[str, Any]]:
    """Extract only explicitly labelled owner/operator fields from GFW registry payloads."""
    if not path.exists():
        return []
    doc = json.loads(path.read_text(encoding="utf-8"))
    records = doc.get("vessel_records", []) if isinstance(doc, dict) else []
    output = []
    relation_keys = {
        "owner": "owner", "registeredowner": "owner", "registered_owner": "owner",
        "operator": "operator", "shipoperator": "operator", "ship_operator": "operator",
        "manager": "manager", "shipmanager": "manager", "ship_manager": "manager",
    }
    for record in records:
        if not isinstance(record, dict):
            continue
        raw = record.get("raw_entry") if isinstance(record.get("raw_entry"), dict) else {}
        identity_rows = []
        for key in ("selfReportedInfo", "registryInfo"):
            value = raw.get(key, [])
            if isinstance(value, list):
                identity_rows.extend(x for x in value if isinstance(x, dict))
        imos = {str(x.get("imo") or x.get("imoNumber") or x.get("imo_number") or "").strip()
                for x in identity_rows}
        imos = {x for x in imos if len(x) == 7 and x.isdigit()}
        if len(imos) != 1:
            continue
        imo = next(iter(imos))
        source_url = record.get("source_url") or "https://globalfishingwatch.org/"
        observed_at = record.get("retrieved_at") or doc.get("retrieved_at")
        if not observed_at:
            continue
        def visit(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    rel = relation_keys.get(str(key).casefold().replace("-", "").replace(" ", ""))
                    if rel:
                        values = value if isinstance(value, list) else [value]
                        for party in values:
                            if isinstance(party, str) and party.strip():
                                output.append({"imo": imo, rel: party.strip(),
                                    "observed_at": observed_at, "source_id": "gfw_vessel_registry",
                                    "source_url": source_url, "source_record_id": record.get("id")})
                            elif isinstance(party, dict):
                                name = party.get("name") or party.get("companyName") or party.get("legalName")
                                if name:
                                    output.append({"imo": imo, rel: str(name),
                                        "observed_at": observed_at, "source_id": "gfw_vessel_registry",
                                        "source_url": source_url, "source_record_id": record.get("id")})
                    if isinstance(value, (dict, list)):
                        visit(value)
            elif isinstance(node, list):
                for value in node:
                    visit(value)
        visit(raw)
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sanctions-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--sanctions-file", action="append", type=Path, default=[])
    parser.add_argument("--ais-jsonl", type=Path)
    parser.add_argument("--events-jsonl", type=Path, default=Path("data/processed/gfw_events.jsonl"))
    parser.add_argument("--identity-jsonl", type=Path)
    parser.add_argument("--gfw-intelligence-json", type=Path, default=Path("data/processed/gfw_vessel_intelligence.json"))
    parser.add_argument("--satellite-json", type=Path, default=Path("data/processed/gee_verifications.json"))
    parser.add_argument("--snapshot", type=Path, default=Path(".darkfleet_state/sanctions_snapshot.jsonl"))
    parser.add_argument("--observed-vessels-state", type=Path, default=Path(".darkfleet_state/observed_vessels.jsonl"))
    parser.add_argument("--output-dir", type=Path, default=Path("site/data/dossiers"))
    parser.add_argument("--alerts-output", type=Path, default=Path("site/data/intelligence_alerts.json"))
    parser.add_argument("--diff-output", type=Path, default=Path("site/data/sanctions_changes.json"))
    args = parser.parse_args()

    sanctions_paths = list(args.sanctions_file)
    if not sanctions_paths:
        sanctions_paths = [args.sanctions_dir / name for name in SANCTIONS_NAMES
                           if (args.sanctions_dir / name).exists()]
    sanctions = []
    for path in sanctions_paths:
        sanctions.extend(_read_jsonl(path))

    previous = _read_jsonl(args.snapshot)
    now = datetime.now(timezone.utc)
    fresh_by_source = {}
    stale_sources = {}
    for row in sanctions:
        source_id = str(row.get("source_id") or "unknown")
        try:
            parsed = datetime.fromisoformat(str(row.get("retrieved_at")).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError("timezone missing")
            age_hours = (now - parsed.astimezone(timezone.utc)).total_seconds() / 3600
        except (TypeError, ValueError):
            age_hours = float("inf")
        if age_hours <= 36:
            fresh_by_source.setdefault(source_id, []).append(row)
        else:
            stale_sources[source_id] = round(age_hours, 1)
    fresh_source_ids = set(fresh_by_source)
    comparable_previous = [row for row in previous
        if str(row.get("source_id") or "unknown") in fresh_source_ids]
    fresh_records = [row for rows in fresh_by_source.values() for row in rows]
    if fresh_records:
        diff = compare_designation_snapshots(comparable_previous, fresh_records)
        diff["comparison_status"] = "complete_for_fresh_sources" if not stale_sources else "partial_fresh_sources_only"
    else:
        diff = {"checked_at": now.isoformat(), "trigger": "sanctions_designation_snapshot_changed",
            "added_count": 0, "changed_count": 0, "removed_count": 0,
            "added": [], "changed": [], "removed": [], "human_review_required": False,
            "comparison_status": "unavailable_no_fresh_sanctions_sources",
            "notice": "No fresh sanctions source was available; no clearance or no-change conclusion is made."}
    diff["stale_or_missing_sources"] = stale_sources
    diff["comparison_scope"] = "Only sources successfully retrieved within 36 hours are compared; stale or missing sources are carried forward and never interpreted as removals."
    carried = [row for row in previous
        if str(row.get("source_id") or "unknown") not in fresh_source_ids]
    snapshot_rows = fresh_records + carried
    if fresh_records:
        args.snapshot.parent.mkdir(parents=True, exist_ok=True)
        with args.snapshot.open("w", encoding="utf-8") as handle:
            for row in snapshot_rows:
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    sanctions_for_screening = snapshot_rows\n    args.diff_output.parent.mkdir(parents=True, exist_ok=True)
    args.diff_output.write_text(json.dumps(diff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ais = _read_jsonl(args.ais_jsonl)
    # Persist vessel identifiers and observation provenance only. Raw positions
    # remain in short-lived workflow artifacts and are not committed to the repo.
    registry_rows = _read_jsonl(args.observed_vessels_state)
    registry = {}
    for row in registry_rows:
        imo = normalize_imo(str(row.get("imo") or ""))
        mmsi = str(row.get("mmsi") or "")
        key = f"IMO:{imo}" if imo and is_valid_imo(imo) else f"MMSI:{mmsi}" if len(mmsi) == 9 and mmsi.isdigit() and mmsi != "000000000" else None
        if key:
            registry[key] = row
    for row in ais:
        imo = normalize_imo(str(row.get("imo") or ""))
        mmsi = str(row.get("mmsi") or "")
        key = f"IMO:{imo}" if imo and is_valid_imo(imo) else f"MMSI:{mmsi}" if len(mmsi) == 9 and mmsi.isdigit() and mmsi != "000000000" else None
        if not key:
            continue
        observed_at = row.get("timestamp")
        current = registry.get(key, {})
        record = dict(current)
        for field in ("imo", "mmsi", "vessel_name", "callsign", "flag", "source_id", "source_url"):
            if row.get(field) not in (None, ""):
                record[field] = row[field]
        record["name"] = record.get("vessel_name") or record.get("name")
        record["first_observed_at"] = current.get("first_observed_at") or observed_at
        old_time = str(current.get("last_observed_at") or "")
        if observed_at and (not old_time or str(observed_at) > old_time):
            record["last_observed_at"] = observed_at
        record["observation_count"] = int(current.get("observation_count", 0)) + 1
        registry[key] = record
    observed_registry = list(registry.values())
    if ais:
        args.observed_vessels_state.parent.mkdir(parents=True, exist_ok=True)
        with args.observed_vessels_state.open("w", encoding="utf-8") as handle:
            for row in sorted(observed_registry, key=lambda x: str(x.get("imo") or x.get("mmsi") or "")):
                handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    events = _read_jsonl(args.events_jsonl)
    identities = _read_jsonl(args.identity_jsonl)
    identities.extend(_gfw_registry_observations(args.gfw_intelligence_json))
    # UK vessel records explicitly publish current and previous owner/operator.
    # Preserve that combined role; never guess whether it is owner or operator.
    for record in sanctions:
        subject = record.get("subject") if isinstance(record.get("subject"), dict) else {}
        imo = str(subject.get("imo") or "")
        if len(imo) != 7 or not imo.isdigit():
            continue
        current_party = subject.get("current_owner_operator")
        previous_party = subject.get("previous_owner_operator")
        if current_party or previous_party:
            identities.append({
                "imo": imo, "reported_owner_operator": current_party,
                "previous_reported_owner_operator": previous_party,
                "observed_at": record.get("retrieved_at"),
                "source_id": record.get("source_id"),
                "source_url": record.get("source_url"),
                "source_record_id": (record.get("designation") or {}).get("reference"),
            })
    satellite_doc = _read_json(args.satellite_json)
    satellite = satellite_doc.get("detections", [])
    if not satellite and satellite_doc.get("type") == "FeatureCollection":
        satellite = []
        for feature in satellite_doc.get("features", []):
            if isinstance(feature, dict):
                props = feature.get("properties") if isinstance(feature.get("properties"), dict) else {}
                geometry = feature.get("geometry") if isinstance(feature.get("geometry"), dict) else {}
                satellite.append({"candidate_id": props.get("candidate_id"),
                    "geometry": geometry, "properties": props,
                    "source_id": "sentinel1_cfar_candidate",
                    "source_url": props.get("source_url") or "https://documentation.dataspace.copernicus.eu/",
                    "detection_status": "algorithmic_candidate_not_verified"})
    if not isinstance(satellite, list):
        satellite = []

    # Event-triggered screening: every newly supplied AIS position is checked
    # against the current official-source snapshot, not just a sampled subset.
    matcher = SanctionsMatcher(sanctions_for_screening)
    designation_changed = bool(diff.get("added_count") or diff.get("changed_count") or diff.get("removed_count"))
    if designation_changed:
        observation_screenings = [screen_observed_vessel(row, sanctions_for_screening, matcher=matcher,
            trigger="designation_snapshot_changed") for row in observed_registry]
    else:
        observation_screenings = [screen_observed_vessel(row, sanctions_for_screening, matcher=matcher)
            for row in ais]
    dossiers = build_vessel_dossiers(track_observations=ais, maritime_events=events,
        observed_vessels=observed_registry,
        sanctions_records=sanctions_for_screening, identity_observations=identities,
        satellite_detections=satellite)

    args.output_dir.mkdir(parents=True, exist_ok=True)
    for dossier in dossiers["dossiers"]:
        key = dossier["vessel_key"].replace(":", "_")
        (args.output_dir / f"{key}.json").write_text(
            json.dumps(dossier, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.alerts_output.parent.mkdir(parents=True, exist_ok=True)
    alert_doc = {
        "generated_at": dossiers["generated_at"],
        "observation_screening_count": len(observation_screenings),
        "designation_change_triggered_rescreen": designation_changed,
        "observed_vessel_registry_count": len(observed_registry),
        "observation_screenings": observation_screenings,\n        "sanctions_snapshot_status": {"fresh_sources": sorted(fresh_source_ids), "stale_or_missing_sources": stale_sources, "records_used_for_screening": len(sanctions_for_screening), "comparison_status": diff.get("comparison_status")},
        "designation_changes": diff,
        "dossier_alerts": dossiers["alerts"],
        "unresolved_evidence": dossiers["unresolved_evidence"],
        "notice": dossiers["notice"],
    }
    args.alerts_output.write_text(json.dumps(alert_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {
        "status": "success",
        "sanctions_records": len(sanctions_for_screening),\n        "fresh_sanctions_records": len(fresh_records),
        "fresh_sanctions_sources": sorted(fresh_source_ids),
        "stale_or_missing_sanctions_sources": stale_sources,
        "designation_comparison_status": diff.get("comparison_status", "unknown"),
        "fresh_sanctions_sources": sorted(fresh_source_ids),
        "stale_or_missing_sanctions_sources": stale_sources,
        "fresh_sanctions_sources": sorted(fresh_source_ids),
        "stale_or_missing_sanctions_sources": stale_sources,
        "ais_observations_screened": len(ais),
        "known_vessels_in_registry": len(observed_registry),
        "vessels_rescreened_for_designation_change": len(observation_screenings) if designation_changed else 0,
        "maritime_events_read": len(events),
        "dossiers_written": dossiers["dossier_count"],
        "alerts_written": dossiers["alert_count"],
        "designation_added": diff["added_count"],
        "designation_changed": diff["changed_count"],
        "designation_removed": diff["removed_count"],
        "output_dir": str(args.output_dir),
        "alerts_output": str(args.alerts_output),
        "notice": "A clean screen means no match in the supplied snapshot, not legal clearance. AIS gaps and satellite candidates are not proof of wrongdoing.",
    }
    print(json.dumps(summary, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
