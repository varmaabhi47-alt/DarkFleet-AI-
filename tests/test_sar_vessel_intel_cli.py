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


if __name__=="__main__": unittest.main()
