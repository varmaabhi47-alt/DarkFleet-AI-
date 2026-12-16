"""Auditable vessel identity and relationship history.

Only observations anchored to a valid IMO are grouped as one vessel.
Changes are source-backed observations, not proof of evasion or wrongdoing.
No effective dates are inferred.
"""
from __future__ import annotations
from datetime import datetime
from typing import Any, Iterable, Mapping
from .identity import is_valid_imo, normalize_imo

TRACKED_FIELDS = ("name", "flag", "owner", "operator", "manager", "reported_owner_operator", "previous_reported_owner_operator")

def _timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("observed_at must include a timezone")
    return parsed

def build_vessel_history(observations: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Group source-backed observations by valid IMO and emit reported changes."""
    accepted, rejected = [], []
    for index, item in enumerate(observations):
        imo = normalize_imo(str(item.get("imo", "")))
        if not imo or not is_valid_imo(imo):
            rejected.append({"input_index": index, "reason": "missing_or_invalid_imo"})
            continue
        if not item.get("source_url") or not item.get("source_id") or not item.get("observed_at"):
            rejected.append({"input_index": index, "imo": imo,
                             "reason": "missing_source_or_observation_timestamp"})
            continue
        try:
            parsed = _timestamp(str(item["observed_at"]))
        except (TypeError, ValueError):
            rejected.append({"input_index": index, "imo": imo,
                             "reason": "invalid_timezone_aware_observed_at"})
            continue
        row = dict(item)
        row["imo"], row["_parsed_time"] = imo, parsed
        accepted.append(row)

    accepted.sort(key=lambda r: (r["imo"], r["_parsed_time"],
                                 str(r["source_id"]), str(r["source_url"])))
    vessels: dict[str, dict[str, Any]] = {}
    for row in accepted:
        imo = row["imo"]
        vessel = vessels.setdefault(imo, {
            "imo": imo, "identity_basis": "same_valid_imo",
            "observations": [], "history_events": [], "relationships": [],
            "human_review_required": False, "_last_reported": {},
        })
        values = {field: row.get(field) for field in TRACKED_FIELDS
                  if row.get(field) is not None and str(row.get(field)).strip()}
        observation = {
            "observed_at": str(row["observed_at"]),
            "source_id": str(row["source_id"]),
            "source_url": str(row["source_url"]),
            "source_record_id": row.get("source_record_id"),
            "reported_values": values,
        }
        vessel["observations"].append(observation)
        last_reported = vessel["_last_reported"]
        for field, new_value in values.items():
            prior = last_reported.get(field)
            old_value = prior["value"] if prior else None
            changed = old_value is not None and (
                str(old_value).strip().casefold() != str(new_value).strip().casefold()
            )
            if changed:
                vessel["history_events"].append({
                    "event_type": f"{field}_reported_change",
                    "field": field, "previous_value": old_value,
                    "new_value": new_value,
                    "observed_at": observation["observed_at"],
                    "previous_observation_at": prior["observed_at"],
                    "source_id": observation["source_id"],
                    "source_url": observation["source_url"],
                    "previous_source_id": prior["source_id"],
                    "previous_source_url": prior["source_url"],
                    "effective_date": None,
                    "interpretation": "reported_change_requires_verification",
                    "human_review_required": True,
                })
                vessel["human_review_required"] = True
            if field in {"owner", "operator", "manager"}:
                vessel["relationships"].append({
                    "relationship_type": field, "party_name": new_value,
                    "status": "reported_at_observation",
                    "observed_at": observation["observed_at"],
                    "source_id": observation["source_id"],
                    "source_url": observation["source_url"],
                    "supersedes_reported_party": old_value if changed else None,
                    "human_review_required": changed,
                })
            last_reported[field] = {
                "value": new_value,
                "observed_at": observation["observed_at"],
                "source_id": observation["source_id"],
                "source_url": observation["source_url"],
            }

    result = []
    for imo in sorted(vessels):
        vessel = vessels[imo]
        vessel["observation_count"] = len(vessel["observations"])
        vessel.pop("_last_reported", None)
        result.append(vessel)
    return {
        "schema_version": "1.0",
        "vessels": result,
        "rejected_observations": rejected,
        "summary": {
            "vessels_with_valid_imo": len(result),
            "accepted_observations": len(accepted),
            "rejected_observations": len(rejected),
            "reported_changes_requiring_review": sum(len(v["history_events"]) for v in result),
        },
        "notice": "Reported changes are source observations, not proof of wrongdoing or legal ownership.",
    }
