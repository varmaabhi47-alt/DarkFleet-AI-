# SAR vessel-detection model and dataset review

Research snapshot: 14 December 2026. This is a licensing and engineering screen, not legal advice.

## Decision

Do not adopt xView3 or OSSDD as the default training corpus for a commercial DarkFleet service without separate permission. Build the first independent detector around datasets whose licenses and upstream image rights are compatible with the intended use. Treat model weights, source code, annotations, and underlying satellite imagery as separate rights-bearing components.

## Candidate review

| Candidate | What it offers | Published terms / caveat | Current decision |
|---|---|---|---|
| [xView3 dataset](https://xviewdataset.org/terms.html) | Sentinel-1 SAR ship-detection benchmark and AIS-related labels | Dataset released under CC BY-NC-SA 4.0; non-commercial restriction. | Research/evaluation only unless permission is obtained. |
| [DIUx-xView fourth-place code](https://github.com/DIUx-xView/xView3_fourth_place) | Apache-2.0 Sentinel-1 vessel-detection implementation | Code license is Apache-2.0, but the repository instructions expect separately trained weights and the xView3 data terms still apply. | Reuse code only after dependency and model audit; do not assume dataset or checkpoint rights. |
| [OpenSARShip / OSSDD](https://huggingface.co/datasets/sylviaHoch/OpenSARShip-Ship-Detection-Dataset) | Sentinel-1 GRD VV/VH chips, axis-aligned and rotated boxes, masks | Dataset annotations/code are CC BY-NC-SA 4.0; underlying imagery remains under Copernicus terms. | Not the default for commercial training. |
| [OpenSAR Insight vessel dataset](https://huggingface.co/datasets/opensar-insight/vessel-detection-dataset) | Sentinel-1 GRD/SLC and range-compressed patches, labels, dark/non-cooperative vessel use case | Dataset card declares MIT and currently reports about 49.4 GB. The card acknowledges imperfect labels; imagery is Copernicus Sentinel data and remains subject to its own data terms. | Strong candidate for a small prototype after reviewing full data terms and storage requirements; do not treat the dataset card as a blanket warranty. |
| [OpenSAR Insight vessel model](https://huggingface.co/opensar-insight/vessel-detection-model) | YOLO26 pose checkpoints for vessel detection | Model card declares AGPL-3.0; inference codebase is not yet fully published according to its card. | Do not integrate into a proprietary commercial deployment without reviewing AGPL obligations. |
| [iVision MRSSD](https://pmc.ncbi.nlm.nih.gov/articles/PMC10471922/) | 11,590 SAR image tiles and 27,885 ship examples across six sensors | Article/data paper is CC BY; imagery originates from multiple providers/sensors, so verify each underlying image's commercial rights and redistribution terms. | Candidate for research; not cleared for commercial training from article license alone. |

## Preprocessing standard

The current DarkFleet SNAP graph is a starting workflow for Sentinel-1 GRD:

1. Read the extracted SAFE manifest.
2. Apply orbit file.
3. Remove thermal noise.
4. Remove GRD border noise.
5. Calibrate Sigma0 in linear units.
6. Terrain-correct using an explicit projected CRS.
7. Write GeoTIFF.

The graph generator writes XML only. A bounded SNAP GPT execution wrapper now exists and verifies a non-empty TIFF signature, but SNAP GPT has not been run on a real product and no preprocessing output has been validated yet. ESA's download page currently lists SNAP 14.0.0; record the installed SNAP/S1TBX version with every real processing run and validate the graph against that exact installation before treating the workflow as production-ready. The CRS must be appropriate for the scene; do not use one UTM zone globally. A later production workflow should also record SNAP version, graph hash, input product ID, DEM source, polarization, processing parameters, output checksum, and warnings.

## Validation requirements before calling this a detector

- Use scene-level train/validation/test separation; never split adjacent chips from the same scene across splits.
- Measure precision/recall and false detections per square kilometre, stratified by coastal/offshore conditions, polarization, incidence angle, sea state, and vessel size.
- Validate geolocation error and compare predictions to independent AIS observations within acquisition-time tolerance.
- Include clutter negatives: wakes, islands, platforms, wind farms, bright coastlines, and sea ice where relevant.
- Report confidence calibration and data coverage; never label an AIS mismatch alone as a dark vessel.
- Preserve model version, preprocessing graph/version, source scene, pixel coordinates, geographic coordinates, and review status for each candidate.

## References

- xView dataset terms: https://xviewdataset.org/terms.html
- xView3 fourth-place code: https://github.com/DIUx-xView/xView3_fourth_place
- OpenSARShip dataset card: https://huggingface.co/datasets/sylviaHoch/OpenSARShip-Ship-Detection-Dataset
- OpenSAR Insight dataset card: https://huggingface.co/datasets/opensar-insight/vessel-detection-dataset
- OpenSAR Insight model card: https://huggingface.co/opensar-insight/vessel-detection-model
- iVision MRSSD paper: https://pmc.ncbi.nlm.nih.gov/articles/PMC10471922/
- ESA SNAP download/version page: https://step.esa.int/main/snap-download2/
- ESA SNAP GPT documentation: https://step.esa.int/main/wp-content/help/oh-toc.php
- ESA Thermal Noise Removal operator documentation: https://step.esa.int/main/wp-content/help/versions/13.0.0/snap-toolboxes/eu.esa.microwavetbx.sar.op.calibration.ui/operators/ThermalNoiseRemoval.html
