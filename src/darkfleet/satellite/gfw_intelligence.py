"""Expanded Global Fishing Watch v3 research collectors.

This module deliberately keeps provider payloads and provenance intact. All
collection is bounded; no missing field is inferred. The API is research data,
not a live vessel-tracking feed or legal determination.
"""
from __future__ import annotations

import os
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Mapping

from .gfw import BASE_URL, API_VERSION, GFWError, _bbox, _polygon, _request, _utc_now
from ..identity import is_valid_imo

VESSEL_DATASET = "public-global-vessel-identity:latest"
INSIGHTS_VESSEL_DATASET = VESSEL_DATASET
EVENT_DATASETS = {
    "apparent_fishing": ("public-global-fishing-events:latest", ["FISHING"]),
    "port_visit": ("public-global-port-visits-events:latest", ["PORT_VISIT"]),
    "longline_set": ("public-global-longline-fishing-events:latest", ["FISHING"]),
    "dark_rendezvous": ("public-global-encounters-events:latest", ["DARK_RENDEZVOUS"]),
}
FOURWINGS_DATASETS = {
    "sentinel2_unmatched": ("public-global-sentinel2-presence:latest", "matched='false'"),
    "ais_presence": ("public-global-presence:latest", None),
    "apparent_fishing_effort": ("public-global-fishing-effort:latest", None),
}
BASE_INSIGHT_TYPES = ["FISHING", "GAP", "COVERAGE", "VESSEL-IDENTITY-IUU-VESSEL-LIST", "LONGLINE-SETS"]
RESTRICTED_INSIGHT_TYPES = ["VESSEL-IDENTITY-FLAG-CHANGES", "VESSEL-IDENTITY-MOU-LIST"]
INSIGHT_TYPES = BASE_INSIGHT_TYPES + RESTRICTED_INSIGHT_TYPES


def _unavailable(reason: str, source: str) -> dict[str, Any]:
    return {"status": "skipped_missing_credentials", "source": source,
            "records": [], "error": {"reason": reason}, "record_count": 0}


def fetch_extended_events(
    bbox: str | list[float], days: int = 7, *, token: str | None = None,
    page_size: int = 1000, max_pages: int = 10,
    opener: Callable | None = None,
) -> dict[str, Any]:
    """Collect apparent fishing, port-visit and longline-set events."""
    token = os.getenv("GFW_API_TOKEN") if token is None else token
    if not token:
        return _unavailable("GFW_API_TOKEN is not configured", "GFW Events API v3 extended")
    if not 1 <= int(days) <= 30 or not 1 <= int(page_size) <= 1000 or not 1 <= int(max_pages) <= 10:
        raise ValueError("days/page_size/max_pages outside safe bounds")
    box = _bbox(bbox)
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=int(days) - 1)
    records: list[dict[str, Any]] = []
    pages: list[dict[str, Any]] = []
    for kind, (dataset, types) in EVENT_DATASETS.items():
        offset = 0
        for page in range(max_pages):
            params = urllib.parse.urlencode({"offset": offset, "limit": page_size})
            url = f"{BASE_URL}/v3/events?{params}"
            body = {"datasets": [dataset], "types": types,
                    "startDate": start.isoformat(),
                    "endDate": (end + timedelta(days=1)).isoformat(),
                    "geometry": _polygon(box)}
            try:
                kwargs = {"method": "POST", "body": body}
                if opener is not None:
                    kwargs["opener"] = opener
                payload = _request(url, token, **kwargs)
            except GFWError as exc:
                pages.append({"event_type": kind, "status": "error",
                              "http_status": exc.status, "reason": exc.reason,
                              "rate_limit": exc.rate_limit})
                break
            entries = payload.get("entries", []) if isinstance(payload, dict) else []
            for row in entries:
                if isinstance(row, dict):
                    records.append({**row, "record_type": kind,
                        "source_dataset": dataset, "source_url": url,
                        "retrieved_at": _utc_now(), "api_version": API_VERSION,
                        "query_bbox": box, "query_start_date": start.isoformat(),
                        "query_end_date_exclusive": (end + timedelta(days=1)).isoformat()})
            next_offset, total = payload.get("nextOffset"), payload.get("total")
            if next_offset is None and total is not None and entries:
                candidate = offset + len(entries)
                if candidate < int(total):
                    next_offset = candidate
            pages.append({"event_type": kind, "page": page + 1, "offset": offset,
                          "returned": len(entries), "total": total,
                          "next_offset": next_offset,
                          "rate_limit": payload.get("_darkfleet_rate_limit", {})})
            if next_offset is None or not entries or int(next_offset) <= offset:
                break
            if page == max_pages - 1:
                pages[-1]["truncated"] = True
                pages[-1]["remaining_estimate"] = (
                    max(0, int(total) - int(next_offset)) if total is not None else None)
                break
            offset = int(next_offset)
    failed = any(p.get("status") == "error" or p.get("truncated") for p in pages)
    return {"status": "partial" if failed else "success",
            "source": "Global Fishing Watch API v3 Events",
            "api_version": API_VERSION, "retrieved_at": _utc_now(),
            "query": {"bbox": box, "start_date": start.isoformat(),
                      "end_date_exclusive": (end + timedelta(days=1)).isoformat()},
            "pages": pages, "records": records, "record_count": len(records),
            "limitations": ["Events are model-derived research indicators and require contextual review.",
                            "GFW data may be delayed; this is not a live tracking service."]}


def fetch_4wings_dataset(
    bbox: str | list[float], dataset: str, days: int = 7, *,
    filters: str | None = None, token: str | None = None,
    spatial_aggregation: bool = False, group_by: str | None = None,
    temporal_resolution: str = "HOURLY", opener: Callable | None = None,
) -> dict[str, Any]:
    """Fetch one bounded 4Wings report, either grid cells or region-aggregated vessel rows."""
    token = os.getenv("GFW_API_TOKEN") if token is None else token
    if not token:
        return _unavailable("GFW_API_TOKEN is not configured", "GFW 4Wings API v3")
    if not 1 <= int(days) <= 30:
        raise ValueError("days must be between 1 and 30")
    box = _bbox(bbox)
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=int(days) - 1)
    if temporal_resolution not in {"HOURLY", "DAILY", "MONTHLY", "YEARLY", "ENTIRE"}:
        raise ValueError("unsupported 4Wings temporal resolution")
    if group_by not in {None, "VESSEL_ID", "MMSI", "FLAG", "GEARTYPE", "FLAGANDGEARTYPE", "DETECT_ID"}:
        raise ValueError("unsupported 4Wings group_by")
    if spatial_aggregation and group_by not in {"VESSEL_ID", "MMSI", "FLAG", "GEARTYPE", "FLAGANDGEARTYPE"}:
        raise ValueError("spatial aggregation requires a supported group_by")
    query = [("temporal-resolution", temporal_resolution),
             ("datasets[0]", dataset),
             ("date-range", f"{start.isoformat()},{(end + timedelta(days=1)).isoformat()}"),
             ("format", "JSON")]
    if not spatial_aggregation:
        query.append(("spatial-resolution", "HIGH"))
    else:
        query.append(("spatial-aggregation", "true"))
    if group_by:
        query.append(("group-by", group_by))
    if filters:
        query.append(("filters[0]", filters))
    url = f"{BASE_URL}/v3/4wings/report?{urllib.parse.urlencode(query)}"
    try:
        kwargs = {"method": "POST", "body": {"geojson": _polygon(box)}}
        if spatial_aggregation:
            kwargs["timeout"] = 90
        if opener is not None:
            kwargs["opener"] = opener
        payload = _request(url, token, **kwargs)
    except GFWError as exc:
        return {"status": "error", "source": "Global Fishing Watch API v3 4Wings",
                "dataset": dataset, "source_url": url, "retrieved_at": _utc_now(),
                "records": [], "record_count": 0,
                "error": {"message": str(exc), "http_status": exc.status,
                          "reason": exc.reason, "rate_limit": exc.rate_limit}}
    rows = []
    for group in payload.get("entries", []) if isinstance(payload, dict) else []:
        if isinstance(group, dict):
            for values in group.values():
                if isinstance(values, list):
                    for row in values:
                        if isinstance(row, dict):
                            rows.append({**row, "record_type": "gfw_ais_presence_vessel" if spatial_aggregation and group_by == "VESSEL_ID" else "gfw_4wings_grid_cell",
                                "dataset": dataset, "source_dataset": dataset,
                                "coordinate_semantics": "region_aggregated_vessel_presence" if spatial_aggregation else "aggregated_grid_cell_centre",
                                "source_url": url, "retrieved_at": _utc_now(),
                                "query_bbox": box})
    return {"status": "success", "source": "Global Fishing Watch API v3 4Wings",
            "dataset": dataset, "source_url": url, "retrieved_at": _utc_now(),
            "query": {"bbox": box, "start_date": start.isoformat(),
                      "end_date_exclusive": (end + timedelta(days=1)).isoformat(),
                      "filters": filters, "spatial_aggregation": spatial_aggregation,
                      "group_by": group_by, "temporal_resolution": temporal_resolution},
            "records": rows, "record_count": len(rows),
            "rate_limit": payload.get("_darkfleet_rate_limit", {}),
            "limitations": ["4Wings report rows are spatial-temporal aggregates, not continuous vessel tracks.",
                            "Region-aggregated vessel presence rows are AIS-reported identities and require cross-checking."]}


def fetch_event_stats(
    bbox: str | list[float], days: int = 7, *, token: str | None = None,
    interval: str = "DAY", opener: Callable | None = None,
) -> dict[str, Any]:
    """Fetch regional aggregate event counts and time series for baseline analysis."""
    token = os.getenv("GFW_API_TOKEN") if token is None else token
    if not token:
        return _unavailable("GFW_API_TOKEN is not configured", "GFW Events Stats API v3")
    if not 1 <= int(days) <= 30 or interval not in {"HOUR", "DAY", "MONTH", "YEAR"}:
        raise ValueError("days must be 1-30 and interval must be HOUR, DAY, MONTH or YEAR")
    box = _bbox(bbox)
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=int(days) - 1)
    datasets = [
        "public-global-fishing-events:latest",
        "public-global-encounters-events:latest",
        "public-global-loitering-events:latest",
        "public-global-gaps-events:latest",
        "public-global-port-visits-events:latest",
    ]
    body = {"datasets": datasets, "geometry": _polygon(box),
            "startDate": start.isoformat(),
            "endDate": (end + timedelta(days=1)).isoformat(),
            "timeseriesInterval": interval,
            "includes": ["TOTAL_COUNT", "TIME_SERIES"]}
    url = f"{BASE_URL}/v3/events/stats"
    try:
        kwargs = {"method": "POST", "body": body}
        if opener is not None:
            kwargs["opener"] = opener
        payload = _request(url, token, **kwargs)
    except GFWError as exc:
        return {"status": "error", "source": "GFW Events Stats API v3",
                "source_url": url, "records": [], "record_count": 0,
                "error": {"message": str(exc), "http_status": exc.status,
                          "reason": exc.reason, "rate_limit": exc.rate_limit}}
    records = [payload] if isinstance(payload, dict) and payload else []
    return {"status": "success", "source": "GFW Events Stats API v3",
            "source_url": url, "retrieved_at": _utc_now(),
            "query": {"bbox": box, "start_date": start.isoformat(),
                      "end_date_exclusive": (end + timedelta(days=1)).isoformat(),
                      "datasets": datasets, "interval": interval},
            "records": records, "record_count": len(records), "data": payload,
            "rate_limit": payload.get("_darkfleet_rate_limit", {}) if isinstance(payload, dict) else {},
            "notice": ("Restricted identity-history products are excluded until GFW grants access; set GFW_ENABLE_RESTRICTED_INSIGHTS=true after approval."
                       if not_requested_includes else None)}


def search_vessels(
    query: str, *, token: str | None = None, limit: int = 10,
    dataset_id: str = VESSEL_DATASET,
    includes: Iterable[str] = ("MATCH_CRITERIA", "OWNERSHIP", "AUTHORIZATIONS"),
    opener: Callable | None = None,
) -> dict[str, Any]:
    """Search GFW AIS identity and registry records using an IMO/MMSI/name/callsign."""
    token = os.getenv("GFW_API_TOKEN") if token is None else token
    if not token:
        return _unavailable("GFW_API_TOKEN is not configured", "GFW Vessels API v3")
    term = str(query or "").strip()
    if len(term) < 3:
        return {"status": "skipped_invalid_query", "source": "GFW Vessels API v3",
                "query": term, "records": [], "record_count": 0,
                "error": {"reason": "GFW vessel search requires at least 3 characters"}}
    if not 1 <= int(limit) <= 50:
        raise ValueError("limit must be between 1 and 50")
    params = [("datasets[0]", dataset_id), ("query", term), ("limit", str(limit))]
    for index, include in enumerate(includes):
        params.append((f"includes[{index}]", str(include)))
    url = f"{BASE_URL}/v3/vessels/search?{urllib.parse.urlencode(params)}"
    try:
        kwargs = {}
        if opener is not None:
            kwargs["opener"] = opener
        payload = _request(url, token, **kwargs)
    except GFWError as exc:
        return {"status": "error", "source": "GFW Vessels API v3", "query": term,
                "source_url": url, "records": [], "record_count": 0,
                "error": {"message": str(exc), "http_status": exc.status,
                          "reason": exc.reason, "rate_limit": exc.rate_limit}}
    entries = payload.get("entries", []) if isinstance(payload, dict) else []
    return {"status": "success", "source": "GFW Vessels API v3", "query": term,
            "source_url": url, "retrieved_at": _utc_now(), "dataset": dataset_id,
            "records": entries, "record_count": len(entries),
            "pagination": {"since": payload.get("since"), "total": payload.get("total"),
                           "limit": payload.get("limit")},
            "metadata": payload.get("metadata", {}),
            "rate_limit": payload.get("_darkfleet_rate_limit", {})}


def fetch_vessels_by_ids(
    vessels: list[dict[str, str]], *, token: str | None = None,
    opener: Callable | None = None,
) -> dict[str, Any]:
    """Retrieve full registry identity, ownership and authorization snapshots."""
    token = os.getenv("GFW_API_TOKEN") if token is None else token
    if not token:
        return _unavailable("GFW_API_TOKEN is not configured", "GFW Vessels API v3")
    pairs = []
    for item in vessels[:50]:
        vessel_id = str(item.get("vesselId") or "").strip()
        dataset_id = str(item.get("datasetId") or VESSEL_DATASET).strip()
        if vessel_id:
            pairs.append((dataset_id, vessel_id))
    if not pairs:
        return {"status": "success_no_candidates", "source": "GFW Vessels API v3",
                "records": [], "record_count": 0}
    params = [("registries-info-data", "ALL"),
              ("includes[0]", "POTENTIAL_RELATED_SELF_REPORTED_INFO")]
    for index, (dataset_id, vessel_id) in enumerate(pairs):
        params.extend([(f"datasets[{index}]", dataset_id), (f"ids[{index}]", vessel_id)])
    url = f"{BASE_URL}/v3/vessels?{urllib.parse.urlencode(params)}"
    try:
        kwargs = {}
        if opener is not None:
            kwargs["opener"] = opener
        payload = _request(url, token, **kwargs)
    except GFWError as exc:
        return {"status": "error", "source": "GFW Vessels API v3",
                "source_url": url, "records": [], "record_count": 0,
                "error": {"message": str(exc), "http_status": exc.status,
                          "reason": exc.reason, "rate_limit": exc.rate_limit}}
    entries = payload.get("entries", []) if isinstance(payload, dict) else []
    return {"status": "success", "source": "GFW Vessels API v3",
            "source_url": url, "retrieved_at": _utc_now(),
            "requested_vessel_ids": [v for _, v in pairs],
            "records": entries, "record_count": len(entries),
            "metadata": payload.get("metadata", {}),
            "rate_limit": payload.get("_darkfleet_rate_limit", {})}


def fetch_vessel_insights(
    vessels: list[dict[str, str]], *, token: str | None = None,
    start_date: str | None = None, end_date: str | None = None,
    opener: Callable | None = None,
) -> dict[str, Any]:
    """Fetch vessel insights with GFW's documented POST JSON contract."""
    token = os.getenv("GFW_API_TOKEN") if token is None else token
    if not token:
        return _unavailable("GFW_API_TOKEN is not configured", "GFW Insights API v3")

    clean = []
    for vessel in vessels[:50]:
        dataset_id = str(vessel.get("datasetId") or INSIGHTS_VESSEL_DATASET).strip()
        vessel_id = str(vessel.get("vesselId") or "").strip()
        if vessel_id:
            clean.append({"datasetId": dataset_id, "vesselId": vessel_id})
    if not clean:
        return {"status": "success_no_candidates", "source": "GFW Insights API v3",
                "records": [], "record_count": 0,
                "notice": "No GFW vessel IDs were available for insights lookup."}

    # GFW requires a valid ISO-8601 date range when date filters are supplied.
    # Default to the most recent seven calendar days so scheduled runs never
    # submit an empty/partial date range.
    today = datetime.now(timezone.utc).date()

    def parse_date(value: str | None, fallback):
        if value is None:
            return fallback
        try:
            return datetime.fromisoformat(str(value).strip().replace("Z", "+00:00")).date()
        except (TypeError, ValueError):
            raise ValueError(f"Invalid GFW Insights date {value!r}; use ISO-8601 YYYY-MM-DD")

    end = parse_date(end_date, today)
    start = parse_date(start_date, end - timedelta(days=6))
    earliest = datetime(2020, 1, 1, tzinfo=timezone.utc).date()
    if start < earliest or end < earliest:
        raise ValueError("GFW Insights dates must be on or after 2020-01-01")
    if end < start:
        raise ValueError("GFW Insights end_date must be on or after start_date")

    url = f"{BASE_URL}/v3/insights/vessels"
    # These two products were explicitly denied for the configured token in live runs.
    # Avoid wasting a failing request on every scheduled run. Re-enable them only
    # after GFW grants access, using GFW_ENABLE_RESTRICTED_INSIGHTS=true.
    restricted_enabled = os.getenv("GFW_ENABLE_RESTRICTED_INSIGHTS", "").strip().lower() in {"1", "true", "yes"}
    requested_includes = list(BASE_INSIGHT_TYPES)
    if restricted_enabled:
        requested_includes.extend(RESTRICTED_INSIGHT_TYPES)
    not_requested_includes = [] if restricted_enabled else list(RESTRICTED_INSIGHT_TYPES)
    denied_includes: list[str] = []
    while requested_includes:
        body = {
            "includes": requested_includes,
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
            "vessels": clean,
        }
        try:
            kwargs = {"method": "POST", "body": body}
            if opener is not None:
                kwargs["opener"] = opener
            payload = _request(url, token, **kwargs)
            break
        except GFWError as exc:
            # GFW rejects the entire Insights request when even one requested
            # include is not enabled for the token. Remove only the include
            # names explicitly identified by the provider and retry once with
            # the remaining permitted products; never guess permissions.
            reason = str(exc.reason or "")
            denied_now = [name for name in requested_includes if name in reason]
            if exc.status != 403 or not denied_now:
                return {"status": "error", "source": "GFW Insights API v3",
                        "source_url": url, "records": [], "record_count": 0,
                        "error": {"message": str(exc), "http_status": exc.status,
                                  "reason": exc.reason, "rate_limit": exc.rate_limit},
                        "query": {"requested_includes": requested_includes,
                                  "not_requested_includes": not_requested_includes,
                                  "denied_includes": denied_includes}}
            denied_includes.extend(denied_now)
            requested_includes = [name for name in requested_includes if name not in denied_now]
    else:
        return {"status": "permission_denied", "source": "GFW Insights API v3",
                "source_url": url, "records": [], "record_count": 0,
                "query": {"requested_includes": requested_includes, "not_requested_includes": not_requested_includes, "denied_includes": denied_includes},
                "notice": "GFW denied every requested Insights product for this token."}

    records = [payload] if isinstance(payload, dict) and payload else []
    return {"status": "partial_permissions" if denied_includes else ("partial_configured_scope" if not_requested_includes else "success"),
            "source": "GFW Insights API v3",
            "source_url": url, "retrieved_at": _utc_now(),
            "query": {"vessel_count": len(clean), "includes": requested_includes,
                      "requested_includes": requested_includes,
                      "not_requested_includes": not_requested_includes,
                      "denied_includes": denied_includes,
                      "start_date": start.isoformat(), "end_date": end.isoformat(),
                      "request_method": "POST"},
            "records": records, "record_count": len(records), "data": payload,
            "rate_limit": payload.get("_darkfleet_rate_limit", {}) if isinstance(payload, dict) else {}}


def _candidate_queries(records: Iterable[Mapping[str, Any]], max_vessels: int) -> list[str]:
    """Extract a bounded list of stable identity search terms from GFW records."""
    candidates: list[str] = []
    seen: set[str] = set()
    for row in records:
        vessel = row.get("vessel") if isinstance(row.get("vessel"), Mapping) else {}
        for key in ("imo", "ssvid", "mmsi", "callsign", "name", "shipname", "shipName"):
            value = vessel.get(key) or row.get(key)
            if value is None:
                continue
            term = str(value).strip()
            if len(term) >= 3 and term.casefold() not in seen:
                seen.add(term.casefold())
                candidates.append(term)
                break
        if len(candidates) >= max_vessels:
            break
    return candidates


def _identity_values(row: Mapping[str, Any]) -> dict[str, str]:
    def clean(value: Any) -> str:
        return "".join(ch for ch in str(value or "").upper() if ch.isalnum())
    return {
        "imo": (digits if is_valid_imo(digits := "".join(ch for ch in str(row.get("imo") or "") if ch.isdigit())) else ""),
        "mmsi": "".join(ch for ch in str(row.get("mmsi") or row.get("ssvid") or "") if ch.isdigit()),
        "callsign": clean(row.get("callsign")),
        "name": clean(row.get("name") or row.get("shipname") or row.get("shipName") or row.get("nShipname")),
    }


def link_gfw_registry_candidates(report: dict[str, Any], intelligence: Mapping[str, Any]) -> dict[str, Any]:
    """Attach exact-identifier GFW registry candidates without auto-merging identities."""
    registry_rows = intelligence.get("vessel_records", [])
    index = []
    for record in registry_rows:
        raw = record.get("raw_entry") if isinstance(record, Mapping) else None
        if not isinstance(raw, Mapping):
            continue
        identities = []
        for key in ("selfReportedInfo", "registryInfo"):
            values = raw.get(key, [])
            if isinstance(values, list):
                identities.extend(dict(v) for v in values if isinstance(v, Mapping))
        if not identities:
            continue
        entry_ids = sorted({str(v.get("id")) for v in identities if v.get("id")})
        index.append({"record": record, "raw": raw, "identities": identities,
                      "entry_key": "|".join(entry_ids) or str(record.get("source_url"))})

    linked = 0
    ambiguous = 0
    for candidate in report.get("flagged_vessels", []):
        target = _identity_values(candidate)
        exact_matches = []
        name_matches = []
        for item in index:
            bases = set()
            for identity in item["identities"]:
                values = _identity_values(identity)
                if target["imo"] and values["imo"] and target["imo"] == values["imo"]:
                    bases.add("exact_imo")
                if target["mmsi"] and values["mmsi"] and target["mmsi"] == values["mmsi"]:
                    bases.add("exact_mmsi")
                if target["callsign"] and values["callsign"] and target["callsign"] == values["callsign"]:
                    bases.add("exact_callsign")
                if target["name"] and values["name"] and target["name"] == values["name"]:
                    name_matches.append((item, {"exact_name_only"}))
            if bases:
                exact_matches.append((item, bases))
        # Deduplicate repeat search hits for the same GFW vessel ID.
        dedup = {}
        for item, bases in exact_matches:
            key = item["entry_key"]
            dedup.setdefault(key, {"item": item, "bases": set()})["bases"].update(bases)
        if len(dedup) == 1:
            item = next(iter(dedup.values()))
            raw = item["item"]["raw"]
            ids = [str(v.get("id")) for v in item["item"]["identities"] if v.get("id")]
            vessel_id = ids[0] if ids else None
            candidate["gfw_registry_link"] = {
                "status": "unique_exact_identifier_candidate",
                "match_basis": sorted(item["bases"]),
                "gfw_vessel_id": vessel_id,
                "dataset": raw.get("dataset", VESSEL_DATASET),
                "source_url": item["item"]["record"].get("source_url"),
                "registry_info": raw.get("registryInfo", []),
                "registry_owners": raw.get("registryOwners", []),
                "registry_authorizations": raw.get("registryPublicAuthorizations", raw.get("registryAuthorizations", [])),
                "self_reported_info": raw.get("selfReportedInfo", []),
                "human_review_required": True,
                "notice": "Exact identifier candidate only; verify identity and source history before merging."
            }
            linked += 1
        elif len(dedup) > 1:
            candidate["gfw_registry_link"] = {
                "status": "ambiguous_multiple_registry_candidates",
                "candidate_count": len(dedup), "human_review_required": True,
                "notice": "Multiple GFW registry records share an exact identifier; no automatic merge performed."
            }
            ambiguous += 1
        elif name_matches:
            unique_names = {item["entry_key"]: item for item, _ in name_matches}
            candidate["gfw_registry_link"] = {
                "status": "name_only_candidate",
                "candidate_count": len(unique_names), "human_review_required": True,
                "notice": "Name-only match is insufficient for automatic identity resolution."
            }
        else:
            candidate["gfw_registry_link"] = {
                "status": "no_exact_registry_match", "human_review_required": True,
                "notice": "No exact IMO, MMSI or callsign match was found in retrieved GFW registry candidates."
            }
    report["gfw_registry_link_summary"] = {
        "vessel_candidates": len(report.get("flagged_vessels", [])),
        "unique_exact_identifier_candidates": linked,
        "ambiguous_candidates": ambiguous,
        "notice": "Registry links are evidence candidates and are not legal identity determinations."
    }
    return report


def link_gfw_ais_presence_candidates(
    report: dict[str, Any], ais_rows: Iterable[Mapping[str, Any]]
) -> dict[str, Any]:
    """Attach region-aggregated AIS presence evidence using exact identifiers only."""
    grouped: dict[str, dict[str, Any]] = {}
    for row in ais_rows:
        values = _identity_values(row)
        vessel_id = str(row.get("vesselId") or row.get("vessel_id") or "").strip()
        key = vessel_id or values["mmsi"] or values["imo"]
        if not key:
            continue
        item = grouped.setdefault(key, {"row": dict(row), "match_values": values,
                                        "presence_hours": 0.0})
        try:
            item["presence_hours"] += float(row.get("hours") or 0)
        except (TypeError, ValueError):
            pass
        for field in ("entryTimestamp", "exitTimestamp", "firstTransmissionDate",
                      "lastTransmissionDate"):
            current, incoming = item["row"].get(field), row.get(field)
            if not incoming:
                continue
            if field in {"entryTimestamp", "firstTransmissionDate"}:
                if not current or str(incoming) < str(current):
                    item["row"][field] = incoming
            elif not current or str(incoming) > str(current):
                item["row"][field] = incoming

    linked = ambiguous = name_only = 0
    for candidate in report.get("flagged_vessels", []):
        target = _identity_values(candidate)
        matches: dict[str, dict[str, Any]] = {}
        name_matches = []
        for key, item in grouped.items():
            values = item["match_values"]
            bases = []
            if target["imo"] and values["imo"] and target["imo"] == values["imo"]:
                bases.append("exact_imo")
            if target["mmsi"] and values["mmsi"] and target["mmsi"] == values["mmsi"]:
                bases.append("exact_mmsi")
            if target["callsign"] and values["callsign"] and target["callsign"] == values["callsign"]:
                bases.append("exact_callsign")
            if bases:
                matches[key] = {"item": item, "bases": bases}
            elif target["name"] and values["name"] and target["name"] == values["name"]:
                name_matches.append(key)
        if len(matches) == 1:
            match = next(iter(matches.values()))
            row, bases = match["item"]["row"], match["bases"]
            candidate["gfw_ais_presence"] = {
                "status": "unique_exact_identifier_candidate",
                "match_basis": bases,
                "gfw_vessel_id": row.get("vesselId") or row.get("vessel_id"),
                "mmsi": row.get("mmsi"), "imo": row.get("imo"),
                "callsign": row.get("callsign"), "name": row.get("shipName") or row.get("shipname"),
                "flag": row.get("flag"), "vessel_type": row.get("vesselType") or row.get("vessel_type"),
                "presence_hours": round(match["item"]["presence_hours"], 2),
                "entry_timestamp": row.get("entryTimestamp"),
                "exit_timestamp": row.get("exitTimestamp"),
                "first_transmission": row.get("firstTransmissionDate"),
                "last_transmission": row.get("lastTransmissionDate"),
                "source_url": row.get("source_url"), "retrieved_at": row.get("retrieved_at"),
                "coordinate_semantics": "region_aggregated_presence_no_continuous_track",
                "human_review_required": True,
                "notice": "GFW AIS presence identity candidate. Region-level aggregate, not a continuous track or proof of current position."
            }
            linked += 1
        elif len(matches) > 1:
            candidate["gfw_ais_presence"] = {
                "status": "ambiguous_multiple_ais_identities",
                "candidate_count": len(matches), "human_review_required": True,
                "notice": "Multiple GFW AIS presence identities share an exact identifier; no automatic merge performed."
            }
            ambiguous += 1
        elif name_matches:
            candidate["gfw_ais_presence"] = {
                "status": "name_only_candidate", "candidate_count": len(name_matches),
                "human_review_required": True,
                "notice": "Name-only AIS presence match is insufficient for automatic identity resolution."
            }
            name_only += 1
        else:
            candidate["gfw_ais_presence"] = {
                "status": "no_exact_ais_presence_match", "human_review_required": True
            }
    report["gfw_ais_presence_link_summary"] = {
        "ais_presence_rows": len(grouped),
        "vessel_candidates": len(report.get("flagged_vessels", [])),
        "unique_exact_identifier_candidates": linked,
        "ambiguous_candidates": ambiguous, "name_only_candidates": name_only,
        "notice": "AIS identity matches are research candidates and require human review."
    }
    return report


def collect_vessel_intelligence(
    event_records: Iterable[Mapping[str, Any]], *, token: str | None = None,
    max_vessels: int = 20, opener: Callable | None = None,
) -> dict[str, Any]:
    """Resolve a bounded sample of event identities, then retrieve insights.

    Search matches are preserved as candidates, never silently auto-merged.
    Multiple search hits remain ambiguous until identity resolution verifies them.
    """
    token = os.getenv("GFW_API_TOKEN") if token is None else token
    if not token:
        return {"status": "skipped_missing_credentials", "retrieved_at": _utc_now(),
                "searches": [], "vessel_records": [], "insights": {},
                "error": {"reason": "GFW_API_TOKEN is not configured"}}
    if not 1 <= int(max_vessels) <= 50:
        raise ValueError("max_vessels must be between 1 and 50")
    terms = _candidate_queries(event_records, max_vessels)
    searches = []
    if terms:
        # Check permissions with one request before issuing a bounded search batch.
        first = search_vessels(terms[0], token=token, limit=10, opener=opener)
        searches.append(first)
        if first.get("error", {}).get("http_status") == 403:
            error = {"source": "vessels_api", "error": first.get("error"),
                     "notice": "The configured GFW token is not authorized for the Vessels API."}
            return {"schema_version": "1.0", "status": "permission_denied",
                    "retrieved_at": _utc_now(), "searches": searches,
                    "vessel_records": [], "vessel_details": {
                        "status": "skipped_permission_denied", "records": [], "record_count": 0},
                    "insights": {"status": "skipped_permission_denied", "records": [], "record_count": 0},
                    "candidate_search_count": 1, "unique_gfw_vessel_ids": 0,
                    "errors": [error],
                    "notice": "Enable Vessels API permissions on GFW_API_TOKEN to retrieve registry ownership and vessel insights. AIS presence fallback may still provide exact MMSI/IMO candidates."}
        # Remaining independent terms are queried in small batches. Stop at a
        # permission failure rather than repeating 403s for every term.
        remaining = terms[1:]
        for start_index in range(0, len(remaining), 5):
            batch = remaining[start_index:start_index + 5]
            with ThreadPoolExecutor(max_workers=len(batch)) as pool:
                batch_results = list(pool.map(
                    lambda term: search_vessels(term, token=token, limit=10, opener=opener),
                    batch))
            searches.extend(batch_results)
            if any(x.get("error", {}).get("http_status") == 403 for x in batch_results):
                break
    # GFW's current Vessel API identity dataset is the latest alias (v5.0).
    # The Insights API accepts that same dataset ID; reuse the vessel search
    # results instead of issuing a second, stale-version search batch.
    insight_searches = []

    vessel_records = []
    insight_ids = []
    seen_ids: set[str] = set()
    for result in searches:
        for entry in result.get("records", []):
            # GFW vessel IDs are the IDs inside selfReportedInfo. IDs in
            # registryInfo identify source registry rows, not GFW vessel
            # identities, and cause Insights to return 404 when submitted.
            vessel_ids = []
            self_reported = entry.get("selfReportedInfo", [])
            if isinstance(self_reported, Mapping):
                self_reported = [self_reported]
            for identity in self_reported if isinstance(self_reported, list) else []:
                if isinstance(identity, Mapping) and identity.get("id"):
                    vessel_ids.append(str(identity["id"]))
            # Some response shapes expose a top-level GFW vessel id. Use it
            # only when no self-reported identity ID is present.
            if not vessel_ids and entry.get("id"):
                vessel_ids.append(str(entry["id"]))
            vessel_records.append({"search_query": result.get("query"),
                                   "source_url": result.get("source_url"),
                                   "retrieved_at": result.get("retrieved_at"),
                                   "dataset": entry.get("dataset", VESSEL_DATASET),
                                   "match_criteria": entry.get("matchCriteria", []),
                                   "registry_info": entry.get("registryInfo", []),
                                   "registry_owners": entry.get("registryOwners", []),
                                   "registry_authorizations": entry.get("registryPublicAuthorizations", entry.get("registryAuthorizations", [])),
                                   "self_reported_info": entry.get("selfReportedInfo", []),
                                   "raw_entry": entry})
            for vessel_id in vessel_ids:
                if vessel_id not in seen_ids:
                    seen_ids.add(vessel_id)
                    insight_ids.append({"datasetId": VESSEL_DATASET,
                                        "vesselId": vessel_id})
    # Registry details and Insights both use the current latest identity dataset.
    registry_ids = insight_ids[:50]
    details = fetch_vessels_by_ids(registry_ids, token=token, opener=opener)
    # The vessel IDs above were resolved against the current identity dataset,
    # so they can be passed directly to Insights with the same dataset ID.
    insight_ids = registry_ids
    insights = fetch_vessel_insights(insight_ids, token=token, opener=opener)
    errors = [{"query": x.get("query"), "error": x.get("error")}
              for x in searches if x.get("status") == "error"]
    if details.get("status") == "error":
        errors.append({"source": "vessel_details", "error": details.get("error")})
    if insights.get("status") == "error":
        errors.append({"source": "insights", "error": insights.get("error")})
    elif insights.get("status") == "partial_permissions":
        errors.append({"source": "insights", "status": "partial_permissions",
                       "denied_includes": insights.get("query", {}).get("denied_includes", []),
                       "notice": "GFW denied specific Insights products for this API token; permitted products were still retrieved."})
    elif insights.get("status") == "partial_configured_scope":
        errors.append({"source": "insights", "status": "restricted_products_not_requested",
                       "not_requested_includes": insights.get("query", {}).get("not_requested_includes", []),
                       "notice": "Restricted GFW identity-history products are not requested until GFW grants access. No substitute data is fabricated."})
    state = "partial" if errors or insights.get("status") == "partial_permissions" or any(x.get("status") != "success" for x in searches) else "success"
    return {"schema_version": "1.0", "status": state, "retrieved_at": _utc_now(),
            "searches": searches, "insights_searches": insight_searches,
            "vessel_records": vessel_records,
            "vessel_details": details, "insights": insights, "candidate_search_count": len(searches),
            "unique_gfw_vessel_ids": len(registry_ids),
            "insight_candidate_count": len(insight_ids), "insights_search_strategy": "reused_latest_vessel_identity_searches", "errors": errors,
            "notice": "Registry and AIS identity records are source-reported. Search hits are candidates, not confirmed identity merges. Ownership and authorization fields may be incomplete or historical; verify source dates and jurisdiction."}
