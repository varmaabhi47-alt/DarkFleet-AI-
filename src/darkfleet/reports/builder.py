"""Deterministic report assembly with explicit vessel-identity eligibility.

Events without a usable vessel identity remain visible as unresolved events.
They are never counted as vessel candidates or silently screened as vessels.
"""
from __future__ import annotations
import json, math, time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from darkfleet.identity_resolution import SanctionsMatcher
from darkfleet.risk_scoring import score_vessel

DISCLAIMER = (
    "All risk flags, identity matches, event records and SAR bright-target indications are "
    "explainable research indicators for human review, not legal determinations or proof of "
    "sanctions evasion. An AIS-gap event is not proof of intentional disabling; gaps can have "
    "multiple causes. Absence of an AIS match is not proof that AIS was disabled."
)

def _read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    rows = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSONL at {path}:{number}: {exc}") from exc
    return rows

def _first(mapping: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        value = mapping.get(key)
        if value is not None and str(value).strip():
            return value
    return None

def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None

def _event_identity(item: Mapping[str, Any]) -> dict[str, Any]:
    """Read GFW v3 vessel fields plus common normalized aliases without guessing."""
    vessel = item.get("vessel")
    vessel = vessel if isinstance(vessel, Mapping) else {}
    identity = {
        "name": _first(vessel, "name", "shipName", "ship_name") or
                _first(item, "shipName", "ship_name", "vesselName", "vessel_name", "name"),
        "imo": _first(vessel, "imo", "IMO") or _first(item, "imo", "IMO", "vessel_imo"),
        "mmsi": _first(vessel, "ssvid", "mmsi", "MMSI") or
                _first(item, "ssvid", "mmsi", "MMSI", "vessel_mmsi"),
        "callsign": _first(vessel, "callsign", "callSign", "call_sign") or
                    _first(item, "callsign", "callSign", "call_sign"),
        "flag": _first(vessel, "flag", "flagCode") or _first(item, "flag", "flag_code"),
        "gfw_vessel_id": _first(vessel, "id", "vesselId", "vessel_id") or
                         _first(item, "vesselId", "vessel_id"),
    }
    return identity

def _position(item: Mapping[str, Any]) -> dict[str, float] | None:
    position = item.get("position")
    if not isinstance(position, Mapping):
        return None
    lat = _number(position.get("lat"))
    lon = _number(position.get("lon"))
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return {"lat": lat, "lon": lon}

def build_report(*, gfw: dict[str, Any] | None = None, gee: dict[str, Any] | None = None,
                 sanctions_files: list[str | Path] | None = None,
                 output: str | Path = "site/data/latest_report.json",
                 source_status: dict[str, Any] | None = None) -> dict[str, Any]:
    statuses = {"gfw": gfw.get("status", "not_run") if gfw else "not_run",
                "gee": gee.get("status", "not_run") if gee else "not_run"}
    if source_status:
        statuses.update(source_status)
    errors = []
    for name, source in (("gfw", gfw), ("gee", gee)):
        if source and source.get("error"):
            errors.append({"source": name, "detail": source["error"]})
        if source and source.get("errors"):
            errors.extend({"source": name, "detail": item} for item in source["errors"])
        if source and source.get("sources"):
            for subname, sub in source["sources"].items():
                if sub.get("error"):
                    errors.append({"source": f"{name}.{subname}", "detail": sub["error"]})
                if sub.get("status") not in {"success", "skipped_missing_credentials"}:
                    statuses[f"{name}.{subname}"] = sub.get("status")

    build_started = time.monotonic()
    records = (gfw or {}).get("records", [])
    print(f"REPORT: received {len(records)} GFW records", flush=True)
    sanctions = []
    for path in sanctions_files or []:
        read_started = time.monotonic()
        loaded = _read_jsonl(path)
        sanctions.extend(loaded)
        print(f"REPORT: loaded {len(loaded)} sanctions rows from {path} in "
              f"{time.monotonic()-read_started:.1f}s (total={len(sanctions)})", flush=True)
    print(f"REPORT: building sanctions identity index for {len(sanctions)} rows", flush=True)
    matcher = SanctionsMatcher(sanctions) if sanctions else None
    print(f"REPORT: sanctions identity index ready in {time.monotonic()-build_started:.1f}s", flush=True)

    flagged: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    seen: set[str] = set()
    eligible = 0
    for item in records:
        if not isinstance(item, Mapping) or item.get("record_type") not in {"encounter", "loitering", "ais_gap", "apparent_fishing", "port_visit", "longline_set", "dark_rendezvous"}:
            continue
        eligible += 1
        identity = _event_identity(item)
        # A GFW internal UUID is retained for traceability, but cannot by itself
        # be matched to IMO/MMSI/name sanctions records.
        has_matchable_identity = any(identity.get(k) for k in ("imo", "mmsi", "name", "callsign"))
        if not has_matchable_identity:
            unresolved.append({
                "event_id": item.get("id"),
                "event_type": item.get("record_type"),
                "event_start": item.get("start"),
                "source_url": item.get("source_url"),
                "retrieved_at": item.get("retrieved_at"),
                "gfw_vessel_id": identity.get("gfw_vessel_id"),
                "position": _position(item),
                "reason": "No IMO, MMSI, vessel name or call sign was supplied by the event record.",
                "screening_status": "not_screened_no_matchable_identity",
                "human_review_required": True,
            })
            continue

        if eligible == 1 or eligible % 25 == 0:
            print(f"REPORT: reviewed {eligible} eligible GFW events; "
                  f"vessel candidates={len(flagged)} unresolved={len(unresolved)}; "
                  f"elapsed={time.monotonic()-build_started:.1f}s", flush=True)

        key = str(identity.get("imo") or identity.get("mmsi") or
                  identity.get("gfw_vessel_id") or identity.get("name") or
                  identity.get("callsign") or item.get("id") or len(flagged))
        position = _position(item)
        matches = matcher.match(identity) if matcher else []
        triage = score_vessel(item.get("record_type", ""), matches)
        candidate = {
            **identity, **triage,
            "event_type": item.get("record_type"),
            "event_id": item.get("id"),
            "event_start": item.get("start"),
            "event_end": item.get("end"),
            "latitude": position["lat"] if position else None,
            "longitude": position["lon"] if position else None,
            "source_url": item.get("source_url"),
            "retrieved_at": item.get("retrieved_at"),
            "sanctions_matches": matches,
            "evidence_links": sorted(set(
                ([item.get("source_url")] if item.get("source_url") else []) +
                [link for match in matches for link in match.get("evidence_links", [])
                 if isinstance(link, str)]
            )),
            "risk_flags": ["potential_sanctions_identity_candidate"] if matches
                          else ["GFW_event_for_human_review"],
            "confidence_score": max([m["confidence_score"] for m in matches], default=None),
            "match_tier": matches[0]["match_tier"] if matches else None,
            "screening_status": "screened_match" if matches else
                                "screened_no_match_in_supplied_sources",
            "human_review_required": True,
        }
        if key in seen:
            # Preserve each event as evidence on the existing vessel candidate.
            existing = next((v for v in flagged if str(v.get("imo") or v.get("mmsi") or
                            v.get("gfw_vessel_id") or v.get("name") or v.get("callsign") or
                            v.get("event_id")) == key), None)
            if existing is not None:
                existing.setdefault("related_events", []).append({
                    "event_id": item.get("id"), "event_type": item.get("record_type"),
                    "event_start": item.get("start"), "source_url": item.get("source_url")
                })
            continue
        seen.add(key)
        flagged.append(candidate)

    print(f"REPORT: identity review finished; vessel_candidates={len(flagged)} "
          f"unresolved_events={len(unresolved)} elapsed={time.monotonic()-build_started:.1f}s",
          flush=True)
    verifications = (gee or {}).get("verifications", [])
    match_count = sum(len(v.get("sanctions_matches", [])) for v in flagged)
    report = {
        "schema_version": "1.1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pipeline_status": {
            "overall": "partial" if errors or any(
                v not in {"success", "success_no_candidates", "not_run", "skipped_missing_credentials"}
                for v in statuses.values()) else "success",
            "sources": statuses,
            "errors": errors,
            "source_counts": {
                "gfw_records": len(records),
                "eligible_gfw_events": eligible,
                "identified_vessel_candidates": len(flagged),
                "unresolved_events": len(unresolved),
                "sanctions_records": len(sanctions),
                "sanctions_match_candidates": match_count,
                "gee_chips": len(verifications),
            },
        },
        "events": records,
        "flagged_vessels": flagged,
        "unresolved_events": unresolved,
        "screening_summary": {
            "events_received": len(records),
            "eligible_events": eligible,
            "vessel_candidates_screened": len(flagged),
            "unresolved_events_not_screened": len(unresolved),
            "sanctions_match_candidates": match_count,
            "note": "Zero matches means no candidate was found in the supplied records; it does not establish that a vessel is not designated.",
        },
        "sar_verifications": verifications,
        "disclaimer": DISCLAIMER,
        "research_use": "GFW and Google Earth Engine integrations are intended for eligible non-commercial research use; users must review current provider terms and quotas.",
    }
    target = Path(output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report
