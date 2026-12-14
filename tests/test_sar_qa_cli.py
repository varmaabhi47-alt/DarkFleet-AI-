"""CLI tests for Sentinel-1 raster metadata preflight."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from darkfleet.sanctions.cli import main


class SarRasterPreflightCLITests(unittest.TestCase):
    @patch("darkfleet.sanctions.cli.inspect_sentinel1_raster")
    def test_inspect_command_writes_report(self, inspector):
        inspector.return_value = {
            "status": "metadata_plausible_not_pixel_validated",
            "band_count": 2,
            "notice": "Metadata and sampled pixels; calibration not verified.",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "report.json"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                result = main([
                    "inspect-sentinel1-raster",
                    "--input", str(root / "scene.tif"),
                    "--output", str(output),
                ])
            self.assertEqual(result, 0)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8"))["band_count"], 2)
            self.assertIn("2 bands", stdout.getvalue())
            inspector.assert_called_once_with(root / "scene.tif", max_sample_pixels=1000000)


if __name__ == "__main__":
    unittest.main()
