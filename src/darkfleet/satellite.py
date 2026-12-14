"""Sentinel-1 GRD scene discovery through the Copernicus Data Space STAC API.

This module discovers catalogue metadata only. It does not download imagery,
run vessel detection, or claim that any vessel was observed.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence
from urllib.request import Request, urlopen


CDSE_STAC_SEARCH_URL = "https://stac.opensearch.dataspace.copernicus.eu/v1/search"
SENTINEL1_GRD_COLLECTION = "sentinel-1-grd"
USER_AGENT = "DarkFleet-AI/0.1 (open-source maritime compliance research)"


def validate_bbox(bbox: Sequence[float]) -> list[float]:
    if isinstance(bbox, (str, bytes)) or len(bbox) != 4:
        raise ValueError("bbox must contain min_lon,min_lat,max_lon,max_lat")
    try:
        values = [float(value) for value in bbox]
    except (TypeError, ValueError) as exc:
        raise ValueError("bbox values must be numeric") from exc
    min_lon, min_lat, max_lon, max_lat = values
    if not (-180 <= min_lon < max_lon <= 180):
        raise ValueError("bbox longitude bounds must satisfy -180 <= min_lon < max_lon <= 180")
    if not (-90 <= min_lat < max_lat <= 90):
        raise ValueError("bbox latitude bounds must satisfy -90 <= min_lat < max_lat <= 90")
    return values


def validate_datetime_interval(value: str) -> str:
    if not isinstance(value, str) or "/" not in value:
        raise ValueError("datetime must be an ISO-8601 start/end interval separated by '/'")
    start, end = value.split("/", 1)

    def parse(part: str) -> datetime:
        try:
            parsed = datetime.fromisoformat(part.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("datetime interval must contain valid ISO-8601 timestamps") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("datetime interval timestamps must include a timezone")
        return parsed.astimezone(timezone.utc)

    start_dt, end_dt = parse(start), parse(end)
    if start_dt >= end_dt:
        raise ValueError("datetime interval start must be earlier than end")
    return value


def _asset_summary(assets: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(assets, Mapping):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for key, asset in assets.items():
        if not isinstance(asset, Mapping):
            continue
        item: dict[str, Any] = {}
        for field in ("title", "type", "roles", "href", "file:size", "eo:bands"):
            if field in asset:
                item[field] = asset[field]
        result[str(key)] = item
    return result


def _summarize_feature(feature: Mapping[str, Any]) -> dict[str, Any]:
    properties = feature.get("properties")
    if not isinstance(properties, Mapping):
        properties = {}
    return {
        "id": feature.get("id"),
        "collection": feature.get("collection", SENTINEL1_GRD_COLLECTION),
        "bbox": feature.get("bbox"),
        "geometry": feature.get("geometry"),
        "properties": dict(properties),
        "assets": _asset_summary(feature.get("assets")),
        "links": [
            {"rel": link.get("rel"), "href": link.get("href"), "type": link.get("type")}
            for link in feature.get("links", [])
            if isinstance(link, Mapping) and link.get("rel") in {"self", "collection", "via"}
        ] if isinstance(feature.get("links"), list) else [],
    }


def discover_sentinel1_grd(
    bbox: Sequence[float],
    datetime_interval: str,
    *,
    limit: int = 50,
    endpoint: str = CDSE_STAC_SEARCH_URL,
) -> dict[str, Any]:
    """Search Sentinel-1 GRD metadata for an AOI and time interval."""
    normalized_bbox = validate_bbox(bbox)
    normalized_interval = validate_datetime_interval(datetime_interval)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
        raise ValueError("limit must be an integer between 1 and 100")
    if endpoint != CDSE_STAC_SEARCH_URL:
        raise ValueError("Only the configured official Copernicus STAC endpoint is allowed")

    payload = {
        "collections": [SENTINEL1_GRD_COLLECTION],
        "bbox": normalized_bbox,
        "datetime": normalized_interval,
        "limit": limit,
    }
    request = Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/geo+json",
                 "User-Agent": USER_AGENT},
        method="POST",
    )
    with urlopen(request, timeout=60) as response:
        raw = response.read()
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Copernicus STAC returned a non-JSON response") from exc
    if not isinstance(document, Mapping) or document.get("type") != "FeatureCollection":
        raise ValueError("Copernicus STAC response was not a GeoJSON FeatureCollection")
    features = document.get("features")
    if not isinstance(features, list):
        raise ValueError("Copernicus STAC FeatureCollection did not contain a features array")

    items = [
        _summarize_feature(feature)
        for feature in features[:limit]
        if isinstance(feature, Mapping)
    ]
    return {
        "schema_version": "1.0",
        "source": "copernicus_data_space_stac",
        "catalogue_endpoint": endpoint,
        "collection": SENTINEL1_GRD_COLLECTION,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "search": {"bbox": normalized_bbox, "datetime": normalized_interval, "limit": limit},
        "returned_count": len(items),
        "items": items,
        "next_page_available": any(
            isinstance(link, Mapping) and link.get("rel") == "next"
            for link in document.get("links", [])
        ) if isinstance(document.get("links"), list) else False,
        "status": "catalogue_metadata_discovered",
        "notice": (
            "This result contains catalogue metadata only. No SAR raster was downloaded, "
            "no vessel was detected, and no AIS-dark or sanctions-risk conclusion is made. "
            "Imagery access and processing are separate steps."
        ),
    }
