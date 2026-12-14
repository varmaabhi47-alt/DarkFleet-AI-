"""Tests for controlled SNAP GPT execution."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from darkfleet.sar_execute import run_sentinel1_snap_graph


TIFF = b"II*\x00" + b"\x08\x00\x00\x00" + b"test"


class SnapExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.graph = self.root / "graph.xml"
        self.graph.write_text("<graph/>", encoding="utf-8")
        self.manifest = self.root / "scene.SAFE" / "manifest.safe"
        self.manifest.parent.mkdir()
        self.manifest.write_text("<safe/>", encoding="utf-8")
        self.output = self.root / "out.tif"
        self.log = self.root / "run.log"

    def tearDown(self):
        self.temp.cleanup()

    @patch("darkfleet.sar_execute.shutil.which", return_value="/usr/bin/gpt")
    @patch("darkfleet.sar_execute.subprocess.run")
    def test_success_requires_valid_tiff_and_returns_hash(self, run, which):
        def execute(command, **kwargs):
            self.output.write_bytes(TIFF)
            return type("Completed", (), {"stdout": "done", "stderr": "", "returncode": 0})()
        run.side_effect = execute
        result = run_sentinel1_snap_graph(
            self.graph, self.manifest, self.output, self.log,
            map_projection="EPSG:32631",
        )
        self.assertEqual(result["status"], "processed")
        self.assertEqual(result["output_bytes"], len(TIFF))
        self.assertEqual(len(result["output_sha256"]), 64)
        self.assertTrue(self.log.exists())
        self.assertIn("-PmapProjection=EPSG:32631", result["command"])

    @patch("darkfleet.sar_execute.shutil.which", return_value="/usr/bin/gpt")
    @patch("darkfleet.sar_execute.subprocess.run")
    def test_nonzero_exit_preserves_log_and_removes_partial_output(self, run, which):
        def execute(command, **kwargs):
            self.output.write_bytes(b"partial")
            return type("Completed", (), {"stdout": "", "stderr": "bad graph", "returncode": 2})()
        run.side_effect = execute
        with self.assertRaisesRegex(RuntimeError, "exit code 2"):
            run_sentinel1_snap_graph(
                self.graph, self.manifest, self.output, self.log,
                map_projection="EPSG:32631",
            )
        self.assertTrue(self.log.exists())
        self.assertFalse(self.output.exists())
        self.assertIn("bad graph", self.log.read_text(encoding="utf-8"))

    @patch("darkfleet.sar_execute.shutil.which", return_value="/usr/bin/gpt")
    @patch("darkfleet.sar_execute.subprocess.run")
    def test_zero_exit_without_tiff_is_not_success(self, run, which):
        run.return_value = type("Completed", (), {"stdout": "", "stderr": "", "returncode": 0})()
        with self.assertRaisesRegex(RuntimeError, "valid non-empty TIFF"):
            run_sentinel1_snap_graph(
                self.graph, self.manifest, self.output, self.log,
                map_projection="EPSG:32631",
            )
        self.assertTrue(self.log.exists())

    @patch("darkfleet.sar_execute.shutil.which", return_value=None)
    def test_missing_gpt_fails_before_running(self, which):
        with self.assertRaises(FileNotFoundError):
            run_sentinel1_snap_graph(
                self.graph, self.manifest, self.output, self.log,
                map_projection="EPSG:32631",
            )

    def test_refuses_overwrite_and_invalid_timeout(self):
        self.output.write_bytes(TIFF)
        with self.assertRaises(FileExistsError):
            run_sentinel1_snap_graph(
                self.graph, self.manifest, self.output, self.log,
                map_projection="EPSG:32631",
            )
        self.output.unlink()
        with self.assertRaises(ValueError):
            run_sentinel1_snap_graph(
                self.graph, self.manifest, self.output, self.log,
                map_projection="EPSG:32631", timeout_seconds=0,
            )


if __name__ == "__main__":
    unittest.main()
