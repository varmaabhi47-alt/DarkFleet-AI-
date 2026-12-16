"""Event-driven vessel screening and explainable investigation dossier assembly.

This module is deterministic: it never treats an owner-name resemblance, an AIS
gap, an encounter, or a satellite catalogue overlap as proof of identity or
wrongdoing. Every alert carries its evidence and source limitations.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

from .ais import detect_ais_track_anomalies
from .identity import is_valid_imo, normalize_imo
from .identity_graph import build_relationship_graph
from .identity_history import build_vessel_history
from .identity_resolution import SanctionsMatcher


VESSEL_EVENTS = {
    "ais_gap": "AIS reporting-gap event",
    "gap": "AIS reporting-gap event",
    "encounter": "vessel encounter event",
    "loitering": "loitering event",
    "dark_rendezvous": "dark-rendezvous candidate event",
}
NON_PROOF = (
    "Research indicator only. This is not proof of sanctions evasion, AIS disabling, "
    "beneficial ownership, a physical vessel detection, or wrongdoing. Verify primary "
    "authority records, source coverage, identity and operational context."
)


def _time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None


def _identity(item: Mapping[str, Any]) -> dict[str, Any]:
    vessel = item.get("vessel") if isinstance(item.get("vessel"), Mapping) else {}
    pos = item.get("position") if isinstance(item.get("position"), Mapping) else {}
    return {
        "imo": item.get("imo") or item.get("vessel_imo") or vessel.get("imo") or vessel.get("IMO"),
        "mmsi": item.get("mmsi") or item.get("ssvid") or item.get("vessel_mmsi") or vessel.get("ssvid") or vessel.get("mmsi"),
        "name": item.get("name") or item.get("ship_name") or item.get("shipName") or vessel.get("name") or vessel.get("shipName"),
        "callsign": item.get("callsign") or item.get("call_sign") or vessel.get("callsign") or vessel.get("callSign"),
        "flag": item.get("flag") or item.get("flag_code") or vessel.get("flag"),
        "gfw_vessel_id": item.get("vessel_id") or item.get("vesselId") or vessel.get("id"),
        "latitude": item.get("latitude", pos.get("lat")),
        "longitude": item.get("longitude", pos.get("lon")),
    }


def _key(identity: Mapping[str, Any]) -> str | None:
    imo = normalize_imo(str(identity.get("imo") or ""))
    if imo and is_valid_imo(imo):
        return f"IMO:{imo}"
    mmsi = str(identity.get("mmsi") or "").strip()
    if len(mmsi) == 9 and mmsi.isdigit() and mmsi != "000000000":
        return f"MMSI:{mmsi}"
    return None


def _read_jsonl(path: str | Path | None) -> list[dict[str, Any]]:
    if not path or not Path(path).exists():
        return []
    rows = []
    for line_no, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            raise ValueError(f"{path}:{line_no}: expected JSON object")
        rows.append(item)
    return rows


def _norm_party(value: Any) -> str:
    import re, unicodedata
    if value is None:
        return ""
    text = unicodedata.normalize("NFKD", str(value)).casefold()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _index_related_party_records(
    sanctions_records: Iterable[Mapping[str, Any]],
) -> list[tuple[Mapping[str, Any], Mapping[str, Any], set[str]]]:
    """Build the person/entity name index once for a complete dossier batch."""
    indexed = []
    for record in sanctions_records:
        if not isinstance(record, Mapping):
            continue
        subject = record.get("subject") if isinstance(record.get("subject"), Mapping) else {}
        authority_type = _norm_party(subject.get("authority_subject_type"))
        if authority_type not in {"individual", "person", "entity", "group", "organisation", "organization", "legal entity"}:
            continue
        names = []
        for value in (subject.get("name"), subject.get("primary_name"), subject.get("full_name")):
            if value:
                names.append(str(value))
        aliases = subject.get("aliases", [])
        if isinstance(aliases, list):
            for alias in aliases:
                if isinstance(alias, Mapping):
                    value = " ".join(str(alias.get(k) or "") for k in
                        ("name", "whole_name", "first_name", "last_name", "firstName", "lastName"))
                    if value.strip():
                        names.append(value)
                elif alias:
                    names.append(str(alias))
        normalized = {_norm_party(value) for value in names if _norm_party(value)}
        if normalized:
            indexed.append((record, subject, normalized))
    return indexed


def _screen_related_parties(
    identity_observations: Iterable[Mapping[str, Any]],
    sanctions_records: Iterable[Mapping[str, Any]],
    *,
    fuzzy_threshold: float = 0.94,
    indexed_records: list[tuple[Mapping[str, Any], Mapping[str, Any], set[str]]] | None = None,
    name_match_cache: dict[str, list[tuple[Mapping[str, Any], Mapping[str, Any], str, float]]] | None = None,
) -> list[dict[str, Any]]:
    """Screen reported parties separately; fuzzy name resemblance is review-only.

    Callers building many dossiers should pass a shared index and cache so the
    large sanctions feed is indexed once and each distinct reported party name
    is compared only once per batch.
    """
    from difflib import SequenceMatcher

    if not 0.90 <= fuzzy_threshold <= 1.0:
        raise ValueError("fuzzy_threshold must be in [0.90, 1.0]")
    indexed = indexed_records if indexed_records is not None else _index_related_party_records(sanctions_records)
    cache = name_match_cache if name_match_cache is not None else {}

    results = []
    seen = set()
    for observation in identity_observations:
        for field in ("owner", "operator", "manager", "reported_owner_operator", "previous_reported_owner_operator"):
            party = observation.get(field)
            name = _norm_party(party)
            if not name:
                continue
            if name not in cache:
                candidates = []
                for record, subject, names in indexed:
                    exact_names = names.intersection({name})
                    best_score = max((SequenceMatcher(None, name, candidate).ratio()
                                      for candidate in names), default=0.0)
                    # Similarity is review-only and disabled for short names.
                    fuzzy = not exact_names and len(name.replace(" ", "")) >= 10 and best_score >= fuzzy_threshold
                    if exact_names or fuzzy:
                        candidates.append((record, subject,
                            "exact_normalized_name_candidate" if exact_names else "fuzzy_name_review_candidate",
                            best_score))
                cache[name] = candidates
            for record, subject, match_type, best_score in cache[name]:
                key = (field, name, record.get("source_id"),
                       (record.get("designation") or {}).get("reference") if isinstance(record.get("designation"), Mapping) else None,
                       match_type)
                if key in seen:
                    continue
                seen.add(key)
                results.append({
                    "relationship_type": field,
                    "reported_party_name": party,
                    "match_type": match_type,
                    "name_similarity": round(best_score, 4),
                    "not_a_direct_vessel_designation": True,
                    "human_review_required": True,
                    "source_id": observation.get("source_id"),
                    "source_url": observation.get("source_url"),
                    "observed_at": observation.get("observed_at"),
                    "sanctions_source_id": record.get("source_id"),
                    "jurisdiction": record.get("jurisdiction"),
                    "sanctions_source_url": record.get("source_url"),
                    "retrieved_at": record.get("retrieved_at"),
                    "authority_subject": dict(subject),
                    "designation": record.get("designation"),
                    "notice": "Associated-party name candidate only; verify legal identity and relationship. This is not a direct vessel designation or proof of ownership/control.",
                })
    return results

def _sanctions_match(identity: Mapping[str, Any], matcher: SanctionsMatcher | None) -> list[dict[str, Any]]:
    if matcher is None:
        return []
    query = {k: identity.get(k) for k in ("imo", "mmsi", "name", "callsign", "flag") if identity.get(k)}
    if not query:
        return []
    return matcher.match(query)


def screen_observed_vessel(
    observation: Mapping[str, Any],
    sanctions_records: Iterable[Mapping[str, Any]],
    *,
    matcher: SanctionsMatcher | None = None,
    trigger: str = "vessel_observed",
) -> dict[str, Any]:
    """Screen one newly observed vessel immediately against the supplied snapshot."""
    identity = _identity(observation)
    matcher = matcher or SanctionsMatcher(sanctions_records)
    matches = _sanctions_match(identity, matcher)
    exact = [m for m in matches if m.get("match_tier") == "exact"]
    review = [m for m in matches if m.get("match_tier") in {"review", "fuzzy"}]
    return {
        "screened_at": datetime.now(timezone.utc).isoformat(),
        "trigger": trigger,
        "vessel_identity": identity,
        "screening_status": "not_screened_no_sanctions_snapshot" if not matcher.records else "exact_identifier_candidate" if exact else "review_candidate" if review else "no_match_in_supplied_snapshot",
        "exact_identifier_candidates": exact,
        "review_candidates": review,
        "sanctions_records_indexed": len(matcher.records),
        "non_vessel_records_excluded": matcher.excluded_non_vessel_records,
        "human_review_required": bool(matches),
        "notice": NON_PROOF,
    }


def compare_designation_snapshots(
    previous: Iterable[Mapping[str, Any]],
    current: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Identify added, amended and removed source records between snapshots."""
    def index(rows: Iterable[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
        result = {}
        for row in rows:
            subject = row.get("subject") if isinstance(row.get("subject"), Mapping) else {}
            designation = row.get("designation") if isinstance(row.get("designation"), Mapping) else {}
            stable = (row.get("source_id"), designation.get("reference") or subject.get("imo")
                      or subject.get("mmsi") or (subject.get("name"), subject.get("authority_subject_type")))
            key = json.dumps(stable, sort_keys=True, ensure_ascii=False, default=str)
            result[key] = dict(row)
        return result
    def material_payload(value: Any) -> Any:
        # Retrieval/ingestion timestamps describe when DarkFleet fetched a row,
        # not a change made by the sanctions authority. Ignore them recursively
        # so a routine refresh does not look like a mass designation amendment.
        non_material_fields = {
            "retrieved_at", "retrievedat", "retrieval_timestamp", "retrieval_time",
            "retrieval_date", "fetched_at", "downloaded_at", "ingested_at",
            "ingestion_timestamp", "last_retrieved_at", "source_retrieved_at",
        }
        if isinstance(value, Mapping):
            return {
                key: material_payload(item)
                for key, item in value.items()
                if str(key).casefold().replace("-", "_").replace(" ", "_") not in non_material_fields
            }
        if isinstance(value, list):
            return [material_payload(item) for item in value]
        return value

    def fingerprint(row: Mapping[str, Any]) -> str:
        payload = material_payload(row)
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode()
        ).hexdigest()

    old, new = index(previous), index(current)
    added = [new[k] for k in sorted(new.keys() - old.keys())]
    removed = [old[k] for k in sorted(old.keys() - new.keys())]
    changed = []
    for key in sorted(old.keys() & new.keys()):
        if fingerprint(old[key]) != fingerprint(new[key]):
            changed.append({"previous": old[key], "current": new[key]})
    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "trigger": "sanctions_designation_snapshot_changed",
        "added_count": len(added), "changed_count": len(changed), "removed_count": len(removed),
        "added": added, "changed": changed, "removed": removed,
        "human_review_required": bool(added or changed or removed),
        "notice": "Snapshot differences are source-record changes, not automatic legal conclusions. Confirm the issuing authority and effective legal instrument.",
    }


def build_explainable_alerts(
    *,
    track: Iterable[Mapping[str, Any]] = (),
    maritime_events: Iterable[Mapping[str, Any]] = (),
    satellite_detections: Iterable[Mapping[str, Any]] = (),
    gap_hours: float = 6.0,
) -> list[dict[str, Any]]:
    alerts: list[dict[str, Any]] = []
    track_rows = [dict(row) for row in track]
    for anomaly in detect_ais_track_anomalies(track_rows, gap_hours=gap_hours)["anomalies"]:
        alerts.append({
            "alert_type": anomaly["anomaly_type"],
            "severity": "review",
            "explanation": "Two source-reported positions are separated by a long reporting interval." if anomaly["anomaly_type"] == "ais_reporting_gap" else "The reported transition implies a speed above the configured screening threshold.",
            "evidence": anomaly,
            "alternative_explanations": ["receiver coverage limitations", "feed delay", "equipment or transmission fault", "legitimate operational context"],
            "human_review_required": True,
        })
    for event in maritime_events:
        if not isinstance(event, Mapping):
            continue
        event_type = str(event.get("record_type") or event.get("event_type") or "").casefold()
        if event_type not in VESSEL_EVENTS:
            continue
        identity = _identity(event)
        alerts.append({
            "alert_type": event_type,
            "severity": "review",
            "explanation": VESSEL_EVENTS[event_type] + "; provider classification is retained without independent inference.",
            "vessel_identity": identity,
            "event_id": event.get("id") or event.get("event_id"),
            "event_start": event.get("start") or event.get("event_start"),
            "event_end": event.get("end") or event.get("event_end"),
            "source_id": event.get("source_id") or "global_fishing_watch",
            "source_url": event.get("source_url") or "https://globalfishingwatch.org/",
            "retrieved_at": event.get("retrieved_at"),
            "raw_event": dict(event),
            "human_review_required": True,
        })
    for detection in satellite_detections:
        if not isinstance(detection, Mapping):
            continue
        alerts.append({
            "alert_type": "satellite_detection_candidate",
            "severity": "review",
            "explanation": "Satellite detector or analyst supplied a candidate; it is not a vessel identification until independently validated.",
            "evidence": dict(detection),
            "human_review_required": True,
        })
    signal_types = sorted({alert["alert_type"] for alert in alerts})
    if len(signal_types) >= 2:
        alerts.append({
            "alert_type": "multi_signal_correlation",
            "severity": "review",
            "explanation": "Multiple independent screening indicators are present. Their coexistence raises review priority but does not establish a causal link or wrongdoing.",
            "signals_present": signal_types,
            "evidence": [{"alert_type": alert["alert_type"], "evidence": alert.get("evidence", alert.get("raw_event"))}
                         for alert in alerts],
            "human_review_required": True,
        })
    alerts.sort(key=lambda a: (str(a.get("event_start") or ""), a["alert_type"]))
    return alerts


def build_vessel_dossiers(
    *,
    track_observations: Iterable[Mapping[str, Any]] = (),
    maritime_events: Iterable[Mapping[str, Any]] = (),
    sanctions_records: Iterable[Mapping[str, Any]] = (),
    identity_observations: Iterable[Mapping[str, Any]] = (),
    satellite_detections: Iterable[Mapping[str, Any]] = (),
    observed_vessels: Iterable[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Build one complete evidence dossier per strongly identified vessel."""
    tracks = [dict(x) for x in track_observations if isinstance(x, Mapping)]
    events = [dict(x) for x in maritime_events if isinstance(x, Mapping)]
    identities = [dict(x) for x in identity_observations if isinstance(x, Mapping)]
    satellites = [dict(x) for x in satellite_detections if isinstance(x, Mapping)]
    observed_rows = [dict(x) for x in observed_vessels if isinstance(x, Mapping)]
    sanctions = [dict(x) for x in sanctions_records if isinstance(x, Mapping)]
    matcher = SanctionsMatcher(sanctions) if sanctions else None
    related_party_index = _index_related_party_records(sanctions)
    related_party_match_cache: dict[str, list[tuple[Mapping[str, Any], Mapping[str, Any], str, float]]] = {}

    # A single MMSI observed against multiple checksum-valid IMOs is an identity
    # conflict candidate. Keep the IMO-based dossiers separate; never auto-merge.
    mmsi_links: dict[str, dict[str, Any]] = {}
    for source_kind, rows in (("ais", tracks), ("maritime_event", events),
                              ("identity", identities), ("observed_vessel", observed_rows)):
        for row in rows:
            ident = _identity(row)
            imo_value = normalize_imo(str(ident.get("imo") or ""))
            mmsi_value = str(ident.get("mmsi") or "").strip()
            if (imo_value and is_valid_imo(imo_value) and len(mmsi_value) == 9
                    and mmsi_value.isdigit() and mmsi_value != "000000000"):
                entry = mmsi_links.setdefault(mmsi_value, {"imos": set(), "observations": []})
                entry["imos"].add(imo_value)
                entry["observations"].append({
                    "imo": imo_value, "source_kind": source_kind,
                    "source_id": row.get("source_id"), "source_url": row.get("source_url"),
                    "observed_at": row.get("timestamp") or row.get("observed_at") or row.get("retrieved_at"),
                })
    mmsi_identity_conflicts = []
    for mmsi_value, entry in sorted(mmsi_links.items()):
        if len(entry["imos"]) > 1:
            mmsi_identity_conflicts.append({
                "alert_type": "mmsi_multiple_imo_identity_conflict",
                "severity": "review",
                "mmsi": mmsi_value,
                "conflicting_imos": sorted(entry["imos"]),
                "observations": entry["observations"],
                "explanation": "The same MMSI is reported alongside multiple checksum-valid IMO numbers. Possible causes include MMSI reassignment, source error or identity inconsistency; records remain separate and require verification.",
                "human_review_required": True,
                "notice": "This is an identity conflict candidate, not proof of spoofing or wrongdoing.",
            })

    grouped: dict[str, dict[str, Any]] = {}
    unresolved = []
    for source_kind, rows in (("ais", tracks), ("maritime_event", events), ("identity", identities), ("observed_vessel", observed_rows)):
        for row in rows:
            identity = _identity(row)
            key = _key(identity)
            if not key:
                unresolved.append({"source_kind": source_kind, "record": row,
                                   "reason": "no_valid_imo_or_mmsi; not merged by name alone"})
                continue
            vessel = grouped.setdefault(key, {"key": key, "identity": identity,
                "track": [], "events": [], "identity_observations": [], "observed_identity_records": [], "satellite_evidence": []})
            for field, value in identity.items():
                if value not in (None, "") and vessel["identity"].get(field) in (None, ""):
                    vessel["identity"][field] = value
            vessel[{"ais": "track", "maritime_event": "events", "identity": "identity_observations", "observed_vessel": "observed_identity_records"}[source_kind]].append(row)

    for detection in satellites:
        # Satellite candidates are linked only by an explicit supplied IMO/MMSI.
        key = _key(_identity(detection))
        if key and key in grouped:
            grouped[key]["satellite_evidence"].append(detection)
        else:
            unresolved.append({"source_kind": "satellite_candidate", "record": detection,
                               "reason": "no strong explicit IMO/MMSI link; retained unassigned"})

    dossiers = []
    all_alerts = []
    for item in unresolved:
        if item.get("source_kind") == "satellite_candidate":
            all_alerts.append({
                "alert_type": "unassigned_satellite_candidate",
                "severity": "review",
                "explanation": "A satellite detection candidate has no reliable vessel identifier and is not assigned to a vessel.",
                "evidence": item["record"],
                "human_review_required": True,
            })
    for key in sorted(grouped):
        vessel = grouped[key]
        identity = vessel["identity"]
        track = sorted(vessel["track"], key=lambda x: str(x.get("timestamp", "")))
        matches = _sanctions_match(identity, matcher)
        exact = [m for m in matches if m.get("match_tier") == "exact"]
        review = [m for m in matches if m.get("match_tier") in {"review", "fuzzy"}]
        imo = normalize_imo(str(identity.get("imo") or ""))
        history = build_vessel_history(vessel["identity_observations"]) if imo and is_valid_imo(imo) else {
            "vessels": [], "rejected_observations": vessel["identity_observations"],
            "summary": {"vessels_with_valid_imo": 0, "accepted_observations": 0,
                        "rejected_observations": len(vessel["identity_observations"]),
                        "reported_changes_requiring_review": 0},
            "notice": "History requires source-backed observations anchored to a valid IMO.",
        }
        graph_inputs = []
        for row in vessel["identity_observations"]:
            observed = row.get("observed_at") or row.get("retrieved_at")
            for relation in ("owner", "operator", "manager", "reported_owner_operator", "previous_reported_owner_operator"):
                party_name = row.get(relation)
                if party_name and observed and row.get("source_id") and row.get("source_url"):
                    graph_inputs.append({"vessel_imo": imo, "relationship_type": relation,
                        "party": {"name": party_name}, "observed_at": observed,
                        "source_id": row["source_id"], "source_url": row["source_url"],
                        "source_record_id": row.get("source_record_id")})
        graph = build_relationship_graph(graph_inputs) if graph_inputs else {
            "nodes": [], "edges": [], "unresolved_name_only_parties": [],
            "rejected_observations": [], "summary": {"node_count": 0, "edge_count": 0,
            "unresolved_party_observations": 0, "rejected_observations": 0},
            "notice": "No source-backed owner/operator relationship observations supplied."
        }
        if exact:
            alerts_seed = [{"alert_type": "direct_vessel_sanctions_candidate", "severity": "high_review",
                "explanation": "A vessel identifier matched a source record explicitly classified as a ship/vessel designation.",
                "evidence": exact, "human_review_required": True}]
        else:
            alerts_seed = []
        associated_party_matches = _screen_related_parties(
            vessel["identity_observations"], sanctions,
            indexed_records=related_party_index,
            name_match_cache=related_party_match_cache,
        )
        vessel_mmsi = str(identity.get("mmsi") or "").strip()
        identity_conflict_alerts = [conflict for conflict in mmsi_identity_conflicts
                                    if conflict["mmsi"] == vessel_mmsi]
        if associated_party_matches:
            alerts_seed.append({"alert_type": "associated_party_sanctions_candidate", "severity": "review",
                "explanation": "A source-reported owner/operator name produced an exact or high-similarity person/entity sanctions candidate; this is not a direct vessel designation.",
                "evidence": associated_party_matches, "human_review_required": True})
        alerts = identity_conflict_alerts + alerts_seed + build_explainable_alerts(track=track, maritime_events=vessel["events"],
            satellite_detections=vessel["satellite_evidence"])
        signal_types = sorted({alert["alert_type"] for alert in alerts})
        if len(signal_types) >= 2:
            alerts.append({
                "alert_type": "multi_signal_correlation",
                "severity": "review",
                "explanation": "Multiple independent screening indicators are present in this vessel dossier. Their coexistence raises review priority but does not establish a causal link or wrongdoing.",
                "signals_present": signal_types,
                "evidence": [{"alert_type": alert["alert_type"], "evidence": alert.get("evidence", alert.get("raw_event"))}
                             for alert in alerts if alert["alert_type"] != "multi_signal_correlation"],
                "human_review_required": True,
            })
        all_alerts.extend(alerts)
        latest = track[-1] if track else None
        dossiers.append({
            "schema_version": "1.0",
            "vessel_key": key,
            "identity": identity,
            "identity_basis": "valid_imo" if key.startswith("IMO:") else "mmsi_only_secondary_identifier",
            "latest_reported_position": ({
                "latitude": latest.get("latitude"), "longitude": latest.get("longitude"),
                "position_timestamp": latest.get("timestamp"), "received_at": latest.get("received_at"),
                "source_id": latest.get("source_id"), "source_url": latest.get("source_url")
            } if latest else None),
            "observed_identity_records": vessel["observed_identity_records"],
            "track_summary": {"observation_count": len(track),
                "first_observed_at": track[0].get("timestamp") if track else None,
                "last_observed_at": latest.get("timestamp") if latest else None,
                "observations": track},
            "sanctions_screening": {
                "status": "not_screened_no_sanctions_snapshot" if not sanctions else "exact_identifier_candidate" if exact else "review_candidate" if review else "no_match_in_supplied_snapshot",
                "exact_identifier_candidates": exact, "review_candidates": review,
                "snapshot_record_count": len(sanctions),
                "human_review_required": bool(matches),
            },
            "identity_history": history,
            "owner_operator_company_graph": graph,
            "associated_party_sanctions_screening": associated_party_matches,
            "identity_conflicts": identity_conflict_alerts,
            "maritime_events": vessel["events"],
            "satellite_evidence": vessel["satellite_evidence"],
            "explainable_alerts": alerts,
            "human_review_required": bool(matches or alerts or history["summary"]["reported_changes_requiring_review"]),
            "limitations": [NON_PROOF,
                "No match means no match in the supplied sanctions snapshot, not a clearance.",
                "MMSI-only grouping is provisional and does not override a conflicting valid IMO.",
                "Name-only parties remain unmerged candidates; reported owner/operator is not verified beneficial ownership.",
                "Satellite evidence is assigned only when an explicit valid IMO or MMSI link is supplied."],
        })
    return {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dossier_count": len(dossiers),
        "dossiers": dossiers,
        "unresolved_evidence": unresolved,
        "alert_count": len(all_alerts),
        "alerts": all_alerts,
        "mmsi_identity_conflicts": mmsi_identity_conflicts,
        "sanctions_snapshot_record_count": len(sanctions),
        "notice": NON_PROOF,
    }
