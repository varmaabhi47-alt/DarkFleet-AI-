"""Metadata and bounded pixel-distribution QA for processed Sentinel-1 GeoTIFFs.

Pixel statistics can flag suspicious inputs but cannot prove radiometric calibration
or distinguish every linear-intensity raster from every dB raster.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any


def inspect_sentinel1_raster(
    input_path: str | Path, *, max_sample_pixels: int = 1_000_000
) -> dict[str, Any]:
    """Inspect raster metadata and a deterministic, bounded sample of every band."""
    if isinstance(max_sample_pixels, bool) or not isinstance(max_sample_pixels, int) or max_sample_pixels < 1:
        raise ValueError("max_sample_pixels must be a positive integer")
    path = Path(input_path).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"Raster does not exist: {path}")
    if path.stat().st_size == 0:
        raise ValueError("Raster file is empty")
    try:
        import numpy as np
        import rasterio
    except ImportError as exc:
        raise RuntimeError(
            "Raster inspection requires optional dependencies; install with "
            "'pip install -e .[sar]' (NumPy and Rasterio)"
        ) from exc

    with rasterio.open(path) as dataset:
        width, height, band_count = int(dataset.width), int(dataset.height), int(dataset.count)
        crs, bounds, transform = dataset.crs, dataset.bounds, dataset.transform
        pixel_width, pixel_height = abs(float(transform.a)), abs(float(transform.e))
        bounds_values = [float(bounds.left), float(bounds.bottom), float(bounds.right), float(bounds.top)]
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

        if width * height <= max_sample_pixels:
            sample_width, sample_height = width, height
        else:
            sample_width = max(1, min(width, int(math.sqrt(max_sample_pixels * width / height))))
            sample_height = max(1, min(height, max_sample_pixels // sample_width))
        sampled = dataset.read(
            out_shape=(band_count, sample_height, sample_width),
            masked=False,
            resampling=rasterio.enums.Resampling.nearest,
        )
        band_stats: list[dict[str, Any]] = []
        for index in range(band_count):
            values = np.asarray(sampled[index], dtype=np.float64)
            finite = np.isfinite(values)
            nodata = nodata_values[index] if index < len(nodata_values) else None
            if nodata is not None:
                try:
                    if math.isnan(float(nodata)):
                        finite &= ~np.isnan(values)
                    else:
                        finite &= values != float(nodata)
                except (TypeError, ValueError):
                    warnings.append(f"Band {index + 1} has an unreadable nodata declaration")
            valid = values[finite]
            positive = valid[valid > 0]
            negative_count = int((valid < 0).sum())
            zero_count = int((valid == 0).sum())
            if valid.size:
                percentiles = np.percentile(valid, [1, 50, 99])
                minimum, maximum = float(valid.min()), float(valid.max())
                positive_fraction = float(positive.size / valid.size)
                nonpositive_fraction = float((negative_count + zero_count) / valid.size)
                compatible = bool(positive_fraction >= 0.99)
            else:
                percentiles = [None, None, None]
                minimum = maximum = None
                positive_fraction = nonpositive_fraction = 0.0
                compatible = False
            band_stats.append({
                "band": index + 1,
                "dtype": str(dataset.dtypes[index]),
                "sampled_pixels": int(values.size),
                "finite_non_nodata_pixels": int(valid.size),
                "non_finite_or_nodata_pixels": int(values.size - valid.size),
                "negative_pixels": negative_count,
                "zero_pixels": zero_count,
                "positive_fraction": positive_fraction,
                "nonpositive_fraction": nonpositive_fraction,
                "minimum": minimum,
                "p01": None if percentiles[0] is None else float(percentiles[0]),
                "median": None if percentiles[1] is None else float(percentiles[1]),
                "p99": None if percentiles[2] is None else float(percentiles[2]),
                "maximum": maximum,
                "positive_intensity_compatible": compatible,
            })
            if not valid.size:
                errors.append(f"Band {index + 1} has no finite non-nodata sampled pixels")
            elif not compatible:
                warnings.append(
                    f"Band {index + 1} contains more than 1% zero/negative sampled values; "
                    "it is not safely compatible with the current positive-linear-intensity CFAR input contract"
                )
        if not errors and not warnings:
            warnings.append("Metadata and sampled-value checks passed; calibration and scientific quality remain unverified")

        return {
            "status": "metadata_review_required" if errors else (
                "pixel_review_required" if any(not b["positive_intensity_compatible"] for b in band_stats)
                else "sampled_values_plausible_not_calibration_verified"
            ),
            "input_path": str(path.resolve()),
            "file_bytes": path.stat().st_size,
            "driver": str(dataset.driver),
            "width": width, "height": height, "band_count": band_count,
            "crs": str(crs) if crs is not None else None,
            "crs_is_projected": bool(getattr(crs, "is_projected", False)) if crs is not None else None,
            "bounds": {"left": bounds_values[0], "bottom": bounds_values[1], "right": bounds_values[2], "top": bounds_values[3]},
            "pixel_size": {"x": pixel_width, "y": pixel_height},
            "transform": [float(value) for value in transform[:6]],
            "dtypes": list(dataset.dtypes),
            "nodatavals": nodata_values,
            "block_shapes": [list(shape) for shape in dataset.block_shapes],
            "pixel_sampling": {
                "method": "deterministic_nearest_neighbour_full_extent_sample",
                "sample_width": sample_width, "sample_height": sample_height,
                "max_sample_pixels_per_band": max_sample_pixels,
                "sampled_pixels_per_band": sample_width * sample_height,
            },
            "band_pixel_statistics": band_stats,
            "linear_intensity_assessment": {
                "status": "positive_values_compatible_only_not_calibration_verified",
                "meaning": "A high fraction of positive samples is compatible with linear intensity but does not prove Sigma0 calibration or units. Confirm the SNAP graph, source product and processing metadata.",
            },
            "warnings": warnings,
            "errors": errors,
            "notice": (
                "Metadata plus bounded pixel-sample QA. Sampling can miss local defects. "
                "Positive values do not prove linear Sigma0 calibration; dB/linear units "
                "and radiometric correctness must be confirmed from processing provenance."
            ),
        }
