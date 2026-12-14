"""Convert SAR detector pixel boxes to WGS84 only when source GeoTIFF georeferencing exists.

This bridge fails closed for unreferenced chips. It never guesses a scene footprint,
pixel size, CRS, or acquisition time.
"""
from __future__ import annotations

import json
import math
from pathlib import Path


def georeference_ossdd_predictions(dataset_root, predictions_path, output_path) -> dict:
    """Write a GeoJSON point per detection using each source GeoTIFF's affine transform."""
    try:
        import rasterio
        from rasterio.warp import transform as reproject
    except ImportError as exc:
        raise RuntimeError("Install SAR geospatial dependencies: pip install -e '.[sar]'") from exc

    root = Path(dataset_root).expanduser().resolve()
    source = Path(predictions_path)
    output = Path(output_path)
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite existing GeoJSON: {output}")
    try:
        report = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read OSSDD inference report: {exc}") from exc
    if not isinstance(report, dict) or not isinstance(report.get("info"), dict) or not isinstance(report.get("predictions"), list):
        raise ValueError("Expected a DarkFleet OSSDD inference report")
    info = report["info"]
    if info.get("split") not in ("val", "test"):
        raise ValueError("Georeferencing is allowed only for validation or test inference reports")
    if info.get("not_georeferenced") is not True:
        raise ValueError("Expected pixel-space DarkFleet inference metadata")
    features = []
    raster_cache = {}
    try:
        for index, item in enumerate(report["predictions"], 1):
            if not isinstance(item, dict):
                raise ValueError("Malformed prediction entry")
            name = item.get("file_name")
            if not isinstance(name, str) or not name or Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError("Prediction contains an unsafe raster path")
            raster_path = (root / name).resolve()
            if root not in raster_path.parents or not raster_path.is_file():
                raise ValueError(f"Missing or unsafe prediction raster: {name}")
            if name not in raster_cache:
                with rasterio.open(raster_path) as src:
                    if src.crs is None:
                        raise ValueError(f"Raster has no CRS; refusing to guess geographic position: {name}")
                    if src.transform.is_identity:
                        raise ValueError(f"Raster has an identity affine transform; refusing to guess pixel size: {name}")
                    raster_cache[name] = (src.crs, src.transform, src.width, src.height)
            crs, affine, width, height = raster_cache[name]
            box = item.get("bbox")
            score = item.get("score")
            if not isinstance(box, list) or len(box) != 4 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in box):
                raise ValueError("Prediction has an invalid pixel bounding box")
            if box[2] <= 0 or box[3] <= 0 or not isinstance(score, (int, float)) or not math.isfinite(score) or not 0 <= score <= 1:
                raise ValueError("Prediction has invalid box dimensions or confidence")
            x, y, w, h = map(float, box)
            if x < 0 or y < 0 or x + w > width or y + h > height:
                raise ValueError(f"Prediction box lies outside raster dimensions: {name}")
            col, row = x + w / 2.0, y + h / 2.0
            px, py = rasterio.transform.xy(affine, row, col, offset="center")
            lon_list, lat_list = reproject(crs, "EPSG:4326", [px], [py])
            lon, lat = float(lon_list[0]), float(lat_list[0])
            if not (math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
                raise ValueError(f"Raster transform produced invalid WGS84 coordinates: {name}")
            features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {
                    "candidate_id": index,
                    "image_id": item.get("image_id"),
                    "file_name": name,
                    "score": float(score),
                    "bbox_pixel_xywh": [x, y, w, h],
                    "coordinate_method": "GeoTIFF affine transform; box center",
                    "human_review_required": True,
                    "not_a_vessel_identification": True,
                },
            })
    finally:
        raster_cache.clear()
    result = {
        "type": "FeatureCollection",
        "features": features,
        "darkfleet_metadata": {
            "detector": "DarkFleet-OSSDD-FasterRCNN",
            "dataset": "OSSDD",
            "split": info["split"],
            "polarization": info.get("polarization"),
            "checkpoint": info.get("checkpoint"),
            "coordinate_reference_system": "EPSG:4326",
            "coordinate_method": "Per-chip GeoTIFF CRS and affine transform; pixel bounding-box center",
            "not_georeferenced": False,
            "source_prediction_count": len(report["predictions"]),
            "georeferenced_candidate_count": len(features),
            "interpretation": "Geographic candidate points only when supported by embedded GeoTIFF georeferencing; not vessel identification.",
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    return result
