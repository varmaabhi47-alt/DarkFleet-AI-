"""Global Fishing Watch API v3 adapter (standard library only).

Important API distinction: the SAR 4Wings report is an aggregated grid, not
an individual-detection endpoint. Returned coordinates are grid-cell centres
and detections is a count. Never represent those cells as exact vessel points.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

BASE_URL = "https://gateway.api.globalfishingwatch.org"
API_VERSION = "v3"
SAR_DATASET = "public-global-sar-presence:latest"
EVENT_DATASETS = {
    "encounter": "public-global-encounters-events:latest",
    "loitering": "public-global-loitering-events:latest",
    "ais_gap": "public-global-gaps-events:latest",
}
EVENT_TYPES = {
    "encounter": ["ENCOUNTER"],
    "loitering": ["LOITERING"],
    "ais_gap": ["GAP_START", "GAP"],
}

class GFWError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, reason: str | None = None,
                 rate_limit: dict[str,int] | None = None):
        super().__init__(message)
        self.status, self.reason, self.rate_limit = status, reason, rate_limit or {}

def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()

def _rate_limit_headers(headers: Any) -> dict[str, int]:
    names=("x-ratelimit-daily-limit-requests","x-ratelimit-monthly-limit-requests",
           "x-ratelimit-daily-remaining-requests","x-ratelimit-monthly-remaining-requests",
           "x-ratelimit-daily-reset-hours","x-ratelimit-monthly-reset-days")
    result={}
    for name in names:
        value=headers.get(name) if headers is not None else None
        if value is not None:
            try: result[name]=int(value)
            except (TypeError,ValueError): continue
    return result

def _bbox(value: str | list[float]) -> list[float]:
    parts = [float(x.strip()) for x in value.split(",")] if isinstance(value, str) else [float(x) for x in value]
    if len(parts) != 4:
        raise ValueError("bbox must be min_lon,min_lat,max_lon,max_lat")
    west, south, east, north = parts
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("bbox coordinates are outside WGS84 bounds or reversed")
    return parts

def _polygon(bbox: list[float]) -> dict[str, Any]:
    west, south, east, north = bbox
    return {"type": "Polygon", "coordinates": [[[west,south],[east,south],[east,north],[west,north],[west,south]]]}

def _request(url: str, token: str, *, method: str = "GET", body: dict | None = None,
             timeout: int = 12, opener: Callable = urllib.request.urlopen) -> Any:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "DarkFleet-AI research client",
    })
    for attempt in range(3):
        try:
            with opener(req, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
                if isinstance(payload,dict):
                    payload["_darkfleet_rate_limit"]=_rate_limit_headers(getattr(response,"headers",None))
                return payload
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:1000]
            rate_limit = _rate_limit_headers(exc.headers)
            if exc.code == 429 and attempt < 2:
                time.sleep(2 ** attempt)
                continue
            if exc.code == 429:
                raise GFWError("GFW rate limit reached after bounded retries", status=429, reason=detail, rate_limit=rate_limit) from exc
            raise GFWError("GFW request failed", status=exc.code, reason=detail) from exc
        except urllib.error.URLError as exc:
            raise GFWError("GFW network error", reason=str(exc.reason)) from exc
        except (TimeoutError, json.JSONDecodeError) as exc:
            raise GFWError("GFW timeout or invalid JSON response", reason=str(exc)) from exc

def fetch_sar_unmatched(bbox: str | list[float], days: int = 7, *, token: str | None = None,
                        now: datetime | None = None, opener: Callable = urllib.request.urlopen) -> dict[str, Any]:
    token = os.getenv("GFW_API_TOKEN") if token is None else token
    if not token:
        return {"status":"skipped_missing_credentials","source":"Global Fishing Watch API v3",
                "records":[],"error":{"reason":"GFW_API_TOKEN is not configured"}}
    if not 1 <= int(days) <= 30:
        raise ValueError("days must be between 1 and 30")
    box = _bbox(bbox)
    end = (now or datetime.now(timezone.utc)).date()
    start = end - timedelta(days=int(days)-1)
    params = urllib.parse.urlencode([
        ("spatial-resolution","HIGH"),("temporal-resolution","HOURLY"),
        ("datasets[0]",SAR_DATASET),("date-range",f"{start.isoformat()},{(end + timedelta(days=1)).isoformat()}"),
        ("format","JSON"),("filters[0]","matched='false'"),
    ])
    url = f"{BASE_URL}/v3/4wings/report?{params}"
    body = {"geojson": _polygon(box)}
    try:
        payload = _request(url, token, method="POST", body=body, opener=opener)
    except GFWError as exc:
        return {"status":"error","source":"Global Fishing Watch API v3 4Wings","api_version":API_VERSION,
                "retrieved_at":_utc_now(),"source_url":url,"records":[],
                "error":{"message":str(exc),"http_status":exc.status,"reason":exc.reason},"rate_limit":exc.rate_limit}
    entries = payload.get("entries", []) if isinstance(payload, dict) else []
    rows = []
    for group in entries:
        if isinstance(group, dict):
            for dataset_rows in group.values():
                if isinstance(dataset_rows, list):
                    for row in dataset_rows:
                        if isinstance(row, dict):
                            rows.append({**row, "record_type":"sar_unmatched_grid_cell",
                                "coordinate_semantics":"aggregated_grid_cell_centre",
                                "source_dataset":SAR_DATASET,"source_url":url,
                                "retrieved_at":_utc_now(),"api_version":API_VERSION,
                                "query_bbox":box})
    return {"status":"success","source":"Global Fishing Watch API v3 4Wings",
        "api_version":API_VERSION,"source_url":url,"retrieved_at":_utc_now(),
        "query":{"bbox":box,"start_date":start.isoformat(),"end_date_exclusive":(end + timedelta(days=1)).isoformat(),
                 "filter":"matched='false'","spatial_resolution":"HIGH","temporal_resolution":"HOURLY"},
        "records":rows,"record_count":len(rows),"rate_limit":payload.get("_darkfleet_rate_limit",{}),
        "limitations":["SAR output is aggregated by grid cell; lat/lon are cell centres, not exact vessel positions.",
                       "A GFW unmatched SAR detection is not proof of AIS evasion or sanctions breach.",
                       "GFW data access and use must comply with its current non-commercial research terms."]}

def fetch_events(bbox: str | list[float], days: int = 7, *, token: str | None = None,
                 page_size: int = 500, max_pages: int = 10,
                 opener: Callable = urllib.request.urlopen) -> dict[str, Any]:
    token = os.getenv("GFW_API_TOKEN") if token is None else token
    if not token:
        return {"status":"skipped_missing_credentials","source":"Global Fishing Watch API v3",
                "records":[],"error":{"reason":"GFW_API_TOKEN is not configured"}}
    if not 1 <= int(days) <= 30 or not 1 <= page_size <= 1000 or not 1 <= max_pages <= 10:
        raise ValueError("days/page_size/max_pages outside safe bounds")
    box = _bbox(bbox)
    end = datetime.now(timezone.utc).date()
    start = end - timedelta(days=int(days)-1)
    all_records, page_status = [], []
    for kind, dataset in EVENT_DATASETS.items():
        offset = 0
        for page in range(max_pages):
            params = urllib.parse.urlencode({"offset":offset,"limit":page_size})
            url = f"{BASE_URL}/v3/events?{params}"
            body = {"datasets":[dataset],"types":EVENT_TYPES[kind],
                    "startDate":start.isoformat(),"endDate":(end + timedelta(days=1)).isoformat(),
                    "geometry":_polygon(box),"includes":[]}
            try:
                payload = _request(url, token, method="POST", body=body, opener=opener)
            except GFWError as exc:
                page_status.append({"type":kind,"status":"error","http_status":exc.status,"reason":exc.reason,"rate_limit":exc.rate_limit})
                break
            entries = payload.get("entries", []) if isinstance(payload, dict) else []
            for row in entries:
                if isinstance(row, dict):
                    all_records.append({**row,"record_type":kind,"source_dataset":dataset,
                        "source_url":url,"retrieved_at":_utc_now(),"api_version":API_VERSION,
                        "query_bbox":box,"query_start_date":start.isoformat(),
                        "query_end_date_exclusive":(end + timedelta(days=1)).isoformat()})
            # GFW documents nextOffset as the authoritative cursor. If it is
            # absent but total is present, derive the next cursor from the
            # returned page so a valid collection is not silently truncated.
            next_offset = payload.get("nextOffset")
            total = payload.get("total")
            if next_offset is None and total is not None and entries:
                candidate = offset + len(entries)
                if candidate < int(total):
                    next_offset = candidate
            page_status.append({"type":kind,"page":page+1,"offset":offset,"returned":len(entries),
                "total":total,"next_offset":next_offset,
                "rate_limit":payload.get("_darkfleet_rate_limit",{})})
            if next_offset is None or not entries or int(next_offset) <= offset:
                break
            if page == max_pages - 1:
                page_status[-1]["truncated"] = True
                page_status[-1]["next_offset"] = int(next_offset)
                page_status[-1]["remaining_estimate"] = (
                    max(0, int(total) - int(next_offset)) if total is not None else None
                )
                break
            offset = int(next_offset)
    event_status = "partial" if any(p.get("status")=="error" or p.get("truncated") for p in page_status) else "success"
    return {"status":event_status,"source":"Global Fishing Watch API v3 Events",
        "api_version":API_VERSION,"retrieved_at":_utc_now(),"query":{"bbox":box,
        "start_date":start.isoformat(),"end_date_exclusive":(end + timedelta(days=1)).isoformat()},
        "pages":page_status,"records":all_records,"record_count":len(all_records),
        "rate_limit":next((p.get("rate_limit") for p in reversed(page_status) if p.get("rate_limit")),{}),
        "error": next((p for p in page_status if p.get("status")=="error"),None),
        "limitations":["Events are model-derived research indicators and require contextual review.",
                       "GFW data access and use must comply with its current non-commercial research terms."]}

def fetch_all(bbox: str | list[float], days: int = 7, **kwargs: Any) -> dict[str, Any]:
    token = kwargs.pop("token", None)
    page_size = kwargs.pop("page_size", 500)
    max_pages = kwargs.pop("max_pages", 10)
    sar = fetch_sar_unmatched(bbox, days, token=token, **kwargs)
    events = fetch_events(bbox, days, token=token, page_size=page_size,
                          max_pages=max_pages, **kwargs)
    records = sar.get("records", []) + events.get("records", [])
    statuses = [sar.get("status"), events.get("status")]
    status = "success" if all(x=="success" for x in statuses) else ("partial" if "success" in statuses else statuses[0])
    return {"schema_version":"1.0","status":status,"retrieved_at":_utc_now(),
            "sources":{"sar":sar,"events":events},"records":records,"record_count":len(records)}
