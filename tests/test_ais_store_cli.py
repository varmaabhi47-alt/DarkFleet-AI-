"""CLI integration tests for the persistent AIS storage command."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from darkfleet.sanctions.cli import main


class AISStoreCLITests(unittest.TestCase):
    def test_store_command_persists_and_reports_repeat_deliveries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input.jsonl"
            database = root / "tracks.sqlite3"
            report = root / "report.json"
            row = {
                "mmsi": "123456789",
                "timestamp": "2026-01-01T00:00:00Z",
                "received_at": "2026-01-01T00:00:05Z",
                "latitude": 1.0,
                "longitude": 2.0,
                "source_id": "fixture",
                "source_url": "https://example.invalid/ais",
                "source_record_id": "R-1",
            }
            source.write_text(json.dumps(row) + "\n", encoding="utf-8")

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["store-ais-jsonl", "--input", str(source),
                    "--database", str(database), "--output", str(report)]), 0)
            first = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(first["storage"]["inserted_count"], 1)
            self.assertEqual(first["store_summary"]["vessel_count"], 1)

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["store-ais-jsonl", "--input", str(source),
                    "--database", str(database), "--output", str(report)]), 0)
            second = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(second["storage"]["inserted_count"], 0)
            self.assertEqual(second["storage"]["duplicate_delivery_count"], 1)
            self.assertEqual(second["store_summary"]["observation_count"], 1)


if __name__ == "__main__":
    unittest.main()
