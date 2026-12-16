"""Run event-driven sanctions screening and write full vessel dossiers.

Designed for both the bounded AIS workflow and the scheduled maritime pipeline.
Only official-source JSONL snapshots are screened; no paid service is required.
"""
from __future__ import annotations
import argparse, json
from pathlib import Path
from typing import Any
from darkfleet.event_intelligence import (
    _read_jsonl, build_vessel_dossiers, compare_designation_snapshots,
    screen_observed_vessel,
)

SANCTIONS_NAMES = (
    "uk_sanctions_list.jsonl", "ofac_sdn.jsonl", "un_sc_consolidated.jsonl",
    "eu_financial_sanctions.jsonl", "australia_sanctions_vessels.jsonl",
)

def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding="utf-8"))
    return value if isinstance(value, dict) else {}

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sanctions-dir", type=Path, default=Path("data/processed"))
    parser.add_argument("--sanctions-file", action="append", type=Path, default=[])
    parser.add_argument("--ais-jsonl", type=Path)
    parser.add_argument("--events-jsonl", type=Path, default=Path("data/processed/gfw_events.jsonl"))
    parser.add_argument("--identity-jsonl", type=Path)
    parser.add_argument("--satellite-json", type=Path, default=Path("data/processed/gee_verifications.json"))
    parser.add_argument("--snapshot", type=Path, default=Path("site/data/sanctions_snapshot.jsonl"))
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
    diff = compare_designation_snapshots(previous, sanctions)
    args.snapshot.parent.mkdir(parents=True, exist_ok=True)
    with args.snapshot.open("w", encoding="utf-8") as handle:
        for row in sanctions:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    args.diff_output.parent.mkdir(parents=True, exist_ok=True)
    args.diff_output.write_text(json.dumps(diff, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    ais = _read_jsonl(args.ais_jsonl)
    events = _read_jsonl(args.events_jsonl)
    identities = _read_jsonl(args.identity_jsonl)
    satellite_doc = _read_json(args.satellite_json)
    satellite = satellite_doc.get("detections", satellite_doc.get("verifications", []))
    if not isinstance(satellite, list):
        satellite = []

    # Event-triggered screening: every newly supplied AIS position is checked
    # against the current official-source snapshot, not just a sampled subset.
    observation_screenings = [screen_observed_vessel(row, sanctions) for row in ais]
    dossiers = build_vessel_dossiers(track_observations=ais, maritime_events=events,
        sanctions_records=sanctions, identity_observations=identities,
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
        "observation_screenings": observation_screenings,
        "designation_changes": diff,
        "dossier_alerts": dossiers["alerts"],
        "unresolved_evidence": dossiers["unresolved_evidence"],
        "notice": dossiers["notice"],
    }
    args.alerts_output.write_text(json.dumps(alert_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = {
        "status": "success",
        "sanctions_records": len(sanctions),
        "ais_observations_screened": len(observation_screenings),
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
