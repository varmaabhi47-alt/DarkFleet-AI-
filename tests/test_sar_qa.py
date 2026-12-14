"""Tests for metadata-only Sentinel-1 raster preflight."""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from darkfleet.sar_qa import inspect_sentinel1_raster


class FakeTransform:
    a, b, c, d, e, f = 10.0, 0.0, 500000.0, 0.0, -10.0, 1000000.0
    def __getitem__(self, item):
        return (self.a, self.b, self.c, self.d, self.e, self.f)[item]
    def __iter__(self):
        return iter((self.a, self.b, self.c, self.d, self.e, self.f))


class FakeBounds:
    left, bottom, right, top = 500000.0, 900000.0, 501000.0, 901000.0


class FakeCRS:
    is_projected = True
    def __str__(self):
        return "EPSG:32631"


class FakeDataset:
    width, height, count = 100, 100, 2
    crs, bounds, transform = FakeCRS(), FakeBounds(), FakeTransform()
    driver = "GTiff"
    dtypes = ("float32", "float32")
    nodatavals = (None, None)
    block_shapes = ((256, 256), (256, 256))
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False


class SarRasterPreflightTests(unittest.TestCase):
    def test_reports_metadata_and_explicit_limits(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scene.tif"
            path.write_bytes(b"not-read-by-metadata-inspector")
            fake = types.SimpleNamespace(open=lambda _path: FakeDataset())
            with patch.dict(sys.modules, {"rasterio": fake}):
                report = inspect_sentinel1_raster(path)
        self.assertEqual(report["status"], "metadata_plausible_not_pixel_validated")
        self.assertEqual(report["band_count"], 2)
        self.assertEqual(report["crs"], "EPSG:32631")
        self.assertIn("No pixel values were read", report["notice"])
        self.assertTrue(any("do not declare a nodata" in item for item in report["warnings"]))

    def test_missing_file_fails_before_optional_import(self):
        with self.assertRaises(FileNotFoundError):
            inspect_sentinel1_raster("/path/that/does/not/exist.tif")

    def test_missing_crs_is_review_required(self):
        class NoCRSDataset(FakeDataset):
            crs = None
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "scene.tif"
            path.write_bytes(b"test")
            fake = types.SimpleNamespace(open=lambda _path: NoCRSDataset())
            with patch.dict(sys.modules, {"rasterio": fake}):
                report = inspect_sentinel1_raster(path)
        self.assertEqual(report["status"], "metadata_review_required")
        self.assertTrue(any("Missing CRS" in item for item in report["errors"]))


if __name__ == "__main__":
    unittest.main()
