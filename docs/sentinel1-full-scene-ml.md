# Experimental full-scene Sentinel-1 ML inference

This adds a tiled inference bridge from a selected OSSDD Faster R-CNN checkpoint to an already-preprocessed single-band Sentinel-1 GeoTIFF. It is intentionally separate from the OSSDD training/validation workflow and does not access or alter the held-out test split.

## Requirements

- A real Sentinel-1 GRD scene processed into a single-band GeoTIFF using a verified radiometric calibration and terrain-correction workflow (for example, the existing ESA SNAP graph pipeline).
- A valid GeoTIFF CRS and affine transform.
- A selected VV or VH checkpoint from the completed controlled training run.
- The operator must explicitly declare whether the input band is VV or VH; it must match the checkpoint polarization.
- Optional SAR/ML dependencies: `pip install -e ".[sar-ml]"`.

This command does not download Sentinel-1 data, execute SNAP, calibrate imagery, infer polarization from a generic GeoTIFF, or invent acquisition time. It does not run on the Android phone; use a free GitHub Actions CPU runner or another already-available CPU environment. Large scenes may exceed free runner time/memory limits.

## Example

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli infer-sentinel1-scene \
  --input data/processed/scene_VV_sigma0_terrain_corrected.tif \
  --checkpoint data/experiments/vv-vh-001/VV/best.pt \
  --polarization VV \
  --output data/processed/scene_VV_ml_candidates.geojson \
  --tile-size 512 --overlap 64 --batch-size 2 --device cpu
```

For VH, select the VH checkpoint and declare `--polarization VH`.

## What it does

- Reads the georeferenced single-band raster in overlapping 512-pixel tiles (64-pixel overlap by default).
- Applies the same per-chip 1st–99th percentile amplitude scaling used by the OSSDD experiment.
- Runs the selected Faster R-CNN checkpoint on CPU or CUDA.
- Converts tile-local boxes to full-scene pixel coordinates.
- Applies scene-wide non-maximum suppression to reduce duplicate boxes from overlapping tiles.
- Converts box centers to WGS84 using the source GeoTIFF affine transform and CRS.
- Writes a GeoJSON FeatureCollection with scores, pixel boxes, model provenance and explicit limitations.

## Scientific limits

This is an experimental domain-transfer test, not an operational ship detector. OSSDD chips and full Sentinel-1 scenes may differ in resolution, acquisition geometry, incidence angle, calibration, sea state, clutter, and preprocessing. The model's score is not a calibrated probability. The pipeline does not yet establish detection accuracy on independent, annotated full scenes, and it does not identify vessels. Every output is a candidate requiring human review. A real-world evaluation dataset with scene-separated ground truth is required before performance claims or operational use.

No paid service is required by the code. GitHub-hosted free runner availability and usage limits are controlled by GitHub and are not guaranteed; oversized scenes may need to be cropped into manageable AOIs.
