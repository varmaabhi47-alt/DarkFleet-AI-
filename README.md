# DarkFleet AI

**Open-source maritime sanctions-risk and dark-vessel research platform.**

DarkFleet AI is a research and compliance-support project that combines official sanctions data with public maritime and satellite observations to surface explainable indicators for human review.

> **Important:** A risk flag is not a finding of wrongdoing. AIS gaps, unusual routes, identity changes, and satellite mismatches can have innocent explanations. DarkFleet AI does not make legal determinations or automatically accuse vessels.

## Project goals

- Screen official sanctions designations with jurisdiction and source provenance.
- Resolve vessel identity using IMO, MMSI, call sign, names, aliases, and flag history.
- Detect explainable AIS and vessel-behaviour anomalies.
- Compare public AIS observations with satellite imagery, including Sentinel-1 SAR where available.
- Preserve timestamps, source links, raw evidence, and confidence for every finding.
- Provide a research dashboard and auditable investigation reports.

## Current status — honest baseline (15 December 2026)

**The original product target is global maritime surveillance and autonomous vessel investigation. The current deployment is not there yet.** The current scheduled workflow runs once daily and queries GFW data for four configured areas: Strait of Hormuz, Kerch Strait/Sea of Azov approach, Strait of Malacca and Eastern Mediterranean. It is not monitoring every vessel worldwide continuously.

The latest committed pipeline report records:
- UK, OFAC SDN, UN Security Council and EU financial-sanctions source retrieval succeeded. Their legal subject types remain distinct; not all records are vessel designations.
- GFW returned 283,426 records, including 15,483 event records and 11,288 AIS-presence vessel rows across the configured regional collection.
- GFW vessel enrichment was partial: 20 candidate searches, 41 registry records and one insight record. Two GFW identity-history products are unavailable to the configured token.
- Earth Engine satellite verification was disabled in that run.
- The 9,777 flagged candidates are event-derived research candidates, **not** confirmed sanctioned vessels and not a count of all ships currently at sea.

GFW's global AIS vessel-presence dataset is useful for broad context, but its documented data availability is delayed by approximately 96 hours; it cannot be represented as live tracking. See the [GFW dataset documentation](https://globalfishingwatch.org/our-apis/documentation/docs/v3/general-api-doc/key-concepts/).

**Immediate engineering priority:** establish a lawful, sufficiently fresh global AIS feed and a persistent collector; then screen every observed vessel against current official vessel designations, enrich alerts, and generate evidence-backed dossiers. Do not display a live global map until a real worldwide feed is connected and freshness is verified.

The production dashboard is being simplified to the operational workflow: collected vessel activity, event review, vessel investigation candidates, satellite evidence and source health. Experimental SAR/CFAR/model training work is retained as research, not presented as a deployed operational capability.

See [the product reset and delivery criteria](docs/product-reset-global-maritime-intelligence.md) for the architecture, limitations and acceptance tests.

### Planned source coverage

| Jurisdiction / body | Source | Notes |
|---|---|---|
| United States | [OFAC Sanctions List Service](https://ofac.treasury.gov/sanctions-list-service) | SDN includes designated vessels; non-SDN lists are separate. |
| United Kingdom | [UK Sanctions List](https://www.gov.uk/government/publications/the-uk-sanctions-list) | Current UK source for designations, including specified ships. |
| European Union | [EU consolidated financial sanctions dataset](https://data.europa.eu/data/datasets/consolidated-list-of-persons-groups-and-entities-subject-to-eu-financial-sanctions) | Financial list; do not assume every record is a vessel designation. |
| United Nations | [UN Security Council Consolidated List](https://www.un.org/securitycouncil/content/un-sc-consolidated-list) | Primarily individuals and entities; match legal subject types carefully. |
| Other national regimes | Official government publications | Added incrementally after source and format verification. |

This table is a source roadmap, not a claim that every feed is already integrated.

## Quick start

Requires Python 3.10 or newer. No third-party packages are required for the initial ingestion module.

```bash
python -m venv .venv
# macOS/Linux:
source .venv/bin/activate
# Windows:
.venv\Scripts\activate

python -m darkfleet.sanctions.cli --help
```

Run from the repository root. To ingest a source, provide its official CSV URL and a source identifier:

```bash
python -m darkfleet.sanctions.cli ingest-csv \
  --source-id ofac_sdn \
  --jurisdiction US \
  --url "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV" \
  --output data/processed/ofac_sdn.jsonl
```

The UK adapter preserves source columns and records provenance, including the authority's subject type, designation reference, regime, IMO number and ship attributes when present. The OFAC adapter streams the official SDN XML and retains source subject types, aliases, programs, typed identifiers and vessel attributes when supplied. It does not infer that every listed entity is a ship. Run OFAC ingestion with `PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-ofac-xml`. The UN adapter preserves the authority's Individual/Entity classification, reference number, aliases, addresses, document metadata and committee/regime data. UN entries are not labelled as vessel designations. Run it with `PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-un-xml`. The EU adapter parses the Commission XML 1.1 financial-sanctions export, retaining explicit subject type, EU reference, logical ID, aliases, legal-basis records, identifiers, addresses and source generation date. Unknown subject types remain unknown; entries are not labelled as ship designations. Run it with `PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-eu-xml`. The generic `ingest-csv` command is for headered CSV files only; do not use it on OFAC's legacy headerless relational CSV files.

## Design principles

1. **Official sources first:** retain the source URL, retrieval time, and original fields.
2. **No fabricated observations:** synthetic data is used only in clearly labelled tests.
3. **Legal distinctions matter:** designation lists differ in scope and legal effect.
4. **Human review:** risk indicators are explainable and never treated as proof.
5. **Data latency is visible:** every observation must retain its acquisition or publication time.
6. **Privacy and safety:** the project focuses on commercial maritime compliance research, not tactical military tracking.

### Ingest official sanctions sources

UK Sanctions List:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-uk-csv
```

OFAC SDN XML:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-ofac-xml
```

UN Security Council Consolidated List XML:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-un-xml
```

EU financial-sanctions XML 1.1:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli ingest-eu-xml
```

The default output is `data/processed/uk_sanctions_list.jsonl`. Override it with `--output PATH` or the source URL with `--url URL`.

### Discover Sentinel-1 GRD scenes

The Copernicus Data Space STAC catalogue can be queried for Sentinel-1 Ground Range Detected scenes by area and acquisition interval. The current CDSE STAC endpoint is used for metadata discovery; the adapter writes item identifiers, acquisition properties, footprints, asset references and retrieval time. Example:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli discover-sentinel1 \\
  --bbox 72,10,74,12 \\
  --datetime 2026-01-01T00:00:00Z/2026-01-31T23:59:59Z \\
  --limit 50 \\
  --output data/processed/sentinel1_catalogue.json
```

The bbox is WGS84 `min_lon,min_lat,max_lon,max_lat`; the time interval must contain timezone-aware ISO-8601 timestamps. This is catalogue discovery, not image acquisition or ship detection.

Compare normalized AIS JSONL observations with discovered scene footprints and acquisition times:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli compare-sentinel1-ais \\
  --ais-file data/processed/decoded_ais.jsonl \\
  --catalogue-file data/processed/sentinel1_catalogue.json \\
  --time-tolerance-minutes 15 \\
  --output data/processed/sentinel1_ais_overlaps.json
```

Prepare an ESA SNAP Graph Processing Tool (GPT) workflow after extracting the downloaded SAFE archive. SNAP/S1TBX must be installed separately; this command only writes a reusable graph and does not execute processing. Supply a projected CRS suitable for the scene (do not copy the example EPSG code for a different region):

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli prepare-sentinel1-snap \\\
  --manifest data/imagery/scene.SAFE/manifest.safe \\\
  --output-geotiff data/processed/scene_sigma0.tif \\\
  --graph data/processed/scene_preprocess.xml \\\
  --map-projection EPSG:32631 \\\
  --polarizations VV,VH \\\
  --dem-name "Copernicus 30m Global DEM"
```

The generated chain applies orbit information, removes thermal noise and GRD border noise, calibrates Sigma0 in linear units, terrain-corrects with a configurable DEM (default Copernicus 30m Global DEM), and writes GeoTIFF. Confirm the selected DEM is available in your SNAP installation and suitable for the scene. Run the generated graph with the SNAP Graph Processing Tool (GPT), supplying the same manifest path and the same projection value:

```bash
gpt data/processed/scene_preprocess.xml \\\
  -Pinput=data/imagery/scene.SAFE/manifest.safe \\\
  -Poutput=data/processed/scene_sigma0.tif \\\
  -PmapProjection=EPSG:32631
```

The example EPSG code is illustrative only; choose the appropriate projected CRS for the scene's location.

Execute the prepared graph on a machine where ESA SNAP/S1TBX is installed and `gpt` is on PATH. This command is bounded by a timeout, does not overwrite existing outputs or logs, captures stdout/stderr, and accepts success only when a non-empty TIFF-signature-validated output exists:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli run-sentinel1-snap \\\
  --manifest data/imagery/scene.SAFE/manifest.safe \\\
  --graph data/processed/scene_preprocess.xml \\\
  --output-geotiff data/processed/scene_sigma0.tif \\\
  --log data/processed/scene_snap.log \\\
  --map-projection EPSG:32631 \\\
  --timeout-seconds 7200
```

A successful process exit and TIFF signature are technical checks only; they do not establish radiometric quality, geolocation accuracy, or a vessel detection. The map projection is explicit because a global service must not silently use one UTM zone for every scene. The graph uses the SNAP GPT XML workflow model documented by ESA. A graph file is not evidence that SNAP ran successfully; inspect SNAP logs and output metadata before downstream inference. No vessel detection is performed by this step.

Acquire one exact product by passing its STAC item ID (product name) to the OData resolver. Set `CDSE_ACCESS_TOKEN` privately in your environment first; do not paste it into chat, source code, or command arguments:

```bash
export CDSE_ACCESS_TOKEN="your-token"
PYTHONPATH=src python -m darkfleet.sanctions.cli download-sentinel1 \\
  --product-name "EXACT_STAC_ITEM_ID" \\
  --output data/imagery/scene.zip \\
  --max-bytes 2147483648
```

The downloader resolves an exact product name to one OData UUID, requires a bearer token, enforces a configurable byte limit, refuses to overwrite an existing file, removes partial files on failure, and records a SHA-256 digest. It fails closed on redirects rather than forwarding credentials to another host. This is intentionally conservative: if CDSE responds with a redirect, the request will stop and needs a separately reviewed redirect-safe implementation. Product downloads may be large and require a free CDSE account/token. The code has synthetic tests only; no live product download has been performed. Acquisition is not SAR preprocessing or vessel detection.

This creates spatial/temporal overlap candidates only. It does not confirm a vessel is visible in the SAR pixels, and it does not classify any vessel as dark or suspicious. The next stage must acquire the scene, run a separately validated SAR detector, and compare actual image detections with AIS positions. The xView3 fourth-place reference code is a research baseline, not a ready-to-run dependency: its published environment pins Python 3.9, PyTorch 1.10/CUDA 10.2 and older geospatial packages, and the repository does not include a ready-to-use trained checkpoint. We will port only the necessary preprocessing/inference pieces after checking dataset terms and obtaining a reproducible checkpoint; no model output is claimed at this stage. Sentinel-1 SAR is useful when optical imagery is obstructed by cloud or darkness, but detections still require image processing and independent review. The xView3 challenge provides a relevant Sentinel-1 ship-detection benchmark and the DIUx-xView fourth-place reference implementation is Apache-2.0 licensed; dataset and model-weight terms must be checked separately before redistribution or commercial reuse.

### Research-only OSSDD prototype dataset

For the first labelled SAR experiment, DarkFleet selects OSSDD. It provides Sentinel-1 VV/VH image chips, AABB/RBB labels and official train/validation/test splits. The annotations, metadata and accompanying code are labelled CC-BY-NC-SA-4.0, so this workflow is **non-commercial research only**. Underlying Sentinel-1 imagery has separate Copernicus terms. Review the current dataset card and preserve attribution/ShareAlike obligations.

Dataset: https://huggingface.co/datasets/sylviaHoch/OpenSARShip-Ship-Detection-Dataset

After extracting the dataset so the root contains `metadata.csv`, `Chip_VV/` (or `Chip_VH/`) and `Metadata_aabb/`, run:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli inspect-ossdd \
  --dataset-root data/ossdd --split val --polarization VV \
  --max-chips 5000 --verify-raster \\
  --output data/processed/ossdd_val_manifest.json
```

The command checks metadata rows, expected chip and annotation files, declared AABB counts and in-bounds pixel coordinates. Add `--verify-raster` to open every GeoTIFF and validate dimensions, single-band float32 format, readable finite pixels, nodata coverage and basic intensity statistics (requires `pip install -e '.[sar]'`). This does not prove calibration or scientific validity. It records the official split and emits an auditable manifest. Training chips are documented as 700×700 and validation/test chips as 512×512. It deliberately keeps labels in pixel coordinates: the published chip metadata does not provide a per-chip WGS84 transform, so converting centres to map coordinates would be fabricated. Export validated annotations for a detector experiment with `export-ossdd-coco`:

\`\`\`bash
PYTHONPATH=src python -m darkfleet.sanctions.cli export-ossdd-coco \\
  --dataset-root data/ossdd --split train --polarization VV \\
  --max-chips 5000 --output data/processed/ossdd_train_coco.json
\`\`\`

The exporter creates standard COCO `images`, `annotations` and `categories` entries, preserves empty chips, records the official split and attribution, and keeps bounding boxes in pixel coordinates. Export train, val and test separately; never combine them for training. This creates model-ready labels, not trained weights or measured accuracy. Keep the official split intact.

### Optional bounded Faster R-CNN training baseline

Install optional machine-learning dependencies (PyTorch and torchvision; these are large downloads and are not installed by the default test workflow):

```bash
pip install -e '.[sar-ml]'
```

Export train and validation labels separately, then start with a small experiment:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli export-ossdd-coco \
  --dataset-root data/ossdd --split train --polarization VH \
  --output data/processed/ossdd_train_vh.json
PYTHONPATH=src python -m darkfleet.sanctions.cli export-ossdd-coco \
  --dataset-root data/ossdd --split val --polarization VH \
  --output data/processed/ossdd_val_vh.json
PYTHONPATH=src python -m darkfleet.sanctions.cli train-ossdd-detector \
  --dataset-root data/ossdd \
  --train-coco data/processed/ossdd_train_vh.json \
  --val-coco data/processed/ossdd_val_vh.json \
  --checkpoint data/models/ossdd_vh_frcnn.pt \
  --output data/processed/ossdd_vh_training.json \
  --epochs 3 --batch-size 2 --max-images 500 --device auto
```

This initializes an untrained Faster R-CNN MobileNetV3-FPN model; it does not download pretrained weights. It reads single-band float32 chips, scales each chip by its 1st/99th intensity percentiles and repeats it into three channels. Before training, the command verifies official split labels, COCO boxes, image-file existence and train/validation path disjointness. It refuses to overwrite checkpoints or reports. CPU training may be slow; reduce `--max-images` and `--epochs` for a smoke test.

The report contains train and validation losses only. Validation loss is not AP, precision, recall or detection accuracy. The test split is not used. This optional pipeline is experimental and intended for non-commercial research only.

### Run inference and evaluate ship boxes

After training, export the matching polarization's validation or test COCO file. Run inference on validation first:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli export-ossdd-coco \
  --dataset-root data/ossdd --split val --polarization VH \
  --output data/processed/ossdd_val_vh.json
PYTHONPATH=src python -m darkfleet.sanctions.cli infer-ossdd-detector \
  --dataset-root data/ossdd \
  --coco data/processed/ossdd_val_vh.json \
  --checkpoint data/models/ossdd_vh_frcnn.pt \
  --output data/processed/ossdd_val_vh_predictions.json \
  --batch-size 2 --device auto
PYTHONPATH=src python -m darkfleet.sanctions.cli evaluate-ossdd-detector \
  --predictions data/processed/ossdd_val_vh_predictions.json \
  --annotations data/processed/ossdd_val_vh.json \
  --score-threshold 0.5 --iou-threshold 0.5 \
  --output data/processed/ossdd_val_vh_metrics.json
```

Training seeds Python, NumPy and PyTorch and enables deterministic cuDNN settings where supported. Each checkpoint now carries schema version 1.0, the train/validation manifest SHA-256 hashes, dataset/polarization/license metadata, preprocessing specification, seed, and an explicit note that bit-for-bit reproducibility is not guaranteed across hardware or library versions. Inference refuses checkpoints with missing metadata, incompatible preprocessing, or a VV/VH polarization mismatch with the selected COCO manifest. Older checkpoints without schema metadata must be retrained or explicitly migrated; they are not silently accepted.

Inference is restricted to validation or test exports and writes candidate boxes in image-pixel coordinates. Evaluation reports 101-point interpolated AP at IoU 0.50 (AP50), plus precision, recall and F1 at the selected confidence threshold. These are chip-level dataset metrics, not geospatial vessel positions. Do not use validation results as final generalization claims. Once model choices are frozen, run inference/evaluation on the untouched official test split exactly once and preserve the test report.

### Compare the neural detector with a CFAR baseline on the same chips

Run the pixel-only CA-CFAR baseline on the same validation chips. This version does not require georeferencing and preserves candidate centres in chip pixel coordinates:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli run-ossdd-cfar \
  --dataset-root data/ossdd \
  --annotations data/processed/ossdd_val_vh.json \
  --pfa 0.000001 --guard-cells 2 --reference-cells 8 \
  --output data/processed/ossdd_val_vh_cfar.json
```

Then compare the two methods on exactly those chips:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli compare-ossdd-cfar-model \
  --annotations data/processed/ossdd_val_vh.json \
  --model-predictions data/processed/ossdd_val_vh_predictions.json \
  --cfar-predictions data/processed/ossdd_val_vh_cfar.json \
  --distance-tolerance-pixels 10 \
  --model-score-threshold 0.5 \
  --output data/processed/ossdd_val_vh_model_vs_cfar.json
```

The comparison converts neural bounding boxes and CFAR clusters into centre points, then uses the same one-to-one Euclidean pixel-distance matching rule for both methods. It reports precision, recall, F1 and false candidates per chip, both overall and per chip. CFAR candidates are ranked by peak-to-background ratio; that ratio is not a calibrated probability. The comparison is restricted to the same official validation or test split and refuses split mismatches. It is a point-localisation comparison, not a COCO AP comparison; it does not score box size or shape. Use validation to choose settings. Freeze the model and CFAR parameters before running the untouched test split once.

The CFAR baseline is the same experimental CA-CFAR algorithm operating on non-georeferenced chip pixels. It is not a ship detector ground truth and can flag clutter. OSSDD metrics are not global maritime detection accuracy.

The dataset offers a ZIP archive and WebDataset shards. The full corpus is sizeable; begin with a small split/shard subset. The command does not download data automatically, so storage and download remain under your control.

## Repository layout

```text
src/darkfleet/sanctions/   sanctions ingestion and normalization
src/darkfleet/identity_history.py source-backed vessel history and relationship changes
src/darkfleet/observations.py     provenance and identifier validation
src/darkfleet/ais.py              decoded AIS normalization and track screening
src/darkfleet/track_store.py     persistent SQLite AIS observation store
src/darkfleet/investigation.py   auditable AIS and sanctions investigation reports
src/darkfleet/satellite.py       Sentinel-1 GRD catalogue metadata discovery
src/darkfleet/satellite_match.py AIS/scene footprint and acquisition-time joins\nsrc/darkfleet/satellite_download.py authenticated Sentinel-1 product acquisition\nsrc/darkfleet/safe_archive.py bounded SAFE ZIP extraction\nsrc/darkfleet/sar_provenance.py hash-backed scene provenance\nsrc/darkfleet/sar_preprocess.py SNAP graph generation\nsrc/darkfleet/sar_execute.py bounded SNAP GPT execution and output checks
src/darkfleet/sar_evaluation.py single-scene SAR candidate/label evaluation
config/sources.yaml        official source registry
tests/                     synthetic unit tests
data/processed/            local generated outputs (not committed)
```

## SAR model and dataset licensing

Before training or integrating a vessel detector, review [`docs/sar_model_research.md`](docs/sar_model_research.md). xView3 and OSSDD datasets carry non-commercial terms; OpenSAR Insight's dataset card declares MIT while its companion model card declares AGPL-3.0. The Sentinel-1 imagery in that dataset remains subject to Copernicus data terms. Dataset, model weights, source code, and upstream imagery rights are evaluated separately. No pretrained detector is currently integrated.

### Evaluate CA-CFAR candidates against labelled vessels

The evaluation command compares one scene's candidate point GeoJSON with a ground-truth GeoJSON containing labelled vessel-centre points. It performs one-to-one matching within a configurable distance and reports precision, recall, F1, false-positive candidates, missed labels and localisation error:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli evaluate-sentinel1-cfar \
  --predictions data/processed/scene_cfar_candidates.geojson \
  --annotations data/labels/scene_vessels.geojson \
  --scene-id EXACT_SENTINEL1_SCENE_ID \
  --annotation-source "Dataset name and version or annotation URL" \
  --annotation-license "Exact dataset license/terms" \
  --max-distance-m 100 \
  --output data/processed/sar_evaluation.json
```

The annotation file must be a GeoJSON FeatureCollection of Point features in WGS84 longitude/latitude, with `properties.class` set to `vessel` (or `ship`). The prediction file is the CFAR GeoJSON output. If either file includes `darkfleet_metadata.scene_id`, it must match `--scene-id`. Record the actual annotation source and its applicable license/terms; do not assume xView3, OSSDD, or any model/data license permits commercial use. A documented exhaustively surveyed area may optionally be supplied with `--surveyed-area-km2` to report false alarms per km². Without it, that metric is null.

This is a **single-scene point-localisation evaluation**, not a complete detector benchmark. It does not estimate true negatives from sparse point labels, and it does not evaluate vessel-size classes, confidence calibration, or ship/non-ship classification. Keep all chips/acquisitions from the same scene in a single train/validation/test split to avoid scene leakage. Report results over multiple independently held-out scenes before drawing conclusions. The evaluator has synthetic unit fixtures only until a properly licensed labelled scene is supplied and processed.

Dataset and imagery rights are tracked separately; see [SAR dataset licensing decisions](docs/sar_data_licensing.md) before using xView3, OSSDD or any third-party weights in a commercial workflow.

### Tune CFAR settings on validation scenes

A bounded parameter sweep can run multiple CA-CFAR settings over labelled GeoTIFF scenes assigned to one validation split. It preserves candidate GeoJSON per scene/configuration and ranks settings by micro F1:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli sweep-sentinel1-cfar \
  --manifest data/benchmark/validation_sweep.json \
  --split validation \
  --output-dir data/processed/cfar_validation_sweep
```

Use validation scenes to select settings, then freeze the configuration and evaluate it on a separate untouched test split using the multi-scene benchmark. See [the parameter-sweep guide](docs/sar_parameter_sweep.md). This workflow is implemented and synthetically tested; it has not yet been run on real labelled satellite scenes.

### Multi-scene SAR benchmark

After generating CFAR GeoJSON for each acquisition and preparing independently labelled vessel-centre points, aggregate a held-out split using a manifest. Paths are relative to the manifest:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli benchmark-sentinel1-cfar \
  --manifest data/benchmark/test_manifest.json \
  --split test \
  --max-distance-m 100 \
  --output data/processed/sar_benchmark.json
```

The benchmark rejects duplicate scene IDs, scenes outside the requested split, missing detector metadata and inconsistent detector settings. It reports per-scene metrics plus micro- and macro-averaged precision, recall and F1. See [the benchmark methodology](docs/sar_benchmark.md) for manifest structure, split discipline and limitations. Synthetic tests validate the aggregation logic only; no real labelled Sentinel-1 scene has yet been evaluated.

## Vessel identity resolution

The identity resolver validates IMO check digits and treats matching valid IMO numbers as strong identity evidence. MMSI matches remain provisional; names alone are low-confidence review candidates. The decoded-AIS processor accepts JSONL records from an upstream AIS decoder/feed (it does not decode raw NMEA/AIVDM), validates MMSI, coordinates, timestamps and provenance, retains the raw input, computes receive latency when available, flags clock-skewed timestamps and marks exact duplicate observations. It validates HTTP(S) URLs structurally, rejects malformed supplied receive timestamps, retains negative latency as an explicit clock-skew/future-position warning, and marks exact same-source duplicate reports without deleting audit records. It screens per-MMSI tracks for reporting gaps (default 6 hours) and implausible position transitions (default 60 knots); these are review flags, not proof of spoofing. Run `PYTHONPATH=src python -m darkfleet.sanctions.cli process-ais-jsonl --input decoded_ais.jsonl`. Persist normalized observations in a local SQLite track store with `PYTHONPATH=src python -m darkfleet.sanctions.cli store-ais-jsonl --input decoded_ais.jsonl`; the default database is `data/darkfleet.sqlite3`. Repeat deliveries are counted rather than duplicated, original observation payloads and provenance are retained, and the report includes stored-vessel and observation totals. This is local persistence, not a live AIS feed. Build an investigation report for a stored MMSI with `PYTHONPATH=src python -m darkfleet.sanctions.cli investigate-vessel --mmsi 123456789 --sanctions-file data/processed/ofac_sdn.jsonl --sanctions-file data/processed/uk_sanctions_list.jsonl`. The command accepts multiple sanctions JSONL files, reports exact MMSI identifier matches separately from low-confidence name-only vessel candidates, and preserves each source reference. Add `--imo 1234567 --identity-history-file identity_observations.jsonl` to attach source-backed reported name, flag, owner, operator and manager changes for a check-digit-valid IMO. The report also screens stored track intervals for long AIS gaps and implausible position transitions. Name-only candidates are never called sanctions matches; EU/UN person/entity records are not treated as vessel designations. The absence of a match in supplied files is not proof of non-designation. The observation validator checks HTTP(S) source URLs, source IDs, timezone-aware observation timestamps and valid IMO check digits before downstream processing; it reports accepted and rejected records without claiming source authenticity. Run `PYTHONPATH=src python -m darkfleet.sanctions.cli validate-observations --input observations.jsonl`. The source-backed history builder groups only by valid IMO and records reported name, flag, owner, operator and manager observations with both source references and observation times. It does not invent effective dates or infer wrongdoing. The relationship graph links vessels to owner/operator/manager/charterer records only from explicit source observations; company nodes are merged only by source-provided stable identifiers, while name-only parties remain separate review candidates. These edges are not legal conclusions about beneficial ownership or control. Build a history from a prepared observation JSONL file with `build-vessel-history`, or a graph with `build-relationship-graph`.

## Limitations

- The initial module is not a complete global sanctions-screening service.
- CSV ingestion is format-agnostic; source-specific parsing and validation remain necessary.
- A name match alone is not sufficient to establish identity.
- Public AIS and satellite datasets have coverage, licensing, and latency limitations. The current AIS module processes decoded JSONL only; it is not a live feed connector or raw NMEA decoder.
- This software is not legal advice and is not a substitute for official list checks or professional due diligence.

## License

MIT. See [LICENSE](LICENSE).

### Inspect a processed Sentinel-1 GeoTIFF

Install the optional SAR dependencies:

```bash
pip install -e '.[sar]'
```

Run metadata and bounded pixel-sample QA before attempting a detector:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli inspect-sentinel1-raster \
  --input data/processed/scene_sigma0.tif \
  --max-sample-pixels 1000000 \
  --output data/processed/sar_raster_qa.json
```

The report records dimensions, bands, CRS, bounds, pixel size, affine transform, dtypes, nodata declarations, storage blocks, and per-band sampled pixel counts, finite/nodata counts, negative/zero/positive fractions, minimum, median, p01/p99 and maximum. Sampling is deterministic nearest-neighbour across the full raster extent and is capped per band; it is not an exhaustive pixel audit.

For the selected CFAR band, the end-to-end scene pipeline stops if more than 1% of sampled valid pixels are zero or negative, because the current CA-CFAR implementation requires positive linear-intensity values. This is only a compatibility screen: positive values do not prove Sigma0 calibration, linear units, or radiometric correctness. Confirm the SNAP processing graph and product metadata. dB imagery must not be passed to the current CFAR implementation. Missing/invalid georeferencing or a band with no valid sampled pixels is also a QA error.

### Experimental Sentinel-1 CA-CFAR candidate baseline

Install optional SAR dependencies:

```bash
pip install -e '.[sar]'
```

Run on a calibrated **linear-intensity Sigma0** GeoTIFF (not a dB image):

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli detect-sentinel1-cfar \
  --input data/processed/scene_sigma0.tif \
  --output data/processed/scene_cfar_candidates.geojson \
  --band 1 --pfa 0.000001 --guard-cells 2 --reference-cells 8
```

This experimental cell-averaging CFAR implementation estimates local background from a reference ring, excludes guard cells, applies an exponential-intensity CA-CFAR threshold, and groups adjacent candidate pixels into GeoJSON point features. It reports pixel coordinates, georeferenced centroids, peak intensity and local background. Processing is bounded by a default 1-million-pixel cap and a candidate-pixel cap; crop large scenes to an area of interest first.

**Interpretation limits:** theoretical PFA assumes locally homogeneous exponential clutter, which real SAR scenes often violate. Bright targets can be land, waves, infrastructure, sidelobes or noise. This is a candidate generator only—not a validated operational ship detector, a dark-vessel determination, or evidence of sanctions evasion. No real Sentinel-1 scene or labelled benchmark has yet been processed. Before operational use, evaluate precision/recall and false alarms on labelled scenes separated by acquisition scene, including coast/port clutter and open water. Every candidate requires human review and independent AIS/source evidence.

### Associate SAR candidates with AIS observations

After CFAR creates a candidate GeoJSON file, compare its WGS84 candidate points with normalized AIS JSONL reports around the exact scene acquisition time:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli associate-sar-candidates-ais \
  --predictions data/processed/scene_cfar_candidates.geojson \
  --ais-file data/processed/decoded_ais.jsonl \
  --manifest data/imagery/scene.SAFE/manifest.safe \
  --max-distance-m 1000 \
  --time-tolerance-minutes 15 \
  --output data/processed/scene_sar_ais_associations.json
```

The preferred option is `--manifest`: DarkFleet reads `acquisitionPeriod/startTime` from the SAFE manifest and normalizes it to UTC. Alternatively, use `--scene-acquired-at` with a timezone-aware timestamp copied from authoritative product metadata. These options are mutually exclusive. The command records nearby MMSIs, distances, AIS timestamps and source provenance. Its distance and time windows are research parameters, not universal vessel-matching tolerances.

A candidate without a nearby AIS report is labelled only as having no match in the supplied AIS data and time window. It is **not** labelled a dark vessel. Missing reports can result from AIS coverage, sampling, timing, geolocation uncertainty, or an incomplete feed. A nearby report is also not proof that the SAR bright target is that vessel. The association output is an evidence-review aid, not a vessel classifier or legal finding.

### Safely extract a downloaded SAFE archive

After downloading a Sentinel-1 product ZIP, use the bounded extractor rather than an unrestricted unzip command:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli extract-sentinel1-safe \
  --archive data/imagery/S1_PRODUCT.zip \
  --output-dir data/imagery/extracted \
  --max-uncompressed-bytes 21474836480 \
  --max-files 100000 \
  --report data/processed/safe_extraction.json
```

The extractor refuses path traversal, absolute paths, symlinks, encrypted entries, duplicate paths, excessive file counts, excessive expanded size and suspicious compression ratios. It requires exactly one `manifest.safe` inside a `.SAFE` directory, never overwrites a non-empty destination, and removes partial files after failure. Defaults cap expanded content at 20 GiB and 100,000 files; increase only after checking available disk space. The report records the source archive SHA-256. Structural validation does not prove the product is authentic or scientifically suitable.

### Reproducible scene provenance

The end-to-end `run-sentinel1-scene-pipeline` now writes `scene_provenance.json` alongside `pipeline_report.json`. It records the SAFE manifest, acquisition timestamp, manifest/graph/raster SHA-256 hashes, requested GPT executable, resolved executable path, CRS, polarizations, DEM and processing chain. The current execution wrapper does not reliably expose a SNAP release string, so the provenance records that version as unknown rather than guessing. Hashes establish file identity, not scientific quality or correct calibration.

### Run the complete local single-scene workflow

Once you have an extracted Sentinel-1 SAFE product, a normalized AIS JSONL file, ESA SNAP/S1TBX installed, and the optional SAR dependencies installed (`pip install -e ".[sar]"`), one command can run the stages in sequence:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli run-sentinel1-scene-pipeline \\
  --manifest data/imagery/scene.SAFE/manifest.safe \\
  --ais-file data/processed/decoded_ais.jsonl \\
  --work-dir data/processed/scene_run \\
  --map-projection EPSG:32643 \\
  --polarizations VV,VH
```

Choose a projected CRS appropriate for the scene; `EPSG:32643` is only an example for a scene in the relevant UTM zone. The work directory must be new or empty. The command creates the SNAP graph, executes SNAP, performs metadata-only raster QA, runs experimental CA-CFAR, associates candidates with AIS using the acquisition time read from `manifest.safe`, and writes `pipeline_report.json` plus intermediate artifacts. It does not download the product or install SNAP. If SNAP, the product, or the AIS file is unavailable, the pipeline cannot run end to end. A completed run produces unclassified bright-target candidates, not confirmed vessels or dark vessels; all outputs require scientific and human validation.


---

# DarkFleet automated GFW + GEE research pipeline

## Data flow

The daily GitHub Actions job downloads official sanctions publications, queries Global Fishing Watch API v3 for unmatched Sentinel-1 SAR 4Wings grid aggregates and vessel encounter, loitering and AIS-gap events, optionally reviews event areas with Google Earth Engine Sentinel-1 GRD, resolves vessel identity against the downloaded sanctions JSONL records, writes a static JSON report, and deploys `site/` to GitHub Pages.

The core Python package uses the standard library only. The Earth Engine client is an optional extra: `pip install -e '.[gee]'`. No SNAP, Java, SAFE archive download, rasterio, NumPy, or local machine is required by the daily workflow.

## GFW data semantics

- SAR source: `public-global-sar-presence:latest`, filtered with `matched='false'`.
- The documented 4Wings SAR report is spatially and temporally aggregated. It returns detection counts and grid-cell centre coordinates, not a per-vessel SAR detection record. The dashboard labels these as SAR grid cells and does not identify a ship from them.
- Events source datasets: `public-global-encounters-events:latest` and `public-global-loitering-events:latest`, and `public-global-gaps-events:latest` (GAP_START/GAP).
- API calls use a bearer token, bounded pagination and bounded exponential retry for HTTP 429. HTTP status and response reason are retained on failures.
- The four configured AOIs in `config/maritime_regions.json` are editable research regions, not risk determinations.

## GEE SAR review

GEE uses `COPERNICUS/S1_GRD`, already processed by Google to calibrated Sigma0 backscatter in decibels and terrain corrected. The optional verifier queries VV and VH separately, filters to IW mode and the event's supplied date, masks land with the global MODIS MOD44W water mask, computes a local-contrast score, and downloads small PNG review thumbnails into `site/data/sar_chips/`.

The MOD44W mask is a historical 250 m global land/water mask. Coastal pixels, ports, new reclamation, islands and small features need human review. The local-contrast value is not a validated CFAR detector or ship classifier. GEE does not run DarkFleet's Faster R-CNN model, does not create a georeferenced Sentinel-1 GeoTIFF for that model, and does not replace a future scientific validation effort. GEE Community Tier is free for verified non-commercial use, but is quota-limited; 150 EECU-hours/month is not unlimited compute. Registration and annual reverification are required. Avoid enabling unrelated billable Google Cloud services.

## Secrets and repository variables

Before adding the token, confirm GFW eligibility: its current terms require an organization-backed application. Add these under **GitHub repository → Settings → Secrets and variables → Actions** only after GFW issues an authorized API token:

| Name | Type | Required | Purpose |
|---|---|---:|---|
| `GFW_API_TOKEN` | Secret | Yes for primary feed | Personal GFW API access token |
| `GEE_SERVICE_ACCOUNT_JSON` | Secret | Optional | Preferred: full service-account JSON key |
| `GEE_SERVICE_ACCOUNT_KEY` | Secret | Optional alternative | Private-key PEM used with `GEE_SERVICE_ACCOUNT_EMAIL` |
| `GEE_PROJECT_ID` | Secret or variable | Optional | Google Cloud project registered for Earth Engine |
| `GEE_SERVICE_ACCOUNT_EMAIL` | Secret or variable | Optional | Used with `GEE_SERVICE_ACCOUNT_KEY`, or as fallback if the JSON omits `client_email` |
| `LLM_API_KEY` | Secret | Optional | API key for an OpenAI-compatible or Gemini REST endpoint |

Optional repository **Variables**:
- `LLM_API_URL`: OpenAI-compatible chat completions URL or Gemini `generateContent` URL. For a Gemini model URL, use `https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent`.
- `LLM_MODEL`: model name (required when the URL contains `{model}`).

Do not put tokens or private keys in source files, the dashboard, committed configuration, issue comments, or workflow logs. GFW tokens are personal to the authorized account and must never be shared or exposed in the public website. The pipeline never publishes credentials.

## Enable GitHub Pages and run

1. Open **Settings → Pages** in the repository.
2. Set **Build and deployment → Source** to **GitHub Actions**.
3. Add the desired repository secrets and variables above.
4. Open **Actions → DarkFleet Daily Maritime Intelligence → Run workflow** to run a manual test after the integration branch is merged into `main`.
5. The scheduled workflow runs daily at 06:30 UTC once this workflow is present on the default branch.

GitHub Actions schedules run from the default branch. A draft feature branch does not activate the daily schedule. The first deployment may require Pages to be enabled in repository settings.

## Output files

- `site/data/latest_report.json`: event evidence, vessel candidates, sanctions identity matches, GEE chips, source provenance and pipeline status.
- `site/data/pipeline_status.json`: per-source status, timestamps and errors.
- `site/data/ai_briefs.json`: evidence-constrained optional summaries or deterministic fallback summaries.
- `site/data/sar_chips/*.png`: small GEE review images, when GEE is configured and scenes are available.

Missing credentials are reported as explicit skipped states. A provider failure does not create synthetic vessel events or SAR detections. A no-data response remains an empty result with its source status and query metadata.

## Legal, licensing and interpretation

GFW and Earth Engine integrations are intended for eligible non-commercial research use. Review current provider terms, API rate limits, Earth Engine eligibility and quotas before enabling them. Sentinel data remains subject to the applicable Copernicus Sentinel Data Terms. A free tier is not a promise of unlimited compute or availability.

Sanctions matches, GFW events, unmatched SAR grid cells and GEE bright/local-contrast targets are explainable research indicators for human review, not legal determinations or proof of wrongdoing. An unmatched SAR cell is not an identified vessel. An AIS-gap event is not proof of intentional disabling, and an AIS non-match is not proof that AIS was switched off. Verify every candidate against original authority records and contextual evidence.

## SNAP / local SAFE pipeline status

The existing `download-sentinel1`, SAFE extraction, SNAP graph, SNAP GPT execution and local CA-CFAR commands are retained as legacy/experimental research tooling. They are not called by the daily GitHub Actions workflow and are not required for GFW/GEE operation. Do not use them in the zero-local-compute production path. They can be revisited later for controlled, separately resourced scientific comparisons.


The research triage score is not a probability or legal determination; its component weights are documented in `docs/daily_platform.md`.
