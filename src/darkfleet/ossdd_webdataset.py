"""Bounded, train/validation-only materialization of OSSDD WebDataset shards.

This deliberately never lists, downloads, opens, or parses the official test shards.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

REPO_ID = "sylviaHoch/OpenSARShip-Ship-Detection-Dataset"


def _sample_bytes(sample: dict, key: str) -> bytes:
    value = sample.get(key)
    if not isinstance(value, (bytes, bytearray)):
        raise ValueError(f"WebDataset sample is missing binary field {key!r}")
    return bytes(value)


def _safe_tif_name(value: str) -> str:
    name = Path(value).name
    if name != value or not name.lower().endswith(".tif") or name in ("", ".", ".."):
        raise ValueError(f"Unsafe OSSDD sample filename: {value!r}")
    return name


def _write_sample(root: Path, sample: dict, expected_split: str) -> dict:
    try:
        meta = json.loads(_sample_bytes(sample, "meta.json").decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid OSSDD WebDataset meta.json") from exc
    if meta.get("split") != expected_split:
        raise ValueError(f"Shard sample split mismatch: expected {expected_split!r}")
    raw_name = meta.get("file_name")
    if not isinstance(raw_name, str) or not raw_name:
        key = sample.get("__key__")
        if not isinstance(key, str) or not key:
            raise ValueError("OSSDD sample has no file_name or __key__")
        raw_name = key if key.lower().endswith(".tif") else key + ".tif"
    if Path(raw_name).name != raw_name or raw_name in ("", ".", ".."):
        raise ValueError(f"Unsafe OSSDD sample filename: {raw_name!r}")
    filename = raw_name
    # meta.json may store either the source basename or the ZIP-layout filename.
    for prefix in ("Chip_VV_", "Chip_VH_"):
        if filename.startswith(prefix):
            filename = filename[len(prefix):]
            break
    if not filename.lower().endswith(".tif"):
        filename += ".tif"
    filename = _safe_tif_name(filename)
    stem = Path(filename).stem
    vv_name = f"Chip_VV_{filename}"
    vh_name = f"Chip_VH_{filename}"
    annotation_name = f"Metadata_aabb_{stem}.txt"
    targets = [
        root / "Chip_VV" / vv_name,
        root / "Chip_VH" / vh_name,
        root / "Metadata_aabb" / annotation_name,
    ]
    if any(path.exists() for path in targets):
        raise ValueError(f"Duplicate OSSDD sample encountered: {filename}")
    vv = _sample_bytes(sample, "vv.tif")
    vh = _sample_bytes(sample, "vh.tif")
    aabb = _sample_bytes(sample, "aabb.txt")
    # Validate the annotation header before writing anything for this sample.
    lines = [line.strip() for line in aabb.decode("utf-8").splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"Empty AABB annotation for {filename}")
    try:
        declared = int(lines[0])
    except ValueError as exc:
        raise ValueError(f"Invalid AABB object count for {filename}") from exc
    if declared < 0 or declared != len(lines) - 1:
        raise ValueError(f"AABB row count mismatch for {filename}")
    for path in targets:
        path.parent.mkdir(parents=True, exist_ok=True)
    targets[0].write_bytes(vv)
    targets[1].write_bytes(vh)
    targets[2].write_bytes(aabb)
    return {"file_name": filename, "split": expected_split}


def materialize_ossdd_webdataset(output_dir, *, train_samples=500, val_samples=500,
                                 revision="main") -> dict:
    """Stream a bounded number of train and validation pairs into OSSDD's ZIP layout."""
    for name, value in (("train_samples", train_samples), ("val_samples", val_samples)):
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 50000:
            raise ValueError(f"{name} must be between 1 and 50000")
    root = Path(output_dir).expanduser().resolve()
    if root.exists():
        raise FileExistsError(f"Refusing to overwrite dataset directory: {root}")
    try:
        import webdataset as wds
        from huggingface_hub import HfApi, hf_hub_url
    except ImportError as exc:
        raise RuntimeError("Install dataset streaming dependencies with: pip install -e '.[sar-data]'") from exc

    root.mkdir(parents=True)
    (root / "Chip_VV").mkdir()
    (root / "Chip_VH").mkdir()
    (root / "Metadata_aabb").mkdir()
    api = HfApi()
    rows = []
    split_report = {}
    # Explicitly iterate only train and val. The test directory is never queried.
    for split, limit in (("train", train_samples), ("val", val_samples)):
        files = api.list_repo_tree(
            repo_id=REPO_ID, repo_type="dataset",
            path_in_repo=f"webdataset/{split}", recursive=True,
        )
        shard_paths = sorted(
            item.path for item in files
            if getattr(item, "path", "").startswith(f"webdataset/{split}/")
            and getattr(item, "path", "").endswith(".tar")
        )
        if not shard_paths:
            raise RuntimeError(f"No WebDataset .tar shards found for {split}")
        urls = [hf_hub_url(repo_id=REPO_ID, filename=path, repo_type="dataset", revision=revision)
                for path in shard_paths]
        dataset = wds.WebDataset(urls, shardshuffle=False)
        count = 0
        accessed_shards = []
        for sample in dataset:
            row = _write_sample(root, sample, split)
            rows.append(row)
            count += 1
            shard = sample.get("__url__")
            if isinstance(shard, str) and shard not in accessed_shards:
                accessed_shards.append(shard)
            if count >= limit:
                break
        if count < limit:
            raise RuntimeError(f"Only {count} {split} samples available; requested {limit}")
        split_report[split] = {"samples_materialized": count, "requested_samples": limit,
                               "shards_touched": len(accessed_shards)}
    with (root / "metadata.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["file_name", "split"])
        writer.writeheader()
        writer.writerows(rows)
    report = {
        "status": "materialization_complete",
        "dataset": REPO_ID,
        "revision": revision,
        "output_dir": str(root),
        "splits": split_report,
        "polarizations": ["VV", "VH"],
        "test_split_accessed": False,
        "license": "CC-BY-NC-SA-4.0 for annotations/metadata/code; Copernicus terms apply to Sentinel imagery",
        "attribution": "Contains modified Copernicus Sentinel data, processed and annotated by the OSSDD dataset authors.",
    }
    (root / "darkfleet_materialization_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    return report
