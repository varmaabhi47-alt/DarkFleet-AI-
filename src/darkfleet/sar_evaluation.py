"""Scene-level evaluation of SAR point candidates against labelled vessel centres.

This evaluator measures point localisation only. It does not infer vessel identity,
classify dark vessels, or establish wrongdoing.
"""
from __future__ import annotations

import json
import math
from pathlib import Path


def _load_points(path: Path, *, role: str) -> tuple[list[tuple[float, float]], dict]:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read {role} GeoJSON: {exc}") from exc
    if not isinstance(document, dict) or document.get("type") != "FeatureCollection":
        raise ValueError(f"{role} input must be a GeoJSON FeatureCollection")
    features = document.get("features")
    if not isinstance(features, list):
        raise ValueError(f"{role} GeoJSON must contain a features array")
    points = []
    for index, feature in enumerate(features):
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            raise ValueError(f"{role} feature {index} is malformed")
        geometry = feature.get("geometry")
        if not isinstance(geometry, dict) or geometry.get("type") != "Point":
            raise ValueError(f"{role} feature {index} must be a Point")
        coords = geometry.get("coordinates")
        if not isinstance(coords, list) or len(coords) < 2:
            raise ValueError(f"{role} feature {index} needs [longitude, latitude]")
        lon, lat = coords[:2]
        if (isinstance(lon, bool) or isinstance(lat, bool)
                or not isinstance(lon, (int, float)) or not isinstance(lat, (int, float))
                or not math.isfinite(lon) or not math.isfinite(lat)
                or not -180 <= lon <= 180 or not -90 <= lat <= 90):
            raise ValueError(f"{role} feature {index} has invalid WGS84 coordinates")
        props = feature.get("properties") or {}
        if role == "annotation":
            label = props.get("class", props.get("label", "vessel"))
            if str(label).strip().lower() not in {"vessel", "ship"}:
                raise ValueError(f"annotation feature {index} is not labelled vessel/ship")
        points.append((float(lon), float(lat)))
    return points, document


def _distance_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    dlat, dlon = lat2-lat1, lon2-lon1
    h = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return 6_371_008.8 * 2 * math.asin(min(1.0, math.sqrt(h)))


def evaluate_sar_candidates(predictions_path, annotations_path, *, scene_id: str,
                            annotation_source: str, annotation_license: str,
                            max_distance_m: float = 100.0,
                            surveyed_area_km2: float | None = None) -> dict:
    """Evaluate one scene using maximum-cardinality one-to-one point matching."""
    prediction_file = Path(predictions_path)
    annotation_file = Path(annotations_path)
    if not scene_id.strip():
        raise ValueError("scene_id is required; evaluate and split data by acquisition scene")
    if not annotation_source.strip() or not annotation_license.strip():
        raise ValueError("annotation source and license/terms must be recorded")
    if isinstance(max_distance_m, bool) or not math.isfinite(max_distance_m) or max_distance_m <= 0:
        raise ValueError("max_distance_m must be finite and > 0")
    if surveyed_area_km2 is not None and (
        isinstance(surveyed_area_km2, bool) or not math.isfinite(surveyed_area_km2)
        or surveyed_area_km2 <= 0
    ):
        raise ValueError("surveyed_area_km2 must be finite and > 0 when supplied")

    predictions, pred_doc = _load_points(prediction_file, role="prediction")
    annotations, ann_doc = _load_points(annotation_file, role="annotation")
    for role, doc in (("prediction", pred_doc), ("annotation", ann_doc)):
        meta = doc.get("darkfleet_metadata") or {}
        recorded_scene = meta.get("scene_id")
        if recorded_scene is not None and recorded_scene != scene_id:
            raise ValueError(f"{role} scene_id {recorded_scene!r} does not match requested {scene_id!r}")

    adjacency = []
    for pred in predictions:
        neighbours = [(j, _distance_m(pred, truth)) for j, truth in enumerate(annotations)]
        adjacency.append([j for j, dist in sorted(neighbours, key=lambda item: item[1])
                          if dist <= max_distance_m])

    truth_to_prediction = {}
    def assign(pred_index, seen):
        for truth_index in adjacency[pred_index]:
            if truth_index in seen:
                continue
            seen.add(truth_index)
            previous = truth_to_prediction.get(truth_index)
            if previous is None or assign(previous, seen):
                truth_to_prediction[truth_index] = pred_index
                return True
        return False

    for pred_index in range(len(predictions)):
        assign(pred_index, set())
    matches = []
    for truth_index, pred_index in truth_to_prediction.items():
        matches.append({
            "prediction_index": pred_index,
            "annotation_index": truth_index,
            "localization_error_m": _distance_m(predictions[pred_index], annotations[truth_index]),
        })
    matches.sort(key=lambda item: item["annotation_index"])
    tp = len(matches)
    fp = len(predictions) - tp
    fn = len(annotations) - tp
    precision = tp / (tp + fp) if tp + fp else (1.0 if fn == 0 else 0.0)
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2*precision*recall/(precision+recall) if precision+recall else 0.0
    errors = [item["localization_error_m"] for item in matches]
    summary = {
        "scene_id": scene_id,
        "prediction_count": len(predictions),
        "labelled_vessel_count": len(annotations),
        "true_positive_matches": tp,
        "false_positive_candidates": fp,
        "false_negative_labels": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "mean_localization_error_m": sum(errors)/len(errors) if errors else None,
        "median_localization_error_m": (sorted(errors)[len(errors)//2] if len(errors) % 2 else (sorted(errors)[len(errors)//2 - 1] + sorted(errors)[len(errors)//2]) / 2) if errors else None,
        "max_match_distance_m": max_distance_m,
        "surveyed_area_km2": surveyed_area_km2,
        "false_alarms_per_km2": fp/surveyed_area_km2 if surveyed_area_km2 is not None else None,
    }
    return {
        "evaluation": "single_scene_point_localization",
        "summary": summary,
        "matches": matches,
        "provenance": {
            "prediction_file": str(prediction_file),
            "annotation_file": str(annotation_file),
            "annotation_source": annotation_source,
            "annotation_license_or_terms": annotation_license,
        },
        "interpretation": {
            "true_negative_count": None,
            "true_negatives_note": "Not estimated: GeoJSON point labels do not define exhaustive surveyed negative area.",
            "false_alarm_density_note": "Reported only when the user supplies a documented surveyed_area_km2.",
            "split_policy": "Keep all acquisitions from a scene in one train/validation/test split; do not randomly split chips from the same scene across splits.",
            "scope": "Point localisation against supplied labels only; not vessel classification, AIS-dark classification, sanctions screening, or proof of wrongdoing.",
        },
        "status": "evaluation_complete_for_supplied_single_scene_labels",
    }
