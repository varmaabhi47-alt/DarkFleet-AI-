# Controlled OSSDD VV-versus-VH training experiment

This workflow is for DarkFleet's non-commercial research prototype. It trains two independent Faster R-CNN MobileNetV3-FPN models using the same seed, optimizer settings, epoch count and paired train/validation chips. It does not accept a test manifest.

## Required inputs

Export four COCO manifests from the same OSSDD release and split definitions:

- VV train (split=train, polarization=VV)
- VV validation (split=val, polarization=VV)
- VH train (split=train, polarization=VH)
- VH validation (split=val, polarization=VH)

VV and VH manifests must contain paired chip filenames using OSSDD's Chip_VV/Chip_VV_<name> and Chip_VH/Chip_VH_<name> convention, matching dimensions and identical pixel-space annotation geometry. The workflow rejects mismatched pairing, wrong polarization, wrong split and test manifests.

## Stream a bounded dataset subset and export manifests

The complete OSSDD repository is large (the Hugging Face page reports 72.3 GB total). Do not download the entire archive for the first experiment. Stream a bounded sample from the official train and validation WebDataset shards; this helper explicitly does not query or download test shards.

Install the optional dependencies:

```bash
pip install -e '.[sar-ml,sar-data]'
```

Materialize 500 paired chips per official split (VV and VH are both saved, plus the shared AABB labels):

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli materialize-ossdd-webdataset \
  --output-dir data/ossdd --train-samples 500 --val-samples 500
```

Export four COCO manifests:

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli export-ossdd-coco --dataset-root data/ossdd --split train --polarization VV --max-chips 50000 --verify-raster --output data/processed/ossdd_train_vv.json
PYTHONPATH=src python -m darkfleet.sanctions.cli export-ossdd-coco --dataset-root data/ossdd --split val --polarization VV --max-chips 50000 --verify-raster --output data/processed/ossdd_val_vv.json
PYTHONPATH=src python -m darkfleet.sanctions.cli export-ossdd-coco --dataset-root data/ossdd --split train --polarization VH --max-chips 50000 --verify-raster --output data/processed/ossdd_train_vh.json
PYTHONPATH=src python -m darkfleet.sanctions.cli export-ossdd-coco --dataset-root data/ossdd --split val --polarization VH --max-chips 50000 --verify-raster --output data/processed/ossdd_val_vh.json
```

The bounded sample is selected in source shard order, not randomly re-split. The experiment independently checks that VV/VH pair membership, dimensions and annotation geometry match before selecting the same deterministic normalized chip keys. The held-out test split is not materialized or read.

## Run

Install the optional ML dependencies in an environment with compatible PyTorch and torchvision wheels:

```bash
pip install -e '.[sar-ml,sar-data]'
PYTHONPATH=src python -m darkfleet.ossdd_experiment \
  --dataset-root data/ossdd \
  --vv-train data/processed/ossdd_train_vv.json \
  --vv-val data/processed/ossdd_val_vv.json \
  --vh-train data/processed/ossdd_train_vh.json \
  --vh-val data/processed/ossdd_val_vh.json \
  --output-dir data/experiments/vv-vh-001 \
  --epochs 5 --batch-size 2 --max-images 500 --seed 42 --device auto
```

The output directory must not already exist. The four exports preserve each complete official train/validation split (up to the exporter ceiling). The experiment first verifies full VV/VH pairing, then deterministically selects the same first 500 normalized chip keys in each polarization for a bounded pilot. Increase --max-images only after estimating memory and runtime. No test manifest is read. CPU execution is supported but may be slow; CUDA is used when available with device=auto.

## Validation-only model selection and baseline comparison

After training, run each best checkpoint on its matching validation manifest only. Repeat the commands with a new output directory if changing thresholds; outputs are intentionally not overwritten.

```bash
PYTHONPATH=src python -m darkfleet.sanctions.cli infer-ossdd-detector --dataset-root data/ossdd --coco data/processed/ossdd_val_vv.json --checkpoint data/experiments/vv-vh-001/VV/best.pt --output data/experiments/vv-vh-001/VV/val_predictions.json
PYTHONPATH=src python -m darkfleet.sanctions.cli infer-ossdd-detector --dataset-root data/ossdd --coco data/processed/ossdd_val_vh.json --checkpoint data/experiments/vv-vh-001/VH/best.pt --output data/experiments/vv-vh-001/VH/val_predictions.json
PYTHONPATH=src python -m darkfleet.sanctions.cli evaluate-ossdd-detector --predictions data/experiments/vv-vh-001/VV/val_predictions.json --annotations data/processed/ossdd_val_vv.json --score-threshold 0.5 --output data/experiments/vv-vh-001/VV/val_metrics.json
PYTHONPATH=src python -m darkfleet.sanctions.cli evaluate-ossdd-detector --predictions data/experiments/vv-vh-001/VH/val_predictions.json --annotations data/processed/ossdd_val_vh.json --score-threshold 0.5 --output data/experiments/vv-vh-001/VH/val_metrics.json
PYTHONPATH=src python -m darkfleet.sanctions.cli run-ossdd-cfar --dataset-root data/ossdd --annotations data/processed/ossdd_val_vv.json --output data/experiments/vv-vh-001/VV/val_cfar.json
PYTHONPATH=src python -m darkfleet.sanctions.cli run-ossdd-cfar --dataset-root data/ossdd --annotations data/processed/ossdd_val_vh.json --output data/experiments/vv-vh-001/VH/val_cfar.json
PYTHONPATH=src python -m darkfleet.sanctions.cli compare-ossdd-cfar-model --annotations data/processed/ossdd_val_vv.json --model-predictions data/experiments/vv-vh-001/VV/val_predictions.json --cfar-predictions data/experiments/vv-vh-001/VV/val_cfar.json --output data/experiments/vv-vh-001/VV/val_model_vs_cfar.json
PYTHONPATH=src python -m darkfleet.sanctions.cli compare-ossdd-cfar-model --annotations data/processed/ossdd_val_vh.json --model-predictions data/experiments/vv-vh-001/VH/val_predictions.json --cfar-predictions data/experiments/vv-vh-001/VH/val_cfar.json --output data/experiments/vv-vh-001/VH/val_model_vs_cfar.json
```

Use validation AP50 plus precision, recall, F1 and false candidates per chip to compare VV and VH. Tune the model score threshold and CA-CFAR settings on validation only, record the chosen values, and freeze them before touching the official test split. The CFAR-versus-model helper uses center-distance matching, so treat it as a separate candidate-level comparison rather than equating it to detector AP50.

## Artifacts

Each polarization directory contains:

- epoch_NNN.pt: checkpoint after each epoch
- best.pt: checkpoint selected by minimum validation loss (earliest epoch wins ties)
- last.pt: final-epoch checkpoint
- training_curves.csv: per-epoch train and validation losses
- report.json: configuration, best epoch, validation loss and checkpoint paths

The experiment root contains experiment_report.json with paired-sample checks and both runs. Checkpoints include architecture, preprocessing, polarization, seed, epoch and SHA-256 hashes of the train and validation manifests.

## Scientific safeguards

- Only train and validation manifests are accepted; no test path or test manifest is an argument.
- VV and VH must have paired chip membership, dimensions and annotation geometry.
- Both runs use the same seed and hyperparameters; each run resets its random seeds.
- Best checkpoints are selected independently by validation loss. Validation loss is an optimization diagnostic, not AP, precision, recall or detection accuracy.
- After training, run inference and the pixel-space AP/threshold evaluator on the validation split to choose score thresholds and compare detection quality.
- Freeze the chosen polarization/model and all thresholds before evaluating the untouched official test split once. Preserve the test report and do not use it for tuning.
- Report per-chip and aggregate results, and avoid treating OSSDD chip results as global maritime detection performance.

The OSSDD annotation/metadata terms and Sentinel imagery terms are distinct. This remains a non-commercial research prototype; see SAR data licensing (sar_data_licensing.md).
