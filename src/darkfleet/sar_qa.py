"""Metadata-only quality checks for processed Sentinel-1 GeoTIFFs.

This is a preflight check, not pixel validation, scientific validation, or
vessel detection. Rasterio is an optional dependency (install the 'sar' extra).
"""
from __future__ import annotations

import math
from pathlib import Path


def inspect_sentinel1_raster(input_path: str | Path) -> dict[str, object]:
    """Inspect raster structure and georeferencing without loading pixel arrays."""
    path = Path(input_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Raster does not exist: {path}")
    if path.stat().st_size == 0:
        raise ValueError("Raster file is empty")

    try:
        import rasterio
    except ImportError as exc:
        raise RuntimeError(
            "Raster inspection requires optional dependencies; install with "
            "'pip install -e .[sar]' (rasterio)"
        ) from exc

    with rasterio.open(path) as dataset:
        width = int(dataset.width)
        height = int(dataset.height)
        band_count = int(dataset.count)
        crs = dataset.crs
        bounds = dataset.bounds
        transform = dataset.transform
        pixel_width = abs(float(transform.a))
        pixel_height = abs(float(transform.e))
        bounds_values = [
            float(bounds.left), float(bounds.bottom),
            float(bounds.right), float(bounds.top),
        ]
        warnings: list[str] = []
        errors: list[str] = []

        if width <= 0 or height <= 0:
            errors.append("Raster dimensions must be positive")
        if band_count <= 0:
            errors.append("Raster must contain at least one band")
        if crs is None:
            errors.append("Missing CRS; geographic placement cannot be established")
        elif not bool(getattr(crs, "is_projected", False)):
            warnings.append("CRS is not projected; verify this is intentional for the analysis")
        if not all(math.isfinite(value) for value in bounds_values):
            errors.append("Raster bounds contain non-finite values")
        elif bounds_values[0] >= bounds_values[2] or bounds_values[1] >= bounds_values[3]:
            errors.append("Raster bounds are empty or inverted")
        if not math.isfinite(pixel_width) or not math.isfinite(pixel_height) or pixel_width <= 0 or pixel_height <= 0:
            errors.append("Affine transform has invalid pixel dimensions")
        if not all(math.isfinite(float(value)) for value in (transform.b, transform.d)):
            errors.append("Affine transform contains non-finite rotation terms")

        nodata_values = list(dataset.nodatavals)
        if len(nodata_values) != band_count:
            warnings.append("Nodata metadata count does not match raster band count")
        elif any(value is None for value in nodata_values):
            warnings.append("One or more bands do not declare a nodata value")

        if band_count == 1:
            warnings.append("Only one band is present; confirm the required polarization is available")
        if not errors and not warnings:
            warnings.append("Metadata checks passed; pixel values and scientific quality remain unverified")

        return {
            "status": "metadata_review_required" if errors else "metadata_plausible_not_pixel_validated",
            "input_path": str(path.resolve()),
            "file_bytes": path.stat().st_size,
            "driver": str(dataset.driver),
            "width": width,
            "height": height,
            "band_count": band_count,
            "crs": str(crs) if crs is not None else None,
            "crs_is_projected": bool(getattr(crs, "is_projected", False)) if crs is not None else None,
            "bounds": {
                "left": bounds_values[0], "bottom": bounds_values[1],
                "right": bounds_values[2], "top": bounds_values[3],
            },
            "pixel_size": {"x": pixel_width, "y": pixel_height},
            "transform": [float(value) for value in transform[:6]],
            "dtypes": list(dataset.dtypes),
            "nodatavals": nodata_values,
            "block_shapes": [list(shape) for shape in dataset.block_shapes],
            "warnings": warnings,
            "errors": errors,
            "notice": (
                "Metadata-only preflight. No pixel values were read or evaluated; "
                "this does not validate calibration, geolocation accuracy, image quality, "
                "or vessel detections."
            ),
        }
