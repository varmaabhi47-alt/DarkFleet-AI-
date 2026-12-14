"""Controlled OSSDD VV-versus-VH training experiment.

Research-only: consumes train/validation manifests only. The official test split is
intentionally not an input to this workflow.
"""
from __future__ import annotations

import argparse
import csv
import copy
import hashlib
import json
import math
import random
from pathlib import Path


def _read_manifest(path: Path, expected_split: str, expected_pol: str) -> dict:
    doc = json.loads(path.read_text(encoding="utf-8"))
    meta = doc.get("darkfleet_validation") or {}
    if meta.get("split") != expected_split:
        raise ValueError(f"{path}: expected split={expected_split!r}; test data is never accepted here")
    if meta.get("polarization") != expected_pol:
        raise ValueError(f"{path}: expected polarization={expected_pol!r}")
    if not doc.get("images"):
        raise ValueError(f"{path}: no images")
    ids = [x.get("id") for x in doc["images"]]
    if any(not isinstance(x, int) for x in ids) or len(ids) != len(set(ids)):
        raise ValueError(f"{path}: image IDs must be unique integers")
    return doc


def _annotation_signature(doc: dict) -> tuple:
    return tuple(sorted((a["image_id"], tuple(round(float(v), 5) for v in a["bbox"]))
                        for a in doc.get("annotations", [])))


def _pair_key(name: str) -> str:
    """Normalize OSSDD's Chip_VV/Chip_VH directory and filename conventions."""
    import re
    stem = Path(name).stem
    # OSSDD stores matching chips as Chip_VV/Chip_VV_<source-name> and
    # Chip_VH/Chip_VH_<source-name>; remove the leading polarization marker.
    stem = re.sub(r"(?i)^chip[_-](vv|vh)[_-]", "", stem)
    return re.sub(r"(?i)([_-])(vv|vh)$", "", stem)


def validate_paired_manifests(vv_train, vv_val, vh_train, vh_val) -> dict:
    """Require matching official split membership and labels for a fair band comparison."""
    paths = [Path(p).expanduser().resolve() for p in (vv_train, vv_val, vh_train, vh_val)]
    if len(set(paths)) != 4:
        raise ValueError("VV/VH train and validation manifests must be four distinct files")
    docs = [
        _read_manifest(paths[0], "train", "VV"),
        _read_manifest(paths[1], "val", "VV"),
        _read_manifest(paths[2], "train", "VH"),
        _read_manifest(paths[3], "val", "VH"),
    ]
    reports = {}
    for split, left, right in (("train", docs[0], docs[2]), ("val", docs[1], docs[3])):
        def keyed(doc):
            result = {}
            for image in doc["images"]:
                key = _pair_key(image["file_name"])
                if key in result:
                    raise ValueError(f"Ambiguous VV/VH pairing key {key!r} in {split}")
                result[key] = (image.get("width"), image.get("height"), image["id"])
            return result
        lk, rk = keyed(left), keyed(right)
        if set(lk) != set(rk):
            raise ValueError(f"VV/VH {split} chips are not paired: membership differs")
        if any(lk[k][:2] != rk[k][:2] for k in lk):
            raise ValueError(f"VV/VH {split} paired chip dimensions differ")
        # Re-map annotations through stable pair keys, not polarization-specific image IDs.
        def labels(doc):
            id_to_key = {x["id"]: _pair_key(x["file_name"]) for x in doc["images"]}
            return tuple(sorted((id_to_key[a["image_id"]], tuple(round(float(v), 5) for v in a["bbox"]))
                                for a in doc.get("annotations", [])))
        if labels(left) != labels(right):
            raise ValueError(f"VV/VH {split} annotation geometry differs")
        reports[split] = {"paired_chip_count": len(lk), "annotation_count": len(left.get("annotations", []))}
    return {"paired": True, "splits": reports, "test_split_accessed": False}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _train_one(dataset_root: Path, train_path: Path, val_path: Path, out_dir: Path,
               polarization: str, *, epochs: int, batch_size: int, max_images: int,
               learning_rate: float, seed: int, device: str) -> dict:
    import numpy as np
    import rasterio
    import torch
    from torch.utils.data import Dataset, DataLoader
    from torchvision.models.detection import fasterrcnn_mobilenet_v3_large_fpn

    train_doc = _read_manifest(train_path, "train", polarization)
    val_doc = _read_manifest(val_path, "val", polarization)
    train_available, val_available = len(train_doc["images"]), len(val_doc["images"])

    def bounded_subset(doc):
        # Deterministic, polarization-independent ordering. VV and VH have already
        # passed paired-membership validation, so both runs select the same chips.
        ordered = sorted(doc["images"], key=lambda item: _pair_key(item["file_name"]))
        selected = ordered[:max_images]
        selected_ids = {item["id"] for item in selected}
        return {**doc, "images": selected,
                "annotations": [a for a in doc.get("annotations", [])
                                if a["image_id"] in selected_ids]}

    train_doc = bounded_subset(train_doc)
    val_doc = bounded_subset(val_doc)
    root = dataset_root.resolve()
    for doc in (train_doc, val_doc):
        for image in doc["images"]:
            name = image.get("file_name", "")
            p = (root / name).resolve()
            if root not in p.parents or not p.is_file():
                raise ValueError(f"Missing or unsafe {polarization} raster: {name}")

    random.seed(seed); np.random.seed(seed); torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
    selected = ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device
    if selected == "cuda" and not torch.cuda.is_available():
        raise ValueError("CUDA requested but unavailable")

    class Chips(Dataset):
        def __init__(self, doc):
            self.images = doc["images"]
            self.anns = {x["id"]: [] for x in self.images}
            for a in doc.get("annotations", []):
                self.anns[a["image_id"]].append(a)
        def __len__(self): return len(self.images)
        def __getitem__(self, i):
            info = self.images[i]
            p = (root / info["file_name"]).resolve()
            with rasterio.open(p) as src:
                if src.count != 1 or src.width != info["width"] or src.height != info["height"] or src.dtypes[0] != "float32":
                    raise ValueError(f"Unexpected SAR raster shape/band/dtype: {p}")
                masked = src.read(1, masked=True)
            raw = np.asarray(masked.data, dtype=np.float32)
            valid = (~np.ma.getmaskarray(masked)) & np.isfinite(raw)
            values = raw[valid]
            if not values.size: raise ValueError(f"No valid pixels: {p}")
            lo, hi = np.percentile(values, [1, 99])
            if not np.isfinite(lo) or not np.isfinite(hi) or hi <= lo: hi = lo + 1.0
            scaled = np.zeros(raw.shape, dtype=np.float32)
            scaled[valid] = np.clip((raw[valid] - lo) / (hi - lo), 0, 1)
            tensor = torch.from_numpy(scaled.copy()).unsqueeze(0).repeat(3, 1, 1)
            boxes = []
            for a in self.anns[info["id"]]:
                x, y, w, h = a["bbox"]; boxes.append([x, y, x+w, y+h])
            target = {"boxes": torch.as_tensor(boxes, dtype=torch.float32).reshape(-1, 4),
                      "labels": torch.ones((len(boxes),), dtype=torch.int64),
                      "image_id": torch.tensor([info["id"]]),
                      "area": torch.as_tensor([b[2]*b[3] for b in boxes], dtype=torch.float32),
                      "iscrowd": torch.zeros((len(boxes),), dtype=torch.int64)}
            return tensor, target

    def collate(batch): return tuple(zip(*batch))
    generator = torch.Generator().manual_seed(seed)
    train_loader = DataLoader(Chips(train_doc), batch_size=batch_size, shuffle=True,
                              num_workers=0, collate_fn=collate, generator=generator)
    val_loader = DataLoader(Chips(val_doc), batch_size=batch_size, shuffle=False,
                            num_workers=0, collate_fn=collate)
    model = fasterrcnn_mobilenet_v3_large_fpn(weights=None, weights_backbone=None,
                                               num_classes=2, min_size=512, max_size=700).to(selected)
    optimizer = torch.optim.SGD([p for p in model.parameters() if p.requires_grad],
                                lr=learning_rate, momentum=0.9, weight_decay=0.0005)
    out_dir.mkdir(parents=True, exist_ok=False)
    history = []
    best_loss = float("inf")
    best_epoch = None

    def save_checkpoint(path, epoch, val_loss, is_best):
        payload = {"state_dict": copy.deepcopy({k: v.detach().cpu() for k, v in model.state_dict().items()}),
                   "checkpoint_schema_version": "1.1",
                   "model": "fasterrcnn_mobilenet_v3_large_fpn", "num_classes": 2,
                   "class_names": ["background", "ship"], "polarization": polarization,
                   "normalization": "per-chip 1st-99th percentile amplitude scaling to [0,1], repeated to 3 channels",
                   "seed": seed, "epoch": epoch, "validation_loss": val_loss,
                   "selected_by": "minimum_validation_loss", "is_best": is_best,
                   "dataset": {"name": "OSSDD", "train_manifest_sha256": _sha256(train_path),
                               "validation_manifest_sha256": _sha256(val_path),
                               "train_polarization": polarization, "validation_polarization": polarization},
                   "training": {"epochs_requested": epochs, "batch_size": batch_size,
                                "learning_rate": learning_rate, "device": selected}}
        tmp = path.with_suffix(path.suffix + ".tmp")
        torch.save(payload, tmp); tmp.replace(path)

    for epoch in range(1, epochs + 1):
        model.train()
        train_losses = []
        for images, targets in train_loader:
            images = [x.to(selected) for x in images]
            targets = [{k: v.to(selected) for k, v in t.items()} for t in targets]
            losses = model(images, targets); total = sum(losses.values())
            if not torch.isfinite(total): raise RuntimeError(f"Non-finite train loss at epoch {epoch}")
            optimizer.zero_grad(set_to_none=True); total.backward(); optimizer.step()
            train_losses.append(float(total.detach().cpu()))
        model.train()
        for module in model.modules():
            if isinstance(module, (torch.nn.modules.batchnorm._BatchNorm, torch.nn.modules.dropout._DropoutNd)):
                module.eval()
        # Faster R-CNN's training-mode loss path samples proposals. Give validation
        # a fixed epoch-specific RNG stream, then restore training RNG state.
        cpu_rng_state = torch.random.get_rng_state()
        cuda_rng_states = torch.cuda.get_rng_state_all() if selected == "cuda" else None
        validation_seed = seed + 100000 + epoch
        torch.manual_seed(validation_seed)
        if selected == "cuda": torch.cuda.manual_seed_all(validation_seed)
        val_losses = []
        try:
            with torch.no_grad():
                for images, targets in val_loader:
                    images = [x.to(selected) for x in images]
                    targets = [{k: v.to(selected) for k, v in t.items()} for t in targets]
                    total = sum(model(images, targets).values())
                    if not torch.isfinite(total): raise RuntimeError(f"Non-finite validation loss at epoch {epoch}")
                    val_losses.append(float(total.detach().cpu()))
        finally:
            torch.random.set_rng_state(cpu_rng_state)
            if cuda_rng_states is not None: torch.cuda.set_rng_state_all(cuda_rng_states)
        train_mean = sum(train_losses) / len(train_losses)
        val_mean = sum(val_losses) / len(val_losses)
        history.append({"epoch": epoch, "train_loss": train_mean, "validation_loss": val_mean,
                        "validation_seed": validation_seed,
                        "train_batches": len(train_losses), "validation_batches": len(val_losses)})
        save_checkpoint(out_dir / f"epoch_{epoch:03d}.pt", epoch, val_mean, False)
        if val_mean < best_loss:
            best_loss, best_epoch = val_mean, epoch
            save_checkpoint(out_dir / "best.pt", epoch, val_mean, True)
    save_checkpoint(out_dir / "last.pt", epochs, history[-1]["validation_loss"], False)

    curve_path = out_dir / "training_curves.csv"
    with curve_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["epoch", "train_loss", "validation_loss", "validation_seed", "train_batches", "validation_batches"])
        writer.writeheader(); writer.writerows(history)
    report = {"status": "training_complete", "polarization": polarization, "best_epoch": best_epoch,
              "best_validation_loss": best_loss, "history": history,
              "checkpoints": {"best": str(out_dir / "best.pt"), "last": str(out_dir / "last.pt"),
                              "per_epoch_directory": str(out_dir)},
              "training_curves_csv": str(curve_path), "train_images": len(train_doc["images"]),
              "train_images_available": train_available,
              "validation_images": len(val_doc["images"]),
              "validation_images_available": val_available, "test_split_used": False,
              "validation_loss_is_not_detection_accuracy": True}
    (out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def run_vv_vh_experiment(dataset_root, vv_train, vv_val, vh_train, vh_val, output_dir, *,
                         epochs=5, batch_size=2, max_images=500, learning_rate=0.0005,
                         seed=42, device="auto") -> dict:
    if isinstance(epochs, bool) or not isinstance(epochs, int) or not 1 <= epochs <= 100:
        raise ValueError("epochs must be between 1 and 100")
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 1 <= batch_size <= 16:
        raise ValueError("batch_size must be between 1 and 16")
    if isinstance(max_images, bool) or not isinstance(max_images, int) or not 1 <= max_images <= 100000:
        raise ValueError("max_images must be between 1 and 100000")
    if not math.isfinite(learning_rate) or not 0 < learning_rate <= 0.1:
        raise ValueError("learning_rate must be in (0, 0.1]")
    if device not in ("auto", "cpu", "cuda"): raise ValueError("device must be auto, cpu, or cuda")
    root = Path(dataset_root).expanduser().resolve()
    out = Path(output_dir).expanduser().resolve()
    if out.exists(): raise ValueError("Output directory already exists; choose a new path")
    pairing = validate_paired_manifests(vv_train, vv_val, vh_train, vh_val)
    out.mkdir(parents=True)
    common = {"epochs": epochs, "batch_size": batch_size, "max_images": max_images,
              "learning_rate": learning_rate, "seed": seed, "device": device}
    vv = _train_one(root, Path(vv_train).resolve(), Path(vv_val).resolve(), out / "VV",
                    "VV", **common)
    vh = _train_one(root, Path(vh_train).resolve(), Path(vh_val).resolve(), out / "VH",
                    "VH", **common)
    result = {"status": "experiment_complete", "experiment": "controlled_VV_vs_VH",
              "pairing_validation": pairing, "shared_training_configuration": common,
              "VV": vv, "VH": vh, "test_split_used": False,
              "selection_rule": "lowest validation loss independently within each polarization",
              "interpretation": "Compare validation loss only as an optimization diagnostic. Use pixel-space AP/precision/recall evaluation on validation after selecting checkpoints; do not infer detection superiority from loss alone. Freeze choices before a single held-out test evaluation."}
    (out / "experiment_report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description="Controlled research-only OSSDD VV/VH training; never reads test split")
    parser.add_argument("--dataset-root", required=True)
    parser.add_argument("--vv-train", required=True); parser.add_argument("--vv-val", required=True)
    parser.add_argument("--vh-train", required=True); parser.add_argument("--vh-val", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--epochs", type=int, default=5); parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument("--max-images", type=int, default=500); parser.add_argument("--learning-rate", type=float, default=0.0005)
    parser.add_argument("--seed", type=int, default=42); parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    args = parser.parse_args()
    result = run_vv_vh_experiment(args.dataset_root, args.vv_train, args.vv_val, args.vh_train, args.vh_val,
                                  args.output_dir, epochs=args.epochs, batch_size=args.batch_size,
                                  max_images=args.max_images, learning_rate=args.learning_rate,
                                  seed=args.seed, device=args.device)
    print(json.dumps({"status": result["status"], "output_dir": args.output_dir,
                      "VV_best_epoch": result["VV"]["best_epoch"], "VH_best_epoch": result["VH"]["best_epoch"],
                      "test_split_used": False}, indent=2))


if __name__ == "__main__":
    main()
