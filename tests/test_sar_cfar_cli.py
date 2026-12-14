"""CLI tests for the experimental Sentinel-1 CA-CFAR command."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from darkfleet.sanctions.cli import main


class CfarCliTests(unittest.TestCase):
    @patch("darkfleet.sanctions.cli.detect_sentinel1_cfar")
    def test_cli_passes_parameters_and_reports_candidates(self, detector):
        detector.return_value = {"cluster_count": 3, "candidate_pixel_count": 5}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = main([
                    "detect-sentinel1-cfar",
                    "--input", str(root / "scene.tif"),
                    "--output", str(root / "candidates.geojson"),
                    "--band", "2", "--pfa", "0.0001",
                    "--guard-cells", "1", "--reference-cells", "4",
                ])
        self.assertEqual(result, 0)
        self.assertIn("3 experimental bright-target clusters", output.getvalue())
        detector.assert_called_once_with(
            root / "scene.tif", root / "candidates.geojson",
            band=2, pfa=0.0001, guard_cells=1, reference_cells=4,
            max_pixels=1000000, max_candidates=100000,
            min_cluster_pixels=1,
        )


if __name__ == "__main__":
    unittest.main()
