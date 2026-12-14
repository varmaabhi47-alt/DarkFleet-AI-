# Sentinel-1 CA-CFAR parameter sweep

The parameter sweep runs a bounded grid of CA-CFAR settings over multiple labelled scenes from exactly one dataset split. Use a validation split for selecting parameters. Do not tune on the final test scenes.

## Manifest

The JSON manifest contains scene raster and annotation paths relative to the manifest, plus a parameter grid:

```json
{
  "dataset": "Your labelled SAR dataset",
  "dataset_version": "release",
  "scenes": [
    {
      "scene_id": "EXACT_SCENE_ID",
      "split": "validation",
      "raster": "rasters/scene.tif",
      "annotations": "labels/scene.geojson",
      "annotation_source": "dataset release/source",
      "annotation_license": "exact terms"
    }
  ],
  "parameter_grid": {
    "pfa": [0.0001, 0.00001],
    "guard_cells": [1, 2],
    "reference_cells": [6, 8],
    "band": [1],
    "min_cluster_pixels": [1]
  }
}
```

This example creates 8 configurations. The default safety limits are 25 configurations, 20 scenes, 1,000,000 raster pixels per scene and 100,000 candidate pixels per scene. Limits can be lowered or raised explicitly by the CLI arguments, but large sweeps may consume substantial CPU and memory. Every output directory must be new; the tool refuses to reuse an existing directory.

## Run

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli sweep-sentinel1-cfar \
  --manifest data/benchmark/validation_sweep.json \
  --split validation \
  --max-configurations 25 \
  --max-scenes 20 \
  --max-pixels 1000000 \
  --output-dir data/processed/cfar_validation_sweep
```

Each configuration gets a directory containing the candidate GeoJSON for every scene. The root contains `parameter_sweep.json`, with per-scene metrics and configurations ranked by micro F1, then precision. Detector outputs retain the scene ID and all parameter settings.

## Correct use

- Use validation scenes to select PFA, guard/reference windows and clustering settings.
- Freeze the chosen configuration.
- Evaluate it once on a separate, untouched test split with `benchmark-sentinel1-cfar`.
- Keep all chips/crops/augmentations from one acquisition in the same split.
- Preserve the dataset version, annotation source and exact terms.
- Inspect per-scene results; a high aggregate score can hide poor performance in a particular environment.

The sweep reports point localisation only. It does not estimate true negatives from sparse point labels or validate ship classification, AIS-dark status, or sanctions-risk conclusions. Synthetic tests validate code paths only; no real Sentinel-1 scene has yet been swept.
