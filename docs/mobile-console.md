# DarkFleet Field Console (Android)

The Field Console is a single-file, mobile-first report viewer at `docs/index.html`. It uses plain HTML, CSS and JavaScript; no build step, Node.js, local server, app installation, API key or paid service is required.

## Open it on Android

For a hosted copy, enable GitHub Pages once:

1. Open this repository on GitHub.
2. Open **Settings → Pages**.
3. Under **Build and deployment**, choose **Deploy from a branch**.
4. Select branch `feature/mobile-field-dashboard` and folder `/docs`, then save.
5. Open the Pages URL GitHub displays. You can bookmark it in Chrome on Android.

The dashboard source can also be opened directly from the repository at `docs/index.html`; GitHub Pages is the convenient browser-hosted option.

## Load a report

1. Export a DarkFleet SAR–AIS association JSON or OSSDD detector inference JSON from the pipeline.
2. Save the JSON on the Android phone (for example, in Downloads).
3. Open the Field Console and tap **Choose JSON report**.
4. Select the report. The browser reads it locally; the report contents are not sent to a DarkFleet server.

Supported report formats:
- SAR–AIS association output containing an `associations` array. Candidate points are mapped only when the report contains WGS84 coordinates.
- OSSDD detector inference output containing `info` and `predictions`. Bounding boxes are displayed in image-pixel coordinates and are deliberately not placed on a geographic map.

Map tiles require an internet connection and are provided by OpenStreetMap. The rest of the report viewer works without map tiles. No third-party map API key is used.

## Important interpretation limits

- A nearby AIS report is a correspondence candidate, not proof that the AIS-reported vessel is the SAR target.
- No nearby AIS report means only that none was found in the supplied AIS records and selected time/distance window. It does not establish a dark vessel, AIS shutdown, spoofing or wrongdoing.
- OSSDD detector boxes are pixel-space outputs. They are not georeferenced positions.
- The console is an evidence viewer, not a live vessel tracker, automatic identity resolver or legal decision system. Full-scene OSSDD-to-Sentinel-1 model transfer remains experimental and unvalidated; candidate pins are not confirmed vessels.

## Experimental detector-to-AIS bridge

When a trained detector report has been generated, the optional bridge can convert pixel-space box centers into WGS84 points **only if** each source GeoTIFF contains a valid CRS and affine transform:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli georeference-ossdd-predictions \
  --dataset-root data/ossdd \
  --predictions data/processed/ossdd_vv_predictions.json \
  --output data/processed/ossdd_vv_candidates.geojson
```

Then the georeferenced candidates can be compared with a supplied AIS JSONL file:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli associate-sar-candidates-ais \
  --predictions data/processed/ossdd_vv_candidates.geojson \
  --ais-file data/processed/decoded_ais.jsonl \
  --scene-acquired-at "REPLACE_WITH_VERIFIED_SCENE_TIME" \
  --output data/processed/ossdd_vv_ais_associations.json
```

Replace the timestamp only with a verified acquisition time from source metadata. The OSSDD materializer does not invent or infer an acquisition timestamp. If the TIFF has no CRS or usable affine transform, georeferencing stops with an error; do not add guessed coordinates. These are candidate correspondences for human review, not vessel identification.

## Detection engine status

The experimental OSSDD detector is a Faster R-CNN MobileNetV3-Large-FPN model with a two-class output (background and ship). The CLI supports inference with a selected checkpoint:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli infer-ossdd-detector \
  --dataset-root data/ossdd \
  --coco data/processed/ossdd_val_vv.json \
  --checkpoint data/experiments/vv-vh-001/VV/best.pt \
  --output data/processed/ossdd_vv_validation_predictions.json \
  --batch-size 2 --device cpu --score-floor 0.001
```

The controlled training workflow now schedules inference for both selected VV and VH checkpoints on the validation chips, then reports AP50, precision, recall, F1, false positives and false negatives at a fixed 0.5 score threshold. The official test split remains excluded. These are prototype chip-level metrics; they are not evidence of operational accuracy over arbitrary Sentinel-1 scenes.

For Android use, run model inference on a free remote CPU workflow and open the resulting JSON report in the Field Console. The phone is only the viewer/controller; it does not download model weights or run neural-network inference locally.
