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
INSIGHT_TYPES = [
    "FISHING", "GAP", "COVERAGE", "VESSEL-IDENTITY-FLAG-CHANGES",
    "VESSEL-IDENTITY-IUU-VESSEL-LIST", "VESSEL-IDENTITY-MOU-LIST",
    "LONGLINE-SETS",
]


def _unavailable(reason: str, source: str) -> dict[str, Any]:
    return {"status": "skipped_missing_credentials", "source": source,
            "records": [], "error": {"reason": reason}, "record_count": 0}


def fetch_extended_events(
    bbox: str | list[float], days: int = 7, *, token: str | None = None,
    page_size: int = 250, max_pages: int = 3,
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
            url = f"{BASE_URL}/api/v3/events?{params}"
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
    opener: Callable | None = None,
) -> dict[str, Any]:
    """Fetch one bounded 4Wings aggregate report; rows remain grid aggregates."""
    token = os.getenv("GFW_API_TOKEN") if token is None else token
    if not token:
        return _unavailable("GFW_API_TOKEN is not configured", "GFW 4Wings API v3")
    if not 1 <= int(days) <= 30:
        raise ValueError("days must be between 1 and 30")
    box = _bbox(bbox)
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=int(days) - 1)
    query = [("spatial-resolution", "HIGH"), ("temporal-resolution", "HOURLY"),
             ("datasets[0]", dataset),
             ("date-range", f"{start.isoformat()},{(end + timedelta(days=1)).isoformat()}"),
             ("format", "JSON")]
    if filters:
        query.append(("filters[0]", filters))
    url = f"{BASE_URL}/v3/4wings/report?{urllib.parse.urlencode(query)}"
    try:
        kwargs = {"method": "POST", "body": {"geojson": _polygon(box)}}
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
                            rows.append({**row, "record_type": "gfw_4wings_grid_cell",
                                "dataset": dataset, "source_dataset": dataset,
                                "coordinate_semantics": "aggregated_grid_cell_centre",
                                "source_url": url, "retrieved_at": _utc_now(),
                                "query_bbox": box})
    return {"status": "success", "source": "Global Fishing Watch API v3 4Wings",
            "dataset": dataset, "source_url": url, "retrieved_at": _utc_now(),
            "query": {"bbox": box, "start_date": start.isoformat(),
                      "end_date_exclusive": (end + timedelta(days=1)).isoformat(),
                      "filters": filters}, "records": rows, "record_count": len(rows),
            "rate_limit": payload.get("_darkfleet_rate_limit", {}),
            "limitations": ["4Wings report rows are spatial-temporal aggregates, not individual vessel tracks or exact detections."]}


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
        "public-global-encounter-events:latest",
        "public-global-loitering-events:latest",
        "public-global-gaps-events:latest",
        "public-global-port-visits-events:latest",
    ]
    body = {"datasets": datasets, "geometry": _polygon(box),
            "start-date": start.isoformat(),
            "end-date": (end + timedelta(days=1)).isoformat(),
            "timeseriesInterval": interval,
            "includes": ["TOTAL_COUNT", "TIME_SERIES"]}
    url = f"{BASE_URL}/api/v3/events/stats"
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
            "rate_limit": payload.get("_darkfleet_rate_limit", {}) if isinstance(payload, dict) else {}}


def search_vessels(
    query: str, *, token: str | None = None, limit: int = 10,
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
    params = [("datasets", VESSEL_DATASET), ("query", term), ("limit", str(limit))]
    for include in includes:
        params.append(("includes", str(include)))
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
            "source_url": url, "retrieved_at": _utc_now(), "dataset": VESSEL_DATASET,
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
              ("includes", "POTENTIAL_RELATED_SELF_REPORTED_INFO")]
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
    """Fetch insight indicators for known GFW vessel IDs using the documented POST form."""
    token = os.getenv("GFW_API_TOKEN") if token is None else token
    if not token:
        return _unavailable("GFW_API_TOKEN is not configured", "GFW Insights API v3")
    clean = []
    for vessel in vessels[:50]:
        dataset_id = str(vessel.get("datasetId") or VESSEL_DATASET).strip()
        vessel_id = str(vessel.get("vesselId") or "").strip()
        if vessel_id:
            clean.append({"datasetId": dataset_id, "vesselId": vessel_id})
    if not clean:
        return {"status": "success_no_candidates", "source": "GFW Insights API v3",
                "records": [], "record_count": 0,
                "notice": "No GFW vessel IDs were available for insights lookup."}
    body: dict[str, Any] = {"vessels": clean, "includes": INSIGHT_TYPES}
    if start_date:
        body["startDate"] = start_date
    if end_date:
        body["endDate"] = end_date
    url = f"{BASE_URL}/api/v3/insights/vessels"
    try:
        kwargs = {"method": "POST", "body": body}
        if opener is not None:
            kwargs["opener"] = opener
        payload = _request(url, token, **kwargs)
    except GFWError as exc:
        return {"status": "error", "source": "GFW Insights API v3",
                "source_url": url, "records": [], "record_count": 0,
                "error": {"message": str(exc), "http_status": exc.status,
                          "reason": exc.reason, "rate_limit": exc.rate_limit}}
    # Insights response is an object keyed by insight family (not an entries array).
    records = [payload] if isinstance(payload, dict) and payload else []
    return {"status": "success", "source": "GFW Insights API v3",
            "source_url": url, "retrieved_at": _utc_now(),
            "query": {"vessel_count": len(clean), "includes": INSIGHT_TYPES,
                      "start_date": start_date, "end_date": end_date},
            "records": records, "record_count": len(records), "data": payload,
            "rate_limit": payload.get("_darkfleet_rate_limit", {}) if isinstance(payload, dict) else {}}


def _candidate_queries(records: Iterable[Mapping[str, Any]], max_vessels: int) -> list[str]:
    candidates: list[str] = []
    seen: set[str] = set()
    for row in records:
        vessel = row.get("vessel") if isinstance(row.get("vessel"), Mapping) else {}
        for key in ("imo", "ssvid", "mmsi", "callsign", "name", "shipname"):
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
        "name": clean(row.get("name") or row.get("shipname") or row.get("nShipname")),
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
    # Search terms are independent. A small bounded pool keeps the daily job
    # within its wall-clock budget without creating an unbounded API burst.
    workers = min(5, len(terms)) if terms else 1
    with ThreadPoolExecutor(max_workers=workers) as pool:
        searches = list(pool.map(
            lambda term: search_vessels(term, token=token, limit=10, opener=opener),
            terms))
    vessel_records = []
    insight_ids = []
    seen_ids: set[str] = set()
    for result in searches:
        for entry in result.get("records", []):
            vessel_ids = []
            for group in ("selfReportedInfo", "registryInfo"):
                for identity in entry.get(group, []) if isinstance(entry.get(group), list) else []:
                    if isinstance(identity, Mapping) and identity.get("id"):
                        vessel_ids.append(str(identity["id"]))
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
    # Bound detail/insight requests to the API client maximum, and report the
    # number actually requested rather than the pre-cap candidate count.
    insight_ids = insight_ids[:50]
    details = fetch_vessels_by_ids(insight_ids, token=token, opener=opener)
    insights = fetch_vessel_insights(insight_ids, token=token, opener=opener)
    errors = [{"query": x.get("query"), "error": x.get("error")}
              for x in searches if x.get("status") == "error"]
    if details.get("status") == "error":
        errors.append({"source": "vessel_details", "error": details.get("error")})
    if insights.get("status") == "error":
        errors.append({"source": "insights", "error": insights.get("error")})
    state = "partial" if errors or any(x.get("status") != "success" for x in searches) else "success"
    return {"schema_version": "1.0", "status": state, "retrieved_at": _utc_now(),
            "searches": searches, "vessel_records": vessel_records,
            "vessel_details": details, "insights": insights, "candidate_search_count": len(searches),
            "unique_gfw_vessel_ids": len(insight_ids), "errors": errors,
            "notice": "Registry and AIS identity records are source-reported. Search hits are candidates, not confirmed identity merges. Ownership and authorization fields may be incomplete or historical; verify source dates and jurisdiction."}
