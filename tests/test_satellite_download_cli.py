"""CLI tests for Sentinel-1 product acquisition."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from darkfleet.sanctions.cli import main


class Sentinel1DownloadCLITests(unittest.TestCase):
    @patch("darkfleet.sanctions.cli.download_sentinel1_product")
    def test_download_command_passes_name_path_and_limit(self, download):
        download.return_value = {"bytes": 123, "sha256": "abc"}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "scene.zip"
            with contextlib.redirect_stdout(io.StringIO()):
                result = main([
                    "download-sentinel1", "--product-name", "S1_TEST.SAFE",
                    "--output", str(output), "--max-bytes", "1000",
                ])
        self.assertEqual(result, 0)
        download.assert_called_once_with("S1_TEST.SAFE", output, max_bytes=1000)


if __name__ == "__main__":
    unittest.main()
