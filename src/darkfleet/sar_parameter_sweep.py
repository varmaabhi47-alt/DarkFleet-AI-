"""Bounded CA-CFAR parameter sweeps over scene-separated labelled SAR data."""
from __future__ import annotations

import itertools
import json
import math
from pathlib import Path

from darkfleet.sar_cfar import detect_sentinel1_cfar
from darkfleet.sar_evaluation import evaluate_sar_candidates


_GRID_KEYS = ("pfa", "guard_cells", "reference_cells", "band", "min_cluster_pixels")


def run_sar_parameter_sweep(manifest_path, output_directory, *, required_split="test",
                            max_configurations=25, max_scenes=20,
                            max_distance_m=100.0, max_pixels=1_000_000,
                            max_candidates=100_000) -> dict:
    """Run each CFAR parameter combination on every scene in one held-out split."""
    manifest_file = Path(manifest_path).expanduser()
    output_root = Path(output_directory).expanduser()
    if not required_split.strip():
        raise ValueError("required_split must be non-empty")
    for name, value in (("max_configurations", max_configurations), ("max_scenes", max_scenes),
                        ("max_pixels", max_pixels), ("max_candidates", max_candidates)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError(f"{name} must be an integer >= 1")
    if isinstance(max_distance_m, bool) or not math.isfinite(max_distance_m) or max_distance_m <= 0:
        raise ValueError("max_distance_m must be finite and > 0")
    if output_root.exists():
        raise FileExistsError(f"Refusing to reuse existing sweep output directory: {output_root}")

    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read sweep manifest: {exc}") from exc
    if not isinstance(manifest, dict) or not isinstance(manifest.get("scenes"), list) or not manifest["scenes"]:
        raise ValueError("sweep manifest must contain a non-empty scenes array")
    grid = manifest.get("parameter_grid")
    if not isinstance(grid, dict):
        raise ValueError("sweep manifest requires parameter_grid")
    values = {}
    for key in _GRID_KEYS:
        raw = grid.get(key)
        if not isinstance(raw, list) or not raw:
            raise ValueError(f"parameter_grid.{key} must be a non-empty array")
        values[key] = raw
    combinations = list(itertools.product(*(values[key] for key in _GRID_KEYS)))
    if len(combinations) > max_configurations:
        raise ValueError(f"parameter grid has {len(combinations)} configurations; safety limit is {max_configurations}")

    scenes = manifest["scenes"]
    if len(scenes) > max_scenes:
        raise ValueError(f"manifest has {len(scenes)} scenes; safety limit is {max_scenes}")
    scene_ids = set()
    prepared = []
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            raise ValueError(f"scene entry {index} must be an object")
        scene_id = scene.get("scene_id")
        if not isinstance(scene_id, str) or not scene_id.strip():
            raise ValueError(f"scene entry {index} requires scene_id")
        if scene_id in scene_ids:
            raise ValueError(f"duplicate scene_id: {scene_id}")
        scene_ids.add(scene_id)
        if scene.get("split") != required_split:
            raise ValueError(f"scene {scene_id} is not in requested split {required_split!r}")
        for field in ("raster", "annotations", "annotation_source", "annotation_license"):
            if not isinstance(scene.get(field), str) or not scene[field].strip():
                raise ValueError(f"scene {scene_id} requires non-empty {field}")
        raster = (manifest_file.parent / scene["raster"]).resolve()
        annotation = (manifest_file.parent / scene["annotations"]).resolve()
        if not raster.is_file():
            raise ValueError(f"raster for scene {scene_id} does not exist: {raster}")
        if not annotation.is_file():
            raise ValueError(f"annotations for scene {scene_id} do not exist: {annotation}")
        prepared.append((scene, raster, annotation))

    output_root.mkdir(parents=True, exist_ok=False)
    reports = []
    for config_index, values_tuple in enumerate(combinations, 1):
        config = dict(zip(_GRID_KEYS, values_tuple))
        config_dir = output_root / f"config_{config_index:02d}"
        config_dir.mkdir()
        scene_results = []
        for scene_index, (scene, raster, annotation) in enumerate(prepared, 1):
            prediction_path = config_dir / f"scene_{scene_index:03d}.geojson"
            detection = detect_sentinel1_cfar(
                raster, prediction_path,
                band=config["band"], pfa=config["pfa"],
                guard_cells=config["guard_cells"],
                reference_cells=config["reference_cells"],
                min_cluster_pixels=config["min_cluster_pixels"],
                max_pixels=max_pixels, max_candidates=max_candidates,
                scene_id=scene["scene_id"],
            )
            evaluation = evaluate_sar_candidates(
                prediction_path, annotation,
                scene_id=scene["scene_id"],
                annotation_source=scene["annotation_source"],
                annotation_license=scene["annotation_license"],
                max_distance_m=scene.get("max_distance_m", max_distance_m),
                surveyed_area_km2=scene.get("surveyed_area_km2"),
            )
            scene_results.append(evaluation["summary"])
        tp = sum(item["true_positive_matches"] for item in scene_results)
        fp = sum(item["false_positive_candidates"] for item in scene_results)
        fn = sum(item["false_negative_labels"] for item in scene_results)
        precision = tp/(tp+fp) if tp+fp else (1.0 if fn == 0 else 0.0)
        recall = tp/(tp+fn) if tp+fn else 1.0
        f1 = 2*precision*recall/(precision+recall) if precision+recall else 0.0
        reports.append({
            "configuration_id": f"config_{config_index:02d}",
            "parameters": config,
            "micro_averaged": {
                "true_positive_matches": tp,
                "false_positive_candidates": fp,
                "false_negative_labels": fn,
                "precision": precision,
                "recall": recall,
                "f1": f1,
            },
            "per_scene": scene_results,
            "candidate_directory": str(config_dir.resolve()),
        })
    reports.sort(key=lambda item: (-item["micro_averaged"]["f1"], -item["micro_averaged"]["precision"], item["configuration_id"]))
    result = {
        "evaluation": "scene_separated_cfar_parameter_sweep",
        "status": "sweep_complete_for_supplied_scene_labels",
        "split": required_split,
        "scene_count": len(prepared),
        "configuration_count": len(reports),
        "dataset": manifest.get("dataset"),
        "dataset_version": manifest.get("dataset_version"),
        "scene_ids": [scene[0]["scene_id"] for scene in prepared],
        "ranked_configurations": reports,
        "best_configuration_by_micro_f1": reports[0]["configuration_id"],
        "limits": {
            "max_configurations": max_configurations,
            "max_scenes": max_scenes,
            "max_pixels_per_scene": max_pixels,
            "max_candidates_per_scene": max_candidates,
        },
        "interpretation": {
            "true_negative_count": None,
            "selection_warning": "Do not tune and report final performance on the same scenes. Use validation scenes for parameter selection and a separate untouched test split for final reporting.",
            "scope": "CFAR parameter comparison for point localisation only; not vessel classification, AIS-dark classification or sanctions-risk validation.",
            "data_warning": "Synthetic tests validate workflow mechanics only. Scores are meaningful only when annotations are complete, accurately located and lawfully usable.",
        },
        "output_directory": str(output_root.resolve()),
    }
    report_path = output_root / "parameter_sweep.json"
    result["report_path"] = str(report_path.resolve())
    report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    return result
