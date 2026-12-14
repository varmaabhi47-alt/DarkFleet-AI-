"""CLI integration test for Sentinel-1 and AIS comparison."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from darkfleet.sanctions.cli import main


class Sentinel1AISCLITests(unittest.TestCase):
    def test_comparison_command_writes_candidate_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            ais_file = root / "ais.jsonl"
            catalogue_file = root / "catalogue.json"
            output = root / "nested" / "overlaps.json"
            ais = {
                "mmsi": "123456789", "timestamp": "2026-01-10T05:05:00Z",
                "latitude": 10.0, "longitude": 72.0,
                "source_id": "fixture", "source_url": "https://example.invalid/ais",
            }
            scene = {
                "id": "S1_TEST", "collection": "sentinel-1-grd",
                "geometry": {"type": "Polygon", "coordinates": [[[70, 8], [75, 8], [75, 13], [70, 13], [70, 8]]]},
                "properties": {"datetime": "2026-01-10T05:00:00Z"},
                "assets": {"product": {"href": "https://example.invalid/product"}},
            }
            ais_file.write_text(json.dumps(ais) + "\n", encoding="utf-8")
            catalogue_file.write_text(json.dumps({"items": [scene]}), encoding="utf-8")

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main([
                    "compare-sentinel1-ais",
                    "--ais-file", str(ais_file),
                    "--catalogue-file", str(catalogue_file),
                    "--time-tolerance-minutes", "10",
                    "--output", str(output),
                ]), 0)

            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["candidate_overlap_count"], 1)
            self.assertTrue(report["candidate_overlaps"][0]["not_a_satellite_detection"])


if __name__ == "__main__":
    unittest.main()
