"""CLI integration test for Sentinel-1 catalogue discovery."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from darkfleet.sanctions.cli import main


class Sentinel1CLITests(unittest.TestCase):
    @patch("darkfleet.sanctions.cli.discover_sentinel1_grd")
    def test_discovery_command_writes_json_report(self, discover):
        discover.return_value = {
            "schema_version": "1.0",
            "status": "catalogue_metadata_discovered",
            "returned_count": 1,
            "items": [{"id": "S1_TEST"}],
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "nested" / "catalogue.json"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main([
                    "discover-sentinel1",
                    "--bbox", "72,10,74,12",
                    "--datetime", "2026-01-01T00:00:00Z/2026-01-31T00:00:00Z",
                    "--output", str(output),
                ]), 0)
            raw = output.read_text(encoding="utf-8")
            self.assertTrue(raw.endswith("\n"))
            self.assertEqual(json.loads(raw)["items"][0]["id"], "S1_TEST")
        discover.assert_called_once()


if __name__ == "__main__":
    unittest.main()
