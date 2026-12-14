"""CLI tests for running SNAP GPT."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from darkfleet.sanctions.cli import main


class SnapExecutionCLITests(unittest.TestCase):
    @patch("darkfleet.sanctions.cli.run_sentinel1_snap_graph")
    def test_run_command_calls_wrapper_and_reports_output(self, runner):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "scene.SAFE" / "manifest.safe"
            manifest.parent.mkdir()
            manifest.write_text("<safe/>", encoding="utf-8")
            graph = root / "graph.xml"
            graph.write_text("<graph/>", encoding="utf-8")
            output = root / "output.tif"
            log = root / "snap.log"
            runner.return_value = {
                "status": "processed", "output_bytes": 1234,
                "output_sha256": "a" * 64,
            }
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                result = main([
                    "run-sentinel1-snap",
                    "--manifest", str(manifest),
                    "--graph", str(graph),
                    "--output-geotiff", str(output),
                    "--log", str(log),
                    "--map-projection", "EPSG:32631",
                ])
            self.assertEqual(result, 0)
            runner.assert_called_once()
            self.assertIn("1234 bytes", stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
