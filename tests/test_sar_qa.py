"""Tests for metadata and bounded pixel-sample Sentinel-1 raster QA."""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np

from darkfleet.sar_qa import inspect_sentinel1_raster


class FakeTransform:
    a, b, c, d, e, f = 10.0, 0.0, 500000.0, 0.0, -10.0, 1000000.0
    def __getitem__(self, item): return (self.a, self.b, self.c, self.d, self.e, self.f)[item]


class FakeBounds:
    left, bottom, right, top = 500000.0, 900000.0, 501000.0, 901000.0


class FakeCRS:
    is_projected = True
    def __str__(self): return "EPSG:32631"


class FakeDataset:
    width, height, count = 4, 4, 2
    crs, bounds, transform = FakeCRS(), FakeBounds(), FakeTransform()
    driver, dtypes = "GTiff", ("float32", "float32")
    nodatavals, block_shapes = (-9999.0, -9999.0), ((4, 4), (4, 4))
    def __init__(self, values=None):
        self.values = values if values is not None else np.stack([np.ones((4,4)), np.array([[1,2,3,4]]*4)])
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self, out_shape, masked, resampling):
        assert masked is False
        return self.values


class SarRasterPreflightTests(unittest.TestCase):
    def _inspect(self, dataset, max_sample_pixels=100):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scene.tif"
            path.write_bytes(b"fixture")
            fake = types.SimpleNamespace(
                open=lambda _path: dataset,
                enums=types.SimpleNamespace(Resampling=types.SimpleNamespace(nearest="nearest")),
            )
            with patch.dict(sys.modules, {"rasterio": fake}):
                return inspect_sentinel1_raster(path, max_sample_pixels=max_sample_pixels)

    def test_reports_metadata_and_sampled_pixel_statistics(self):
        report = self._inspect(FakeDataset())
        self.assertEqual(report["status"], "sampled_values_plausible_not_calibration_verified")
        self.assertEqual(report["band_count"], 2)
        self.assertEqual(report["crs"], "EPSG:32631")
        self.assertEqual(report["band_pixel_statistics"][0]["positive_fraction"], 1.0)
        self.assertEqual(report["pixel_sampling"]["sampled_pixels_per_band"], 16)
        self.assertIn("does not prove linear Sigma0", report["notice"])

    def test_flags_negative_or_zero_values_for_linear_intensity_review(self):
        values = np.ones((2,4,4), dtype=float)
        values[0,0,0] = -20.0
        values[0,0,1] = 0.0
        report = self._inspect(FakeDataset(values))
        self.assertEqual(report["status"], "pixel_review_required")
        self.assertFalse(report["band_pixel_statistics"][0]["positive_intensity_compatible"])
        self.assertEqual(report["band_pixel_statistics"][0]["negative_pixels"], 1)
        self.assertEqual(report["band_pixel_statistics"][0]["zero_pixels"], 1)

    def test_flags_all_invalid_band(self):
        values = np.full((2,4,4), -9999.0)
        report = self._inspect(FakeDataset(values))
        self.assertEqual(report["status"], "metadata_review_required")
        self.assertTrue(any("no finite non-nodata" in item for item in report["errors"]))

    def test_enforces_sample_cap_and_validates_limit(self):
        report = self._inspect(FakeDataset(), max_sample_pixels=4)
        self.assertLessEqual(report["pixel_sampling"]["sampled_pixels_per_band"], 4)
        with self.assertRaises(ValueError):
            inspect_sentinel1_raster("unused.tif", max_sample_pixels=0)

    def test_missing_file_fails_before_optional_import(self):
        with self.assertRaises(FileNotFoundError):
            inspect_sentinel1_raster("/path/that/does/not/exist.tif")

    def test_missing_crs_is_review_required(self):
        class NoCRSDataset(FakeDataset):
            crs = None
        report = self._inspect(NoCRSDataset())
        self.assertEqual(report["status"], "metadata_review_required")
        self.assertTrue(any("Missing CRS" in item for item in report["errors"]))


if __name__ == "__main__":
    unittest.main()
