import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from darkfleet.sanctions.cli import main


class SarVesselIntelCliTests(unittest.TestCase):
    @patch("darkfleet.sanctions.cli.associate_cfar_candidates_with_ais")
    def test_cli_passes_scene_time_and_distance_windows(self, associate):
        associate.return_value={"candidate_count":2,"associations":[
            {"nearby_ais_reports":[{"mmsi":"123456789"}]},
            {"nearby_ais_reports":[]}]}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); output=io.StringIO()
            with contextlib.redirect_stdout(output):
                code=main(["associate-sar-candidates-ais","--predictions",str(root/"candidates.geojson"),
                    "--ais-file",str(root/"ais.jsonl"),"--scene-acquired-at","2026-01-01T00:00:00Z",
                    "--max-distance-m","500","--time-tolerance-minutes","10","--output",str(root/"report.json")])
        self.assertEqual(code,0)
        self.assertIn("2 SAR candidates",output.getvalue())
        self.assertIn("1 have nearby reports",output.getvalue())
        associate.assert_called_once_with(root/"candidates.geojson",root/"ais.jsonl",root/"report.json",
            scene_acquired_at="2026-01-01T00:00:00Z",max_distance_m=500.0,time_tolerance_minutes=10.0)

    @patch("darkfleet.sanctions.cli.extract_sentinel1_acquisition_time")
    @patch("darkfleet.sanctions.cli.associate_cfar_candidates_with_ais")
    def test_cli_can_read_scene_time_from_manifest(self, associate, extract_time):
        extract_time.return_value="2026-01-01T00:00:00Z"
        associate.return_value={"candidate_count":0,"associations":[]}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); output=io.StringIO()
            with contextlib.redirect_stdout(output):
                code=main(["associate-sar-candidates-ais","--predictions",str(root/"candidates.geojson"),
                    "--ais-file",str(root/"ais.jsonl"),"--manifest",str(root/"manifest.safe"),
                    "--output",str(root/"report.json")])
        self.assertEqual(code,0)
        extract_time.assert_called_once_with(root/"manifest.safe")
        self.assertEqual(associate.call_args.kwargs["scene_acquired_at"],"2026-01-01T00:00:00Z")


if __name__=="__main__": unittest.main()
