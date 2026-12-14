#!/usr/bin/env python3
"""Publish an honest inventory of DarkFleet's local SAR research code.

This script checks repository files only. It deliberately does not claim that
SNAP ran, that a SAFE product was processed, or that a detector was validated.
"""
from datetime import datetime, timezone
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
SITE_DATA = ROOT / "site" / "data"
SITE_DATA.mkdir(parents=True, exist_ok=True)

modules = [
    ("scene_catalogue", "Sentinel-1 scene catalogue", ["src/darkfleet/satellite.py", "src/darkfleet/satellite_match.py"], "Catalogue metadata discovery and conservative AIS/scene matching."),
    ("product_download", "Authenticated product acquisition", ["src/darkfleet/satellite_download.py"], "Bounded Sentinel-1 product download tooling; no live download is implied."),
    ("safe_archive", "SAFE archive handling", ["src/darkfleet/safe_archive.py"], "Bounded SAFE archive extraction."),
    ("snap_graph", "SNAP graph generation", ["src/darkfleet/sar_preprocess.py"], "Builds SNAP processing graphs; graph generation is not execution."),
    ("snap_gpt", "SNAP GPT execution", ["src/darkfleet/sar_execute.py"], "Bounded SNAP GPT wrapper and output checks; no real SAFE run is attested here."),
    ("raster_qa", "Raster quality assurance", ["src/darkfleet/sar_qa.py"], "Raster QA checks for local SAR outputs."),
    ("ca_cfar", "CA-CFAR candidate baseline", ["src/darkfleet/sar_cfar.py"], "Experimental bright-target candidate generation; not a validated ship detector."),
    ("sar_evaluation", "Labelled-scene evaluation", ["src/darkfleet/sar_evaluation.py"], "Single-scene point-localisation evaluation against supplied annotations."),
    ("parameter_sweeps", "CFAR parameter experiments", ["src/darkfleet/sar_parameter_sweep.py"], "Parameter sweep tooling for controlled experiments."),
    ("ossdd_training", "OSSDD model training", ["src/darkfleet/ossdd_training.py", "src/darkfleet/ossdd_experiment.py"], "Training/experiment code exists; no completed training is asserted."),
    ("ossdd_inference", "OSSDD model inference", ["src/darkfleet/ossdd_inference.py"], "Inference code exists; usable weights are not assumed."),
    ("ais_association", "AIS / SAR association", ["src/darkfleet/ais.py", "src/darkfleet/sar_vessel_intel.py"], "AIS association and vessel-intelligence tooling.")
]

stages = []
for key, label, paths, description in modules:
    present = all((ROOT / p).is_file() for p in paths)
    stages.append({
        "id": key, "name": label, "implementation": "present" if present else "missing",
        "execution": "not_verified", "validation": "not_verified",
        "files": paths, "description": description
    })

checkpoint_paths = []
for folder in (ROOT / "models", ROOT / "checkpoints", ROOT / "data", ROOT / "artifacts"):
    if folder.exists():
        for p in folder.rglob("*"):
            if p.is_file() and p.suffix.lower() in {".pt", ".pth", ".ckpt"}:
                checkpoint_paths.append(str(p.relative_to(ROOT)))

payload = {
    "generated_at": datetime.now(timezone.utc).isoformat(),
    "inventory_scope": "repository checkout only",
    "environment_note": "This inventory does not inspect the user's local computer or external training storage.",
    "stages": stages,
    "checkpoint_inventory": {
        "status": "found_in_checkout" if checkpoint_paths else "none_found_in_checkout",
        "files": checkpoint_paths,
        "note": "No checkpoint found in this checkout is not proof that no original checkpoint exists in external storage."
    },
    "validation_note": "No stage is marked executed or validated by this inventory. Attach run manifests and labelled-scene metrics before changing those states."
}
(SITE_DATA / "research_pipeline_status.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
print(f"Wrote research pipeline inventory: {len(stages)} stages; {len(checkpoint_paths)} checkpoint file(s) found in checkout.")
