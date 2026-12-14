# Sentinel-1 candidate evaluation

## Purpose

Evaluate point candidates emitted by the experimental CA-CFAR stage against independently labelled vessel-centre points for **one acquisition scene**. Matching is one-to-one and uses a configurable geodesic distance threshold.

## Inputs

- Predictions: the detector's GeoJSON FeatureCollection, with Point features in WGS84.
- Annotations: a GeoJSON FeatureCollection of Point features in WGS84. Each annotation must have `properties.class` equal to `vessel` or `ship`; absent class defaults to vessel and should be used only when the annotation file is known to contain vessel-only points.
- Scene identifier: exact Sentinel-1 scene/product ID.
- Annotation source and license/terms: required strings recorded in output provenance.

If an input GeoJSON includes `darkfleet_metadata.scene_id`, it must equal the supplied scene identifier. This prevents accidental cross-scene comparisons, but does not itself manage dataset splits.

## Command

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli evaluate-sentinel1-cfar \
  --predictions data/processed/scene_cfar_candidates.geojson \
  --annotations data/labels/scene_vessels.geojson \
  --scene-id EXACT_SENTINEL1_SCENE_ID \
  --annotation-source "Dataset/version or annotation URL" \
  --annotation-license "Applicable license and terms" \
  --max-distance-m 100 \
  --output data/processed/sar_evaluation.json
```

Optionally pass `--surveyed-area-km2` only when the scene area has been exhaustively reviewed and the measured area is documented. The report then includes false alarms per square kilometre. Do not use a scene's bounding-box area if it includes unreviewed water/land or unlabelled regions.

## Metrics and interpretation

- True positive: one prediction matched to one labelled vessel within the distance threshold.
- False positive: an unmatched candidate point.
- False negative: an unmatched labelled vessel point.
- Precision, recall and F1 are calculated from those counts.
- Mean and median localisation error are calculated for matched pairs only.
- True negatives are deliberately not estimated from point labels.
- False alarms/km² are omitted unless an exhaustively surveyed area is supplied.

The matcher maximizes the number of one-to-one matches; it does not identify ships or establish whether an AIS transmitter was absent or manipulated.

## Dataset splitting and licensing

Split by acquisition scene, not random image chips. All crops, tiles, augmentations and labels derived from one acquisition must remain in the same train, validation or test partition. Use separate geographic/time periods where feasible and report scene count, acquisition dates, sensor mode/polarization, coastline/port/open-water coverage, and annotation policy in any benchmark report.

Record dataset version, download date, source URL, annotation provenance and the exact license/terms. Evaluate dataset, pretrained weights, source code and underlying satellite imagery rights separately. Do not assume research-only datasets or checkpoints can be used commercially or redistributed.

## Limitations

This is a first reproducible evaluation primitive, not a benchmark suite. It does not yet calculate confidence-threshold curves, AP/mAP, vessel-size stratification, class confusion, or bootstrap confidence intervals. Labels may be incomplete or have uncertain centres; the chosen distance tolerance materially affects scores. Synthetic unit tests validate the calculation path only. No real Sentinel-1 scene has yet been evaluated.
