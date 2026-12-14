"""Inspect and normalize OSSDD SAR ship-chip annotations for research workflows.

Coordinates remain in image-pixel space. This module deliberately does not
invent geographic coordinates or convert chip labels into WGS84 points.
"""
from __future__ import annotations
import csv
import math
from pathlib import Path


def _parse_aabb(path: Path, *, width: int, height: int) -> list[dict]:
    try:
        lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except OSError as exc:
        raise ValueError(f"Could not read annotation {path}: {exc}") from exc
    if not lines:
        raise ValueError(f"Annotation file is empty: {path}")
    try:
        declared = int(lines[0])
    except ValueError as exc:
        raise ValueError(f"First annotation line must be an object count: {path}") from exc
    if declared < 0 or declared != len(lines) - 1:
        raise ValueError(f"Declared box count does not match annotation rows: {path}")
    boxes = []
    for line_number, line in enumerate(lines[1:], 2):
        fields = line.split()
        if len(fields) < 5:
            raise ValueError(f"Annotation {path}:{line_number} needs index and four box coordinates")
        try:
            index = int(fields[0])
            xmin, ymin, xmax, ymax = map(float, fields[1:5])
        except ValueError as exc:
            raise ValueError(f"Invalid numeric AABB at {path}:{line_number}") from exc
        if index < 0 or not all(math.isfinite(v) for v in (xmin, ymin, xmax, ymax)):
            raise ValueError(f"Non-finite or negative-index AABB at {path}:{line_number}")
        if not (0 <= xmin < xmax <= width and 0 <= ymin < ymax <= height):
            raise ValueError(f"AABB outside {width}x{height} chip bounds at {path}:{line_number}")
        boxes.append({"index": index, "xmin": xmin, "ymin": ymin, "xmax": xmax, "ymax": ymax,
                      "center_x": (xmin+xmax)/2, "center_y": (ymin+ymax)/2})
    return boxes


def inspect_ossdd_dataset(dataset_root, *, split: str = "all", polarization: str = "VV",
                          max_chips: int = 5000, verify_rasters: bool = False) -> dict:
    """Validate OSSDD files/labels and emit a bounded chip manifest."""
    root = Path(dataset_root).expanduser().resolve()
    if split not in {"all", "train", "val", "test"}:
        raise ValueError("split must be all, train, val, or test")
    if polarization not in {"VV", "VH"}:
        raise ValueError("polarization must be VV or VH")
    if isinstance(max_chips, bool) or not isinstance(max_chips, int) or not 1 <= max_chips <= 50000:
        raise ValueError("max_chips must be between 1 and 50000")
    csv_path = root / "metadata.csv"
    if not csv_path.is_file():
        raise ValueError(f"metadata.csv not found under dataset root: {root}")
    records, seen = [], set()
    split_counts = {"train": 0, "val": 0, "test": 0}
    total_boxes = 0
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not {"file_name", "split"}.issubset(reader.fieldnames):
            raise ValueError("metadata.csv must include file_name and split columns")
        for row_number, row in enumerate(reader, 2):
            filename = (row.get("file_name") or "").strip()
            row_split = (row.get("split") or "").strip().lower()
            if not filename or Path(filename).name != filename or filename in {".", ".."}:
                raise ValueError(f"Unsafe or missing file_name at metadata.csv row {row_number}")
            if filename in seen:
                raise ValueError(f"Duplicate file_name in metadata.csv: {filename}")
            seen.add(filename)
            if row_split not in split_counts:
                raise ValueError(f"Unknown split {row_split!r} at metadata.csv row {row_number}")
            split_counts[row_split] += 1
            if split != "all" and row_split != split:
                continue
            if len(records) >= max_chips:
                raise ValueError(f"Selected chip count exceeds --max-chips={max_chips}; choose a split or raise the limit")
            width = height = 700 if row_split == "train" else 512
            image_path = root / f"Chip_{polarization}" / f"Chip_{polarization}_{filename}"
            annotation_dir = root / "Metadata_aabb"
            annotation_candidates = [
                annotation_dir / f"Metadata_aabb_{Path(filename).stem}.txt",
                annotation_dir / f"Metadata_aabb_{filename}.txt",
            ]
            existing_annotations = [path for path in annotation_candidates if path.is_file()]
            if len(existing_annotations) != 1:
                if not existing_annotations:
                    raise ValueError(f"Missing AABB annotation for {filename}; checked stem and full-filename conventions")
                raise ValueError(f"Ambiguous AABB annotation files for {filename}")
            annotation_path = existing_annotations[0]
            if not image_path.is_file():
                raise ValueError(f"Missing {polarization} chip: {image_path}")
            if not annotation_path.is_file():
                raise ValueError(f"Missing AABB annotation: {annotation_path}")
            boxes = _parse_aabb(annotation_path, width=width, height=height)
            raster_validation = None
            if verify_rasters:
                try:
                    import numpy as np
                    import rasterio
                except ImportError as exc:
                    raise ValueError("Raster verification requires optional SAR dependencies: pip install -e '.[sar]'") from exc
                try:
                    with rasterio.open(image_path) as dataset:
                        if dataset.count != 1 or dataset.width != width or dataset.height != height:
                            raise ValueError(f"Unexpected raster shape/bands for {filename}: {dataset.width}x{dataset.height}, {dataset.count} bands")
                        if dataset.dtypes[0] != "float32":
                            raise ValueError(f"Expected float32 SAR amplitude chip for {filename}, got {dataset.dtypes[0]}")
                        pixels = dataset.read(1, masked=True)
                        values = np.asarray(pixels.compressed(), dtype=np.float32)
                        if values.size == 0 or not np.isfinite(values).all():
                            raise ValueError(f"Raster has no valid finite pixels: {filename}")
                        raster_validation = {
                            "readable": True, "width": dataset.width, "height": dataset.height,
                            "band_count": dataset.count, "dtype": dataset.dtypes[0],
                            "valid_pixel_count": int(values.size),
                            "masked_pixel_count": int(pixels.size - values.size),
                            "negative_pixel_count": int(np.count_nonzero(values < 0)),
                            "minimum": float(values.min()), "maximum": float(values.max()),
                        }
                except Exception as exc:
                    if isinstance(exc, ValueError):
                        raise
                    raise ValueError(f"Could not read SAR raster {image_path}: {exc}") from exc
            total_boxes += len(boxes)
            records.append({
                "file_name": filename, "split": row_split, "polarization": polarization,
                "image_path": str(image_path.relative_to(root)),
                "annotation_path": str(annotation_path.relative_to(root)),
                "width": width, "height": height, "box_count": len(boxes), "boxes": boxes,
                "scene_class": row.get("class"), "raster_validation": raster_validation,
            })
    if not records:
        raise ValueError("No dataset chips matched the requested split")
    return {
        "dataset": "OpenSARShip-Ship-Detection-Dataset (OSSDD)",
        "dataset_repository": "https://huggingface.co/datasets/sylviaHoch/OpenSARShip-Ship-Detection-Dataset",
        "dataset_license": "CC-BY-NC-SA-4.0 (annotations, metadata and accompanying code; verify current dataset card)",
        "imagery_terms": "Modified Copernicus Sentinel-1 data; see Sentinel Data Legal Notice",
        "usage_scope": "research_prototype_non_commercial",
        "split_filter": split, "polarization": polarization,
        "metadata_chip_counts": split_counts,
        "inspected_chip_count": len(records), "inspected_box_count": total_boxes,
        "coordinate_system": "pixel coordinates; origin top-left; not geographic coordinates",
        "records": records,
        "limitations": [
            "Dataset inspection only; not model training or accuracy evaluation.",
            "Raster pixel checks do not prove radiometric calibration, geolocation, or scientific suitability.",
            "Chip pixel coordinates are not WGS84 positions; do not geolocate without a valid per-chip transform.",
            "VV and VH are separate single-band images; this output selects one polarization.",
            "Non-commercial terms apply to annotations/metadata/code; imagery has separate Copernicus terms.",
            "Keep the official train/val/test split intact; do not randomly repartition chips."
        ],
    }



def build_ossdd_coco(dataset_root, *, split: str = "all", polarization: str = "VV",
                     max_chips: int = 5000, verify_rasters: bool = False) -> dict:
    """Convert validated OSSDD pixel-space AABBs into a COCO detection JSON object."""
    manifest = inspect_ossdd_dataset(
        dataset_root, split=split, polarization=polarization, max_chips=max_chips,
        verify_rasters=verify_rasters
    )
    images, annotations = [], []
    annotation_id = 1
    for image_id, record in enumerate(manifest["records"], 1):
        images.append({
            "id": image_id,
            "file_name": record["image_path"],
            "width": record["width"],
            "height": record["height"],
            "license": 1,
            "split": record["split"],
        })
        for box in record["boxes"]:
            width = box["xmax"] - box["xmin"]
            height = box["ymax"] - box["ymin"]
            annotations.append({
                "id": annotation_id,
                "image_id": image_id,
                "category_id": 1,
                "bbox": [box["xmin"], box["ymin"], width, height],
                "area": width * height,
                "iscrowd": 0,
                "source_object_index": box["index"],
            })
            annotation_id += 1
    return {
        "info": {
            "description": "OSSDD Sentinel-1 SAR ship detection; converted from author-provided AABB pixel annotations",
            "version": "1.0",
            "year": 2026,
            "contributor": "DarkFleet AI research prototype",
            "license": "CC-BY-NC-SA-4.0 for dataset annotations/metadata/code; imagery subject to Copernicus Sentinel Data Terms",
            "source": manifest["dataset_repository"],
            "usage_scope": "non-commercial research prototype",
            "polarization": polarization,
            "split_filter": split,
            "coordinate_system": "top-left-origin image pixels",
            "attribution": "Contains modified Copernicus Sentinel data, processed and annotated by the OSSDD dataset authors.",
        },
        "licenses": [{
            "id": 1,
            "name": "CC-BY-NC-SA-4.0 (annotations/metadata/code; imagery terms separate)",
            "url": "https://creativecommons.org/licenses/by-nc-sa/4.0/",
        }],
        "categories": [{"id": 1, "name": "ship", "supercategory": "vessel"}],
        "images": images,
        "annotations": annotations,
        "darkfleet_validation": {
            "dataset_chip_count": manifest["inspected_chip_count"],
            "ship_box_count": manifest["inspected_box_count"],
            "split": split,
            "polarization": polarization,
            "not_georeferenced": True,
            "not_model_evaluation": True,
            "raster_verification_requested": verify_rasters,
        },
    }
