"""Aggregate scene-separated SAR candidate evaluations into a benchmark report."""
from __future__ import annotations

import json
import math
from pathlib import Path

from darkfleet.sar_evaluation import evaluate_sar_candidates


_DETECTOR_KEYS = (
    "detector",
    "input_band",
    "false_alarm_probability_parameter",
    "guard_cells",
    "reference_cells",
)


def _read_json(path: Path, role: str) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read {role} JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{role} JSON must be an object")
    return value


def evaluate_sar_benchmark(manifest_path, *, required_split: str = "test",
                           default_max_distance_m: float = 100.0) -> dict:
    """Evaluate multiple independent scenes and calculate macro/micro metrics.

    Manifest paths are resolved relative to the manifest file. Every scene must
    belong to the requested split. Detector settings must match across scenes.
    """
    manifest_file = Path(manifest_path).expanduser()
    if not required_split.strip():
        raise ValueError("required_split must be non-empty")
    if isinstance(default_max_distance_m, bool) or not math.isfinite(default_max_distance_m) or default_max_distance_m <= 0:
        raise ValueError("default_max_distance_m must be finite and > 0")
    manifest = _read_json(manifest_file, "benchmark manifest")
    scenes = manifest.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        raise ValueError("benchmark manifest must contain a non-empty scenes array")

    seen_ids = set()
    results = []
    detector_signature = None
    for index, entry in enumerate(scenes):
        if not isinstance(entry, dict):
            raise ValueError(f"scene entry {index} must be an object")
        scene_id = entry.get("scene_id")
        if not isinstance(scene_id, str) or not scene_id.strip():
            raise ValueError(f"scene entry {index} requires scene_id")
        if scene_id in seen_ids:
            raise ValueError(f"duplicate scene_id in benchmark manifest: {scene_id}")
        seen_ids.add(scene_id)
        split = entry.get("split")
        if split != required_split:
            raise ValueError(f"scene {scene_id} belongs to split {split!r}, expected {required_split!r}")
        for field in ("predictions", "annotations", "annotation_source", "annotation_license"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                raise ValueError(f"scene {scene_id} requires non-empty {field}")
        predictions_path = (manifest_file.parent / entry["predictions"]).resolve()
        annotations_path = (manifest_file.parent / entry["annotations"]).resolve()
        prediction_doc = _read_json(predictions_path, f"predictions for {scene_id}")
        metadata = prediction_doc.get("darkfleet_metadata") or {}
        if not isinstance(metadata, dict):
            raise ValueError(f"prediction metadata for {scene_id} must be an object")
        signature = {key: metadata.get(key) for key in _DETECTOR_KEYS}
        if any(value is None for value in signature.values()):
            raise ValueError(f"prediction file for {scene_id} is missing detector configuration metadata")
        if detector_signature is None:
            detector_signature = signature
        elif signature != detector_signature:
            raise ValueError(
                f"detector settings differ for scene {scene_id}; evaluate one configuration per benchmark"
            )
        max_distance = entry.get("max_distance_m", default_max_distance_m)
        area = entry.get("surveyed_area_km2")
        result = evaluate_sar_candidates(
            predictions_path, annotations_path,
            scene_id=scene_id,
            annotation_source=entry["annotation_source"],
            annotation_license=entry["annotation_license"],
            max_distance_m=max_distance,
            surveyed_area_km2=area,
        )
        results.append(result["summary"])

    total_tp = sum(row["true_positive_matches"] for row in results)
    total_fp = sum(row["false_positive_candidates"] for row in results)
    total_fn = sum(row["false_negative_labels"] for row in results)
    micro_precision = total_tp / (total_tp + total_fp) if total_tp + total_fp else (1.0 if total_fn == 0 else 0.0)
    micro_recall = total_tp / (total_tp + total_fn) if total_tp + total_fn else 1.0
    micro_f1 = 2 * micro_precision * micro_recall / (micro_precision + micro_recall) if micro_precision + micro_recall else 0.0
    macro_precision = sum(row["precision"] for row in results) / len(results)
    macro_recall = sum(row["recall"] for row in results) / len(results)
    macro_f1 = sum(row["f1"] for row in results) / len(results)
    localized = [(row["mean_localization_error_m"], row["true_positive_matches"]) for row in results if row["mean_localization_error_m"] is not None]
    weighted_localization = (
        sum(value * count for value, count in localized) / sum(count for _, count in localized)
        if localized else None
    )
    area_rows = [row for row in results if row["false_alarms_per_km2"] is not None]
    total_fp_area = sum(row["false_positive_candidates"] for row in area_rows)
    total_area = sum(row["surveyed_area_km2"] for row in area_rows)
    return {
        "evaluation": "multi_scene_point_localization_benchmark",
        "status": "benchmark_complete_for_supplied_scene_labels",
        "split": required_split,
        "scene_count": len(results),
        "detector_configuration": detector_signature,
        "micro_averaged": {
            "true_positive_matches": total_tp,
            "false_positive_candidates": total_fp,
            "false_negative_labels": total_fn,
            "precision": micro_precision,
            "recall": micro_recall,
            "f1": micro_f1,
            "weighted_mean_localization_error_m": weighted_localization,
            "false_alarms_per_km2": total_fp_area / total_area if area_rows and total_area > 0 else None,
            "surveyed_area_km2_included": total_area if area_rows else None,
        },
        "macro_averaged": {
            "precision": macro_precision,
            "recall": macro_recall,
            "f1": macro_f1,
        },
        "per_scene": results,
        "provenance": {
            "manifest_path": str(manifest_file.resolve()),
            "manifest_dataset": manifest.get("dataset"),
            "manifest_version": manifest.get("dataset_version"),
            "scene_ids": [row["scene_id"] for row in results],
        },
        "interpretation": {
            "true_negative_count": None,
            "scene_split_policy": "Only scenes in the requested split are evaluated. All chips/tiles/augmentations from an acquisition must remain in one split.",
            "configuration_policy": "All prediction files must report identical detector name, band, PFA, guard-cell and reference-cell settings.",
            "scope": "Point localisation only; no ship classification, AIS-dark classification, sanctions finding or legal determination.",
            "warning": "A benchmark is only as representative and complete as its supplied scene labels, surveyed-area documentation and scene diversity.",
        },
    }
