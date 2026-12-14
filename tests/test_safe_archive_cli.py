import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from darkfleet.sanctions.cli import main


class SafeExtractionCLITests(unittest.TestCase):
    @patch("darkfleet.sanctions.cli.extract_sentinel1_safe_archive")
    @patch("darkfleet.sanctions.cli.write_extraction_report")
    def test_extract_command_forwards_limits(self, write_report, extract):
        extract.return_value = {"file_count": 2, "manifest_path": "/tmp/S1.SAFE/manifest.safe"}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main([
                    "extract-sentinel1-safe", "--archive", str(root / "scene.zip"),
                    "--output-dir", str(root / "out"), "--max-files", "25",
                    "--report", str(root / "report.json"),
                ])
        self.assertEqual(code, 0)
        self.assertEqual(extract.call_args.kwargs["max_files"], 25)
        write_report.assert_called_once()


if __name__ == "__main__":
    unittest.main()
