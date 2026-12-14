# Multi-scene Sentinel-1 candidate benchmark

This workflow aggregates per-scene point-localisation evaluations. It is designed for a held-out split (default `test`) and rejects duplicate scene IDs, scenes from a different split, and prediction files with inconsistent detector settings.

## Manifest format

Create a JSON manifest. Prediction and annotation paths are resolved relative to the manifest file:

```json
{
  "dataset": "Your labelled dataset",
  "dataset_version": "version-or-release",
  "scenes": [
    {
      "scene_id": "EXACT_SENTINEL1_SCENE_ID_A",
      "split": "test",
      "predictions": "predictions/scene_a.geojson",
      "annotations": "labels/scene_a.geojson",
      "annotation_source": "dataset release and annotation source",
      "annotation_license": "exact applicable terms",
      "max_distance_m": 100,
      "surveyed_area_km2": 25.0
    },
    {
      "scene_id": "EXACT_SENTINEL1_SCENE_ID_B",
      "split": "test",
      "predictions": "predictions/scene_b.geojson",
      "annotations": "labels/scene_b.geojson",
      "annotation_source": "dataset release and annotation source",
      "annotation_license": "exact applicable terms"
    }
  ]
}
```

Each prediction GeoJSON must include `darkfleet_metadata` with detector name, input band, false-alarm-probability parameter, guard cells and reference cells. These settings must be identical across all scenes in one benchmark. The detector currently records these values. Annotation GeoJSONs contain vessel-centre Point features in WGS84.

## Run

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli benchmark-sentinel1-cfar \
  --manifest data/benchmark/test_manifest.json \
  --split test \
  --max-distance-m 100 \
  --output data/processed/sar_benchmark.json
```

The report contains per-scene results, micro-averaged precision/recall/F1 (aggregated TP/FP/FN), macro-averaged scene metrics, and a TP-weighted mean localisation error. False alarms per km² are aggregated only over scenes with a documented exhaustively surveyed area. This means the density metric may represent only a subset of scenes; inspect the included surveyed-area total.

## Split discipline and limits

Use separate acquisition scenes for training, validation and test. Never split image chips, crops or augmentations from the same acquisition across partitions. The CLI evaluates only the requested split and refuses entries assigned to another split. Run parameter comparisons as separate benchmark manifests/runs; the tool rejects mixed CFAR settings within one run.

The report does not infer true negatives from sparse point labels. It is a point-localisation benchmark, not vessel/non-vessel classification, AIS-dark classification or sanctions-risk validation. Synthetic tests prove only the aggregation and validation logic. No real labelled Sentinel-1 acquisitions have yet been benchmarked. Dataset, annotation, imagery, model weights and source-code licenses must each be checked independently before commercial use.
