"""Conservative temporal/spatial joins between AIS reports and Sentinel-1 footprints.

A match means only that a source-reported AIS position falls within a scene
footprint near the scene acquisition time. It is not a SAR vessel detection.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
from typing import Any, Iterable, Mapping, Sequence


def _parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _unwrap_ring(ring: Sequence[Sequence[Any]], reference_lon: float) -> list[tuple[float, float]]:
    points: list[tuple[float, float]] = []
    previous_lon: float | None = None
    for coordinate in ring:
        if not isinstance(coordinate, (list, tuple)) or len(coordinate) < 2:
            return []
        try:
            lon, lat = float(coordinate[0]), float(coordinate[1])
        except (TypeError, ValueError):
            return []
        if not -90 <= lat <= 90 or not -180 <= lon <= 180:
            return []
        if previous_lon is None:
            lon = reference_lon + ((lon - reference_lon + 180) % 360 - 180)
        else:
            lon = previous_lon + ((lon - previous_lon + 180) % 360 - 180)
        points.append((lon, lat))
        previous_lon = lon
    return points


def _point_on_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> bool:
    cross = (px - ax) * (by - ay) - (py - ay) * (bx - ax)
    if abs(cross) > 1e-10:
        return False
    return min(ax, bx) - 1e-10 <= px <= max(ax, bx) + 1e-10 and min(ay, by) - 1e-10 <= py <= max(ay, by) + 1e-10


def _inside_ring(lon: float, lat: float, ring: Sequence[Sequence[Any]]) -> bool:
    points = _unwrap_ring(ring, lon)
    if len(points) < 4:
        return False
    inside = False
    previous = points[-1]
    for current in points:
        if _point_on_segment(lon, lat, previous[0], previous[1], current[0], current[1]):
            return True
        x1, y1 = previous
        x2, y2 = current
        if (y1 > lat) != (y2 > lat):
            crossing_lon = (x2 - x1) * (lat - y1) / (y2 - y1) + x1
            if lon < crossing_lon:
                inside = not inside
        previous = current
    return inside


def point_in_geojson_geometry(lon: float, lat: float, geometry: Mapping[str, Any]) -> bool:
    """Return whether a WGS84 point falls inside a GeoJSON Polygon/MultiPolygon."""
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        return False
    if not isinstance(geometry, Mapping):
        return False
    geometry_type = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if geometry_type == "Polygon":
        polygons = [coordinates]
    elif geometry_type == "MultiPolygon":
        polygons = coordinates
    else:
        return False
    if not isinstance(polygons, list):
        return False

    for polygon in polygons:
        if not isinstance(polygon, list) or not polygon:
            continue
        outer = polygon[0]
        if not isinstance(outer, list) or not _inside_ring(lon, lat, outer):
            continue
        holes = polygon[1:]
        if not any(isinstance(hole, list) and _inside_ring(lon, lat, hole) for hole in holes):
            return True
    return False


def _scene_time_window(properties: Mapping[str, Any]) -> tuple[datetime, datetime] | None:
    start = _parse_timestamp(properties.get("start_datetime"))
    end = _parse_timestamp(properties.get("end_datetime"))
    if start and end and start <= end:
        return start, end
    instant = _parse_timestamp(properties.get("datetime"))
    if instant:
        return instant, instant
    return None


def match_ais_to_sentinel1_scenes(
    ais_observations: Iterable[Mapping[str, Any]],
    catalogue_items: Iterable[Mapping[str, Any]],
    *,
    time_tolerance_minutes: float = 15.0,
) -> dict[str, Any]:
    """Find AIS reports inside scene footprints and acquisition windows."""
    if (not isinstance(time_tolerance_minutes, (int, float))
            or not math.isfinite(time_tolerance_minutes) or time_tolerance_minutes < 0):
        raise ValueError("time_tolerance_minutes must be a finite non-negative number")
    tolerance = timedelta(minutes=float(time_tolerance_minutes))
    scenes = [dict(item) for item in catalogue_items if isinstance(item, Mapping)]
    valid_scenes: list[tuple[dict[str, Any], Mapping[str, Any], tuple[datetime, datetime]]] = []
    rejected_scenes = 0
    for scene in scenes:
        props = scene.get("properties")
        geometry = scene.get("geometry")
        window = _scene_time_window(props) if isinstance(props, Mapping) else None
        if (not isinstance(geometry, Mapping) or window is None
                or scene.get("collection") not in {None, "sentinel-1-grd"}):
            rejected_scenes += 1
            continue
        valid_scenes.append((scene, geometry, window))

    matches: list[dict[str, Any]] = []
    rejected_ais = 0
    checked_ais = 0
    for observation in ais_observations:
        if not isinstance(observation, Mapping):
            rejected_ais += 1
            continue
        checked_ais += 1
        timestamp = _parse_timestamp(observation.get("timestamp"))
        mmsi = str(observation.get("mmsi", "")).strip()
        if len(mmsi) != 9 or not mmsi.isdigit() or mmsi == "000000000":
            timestamp = None
        try:
            lat, lon = float(observation.get("latitude")), float(observation.get("longitude"))
        except (TypeError, ValueError):
            timestamp, lat, lon = None, None, None
        if timestamp is None or lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            rejected_ais += 1
            continue
        for scene, geometry, (start, end) in valid_scenes:
            if timestamp < start - tolerance or timestamp > end + tolerance:
                continue
            if not point_in_geojson_geometry(lon, lat, geometry):
                continue
            matches.append({
                "match_type": "ais_spatial_temporal_overlap",
                "human_review_required": True,
                "not_a_satellite_detection": True,
                "mmsi": mmsi,
                "ais_timestamp": observation.get("timestamp"),
                "ais_source_id": observation.get("source_id"),
                "ais_source_url": observation.get("source_url"),
                "latitude": lat,
                "longitude": lon,
                "scene_id": scene.get("id"),
                "scene_collection": scene.get("collection"),
                "scene_datetime": scene.get("properties", {}).get("datetime"),
                "scene_start_datetime": scene.get("properties", {}).get("start_datetime"),
                "scene_end_datetime": scene.get("properties", {}).get("end_datetime"),
                "scene_assets": sorted((scene.get("assets") or {}).keys()) if isinstance(scene.get("assets"), Mapping) else [],
            })

    return {
        "schema_version": "1.0",
        "method": "point_in_scene_footprint_and_acquisition_time_window",
        "time_tolerance_minutes": float(time_tolerance_minutes),
        "ais_observations_checked": checked_ais,
        "ais_observations_rejected": rejected_ais,
        "catalogue_scenes_checked": len(valid_scenes),
        "catalogue_scenes_rejected": rejected_scenes,
        "candidate_overlap_count": len(matches),
        "candidate_overlaps": matches,
        "status": "ais_scene_overlap_candidates_only",
        "human_review_required": bool(matches),
        "notice": (
            "A candidate means only that an AIS report falls inside a Sentinel-1 scene footprint "
            "near its acquisition time. It does not establish that the vessel is visible in the SAR "
            "image, that a dark vessel exists, or that AIS manipulation occurred. Scene metadata "
            "and AIS reports retain their own source limitations."
        ),
    }
