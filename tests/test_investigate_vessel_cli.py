"""End-to-end CLI test for MMSI vessel investigation."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from darkfleet.sanctions.cli import main
from darkfleet.track_store import store_ais_observations


class InvestigateVesselCLITests(unittest.TestCase):
    def test_command_combines_stored_track_and_exact_sanctions_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = root / "tracks.sqlite3"
            sanctions = root / "sanctions.jsonl"
            identity = root / "identity.jsonl"
            report = root / "investigation.json"
            track = {
                "mmsi": "123456789",
                "timestamp": "2026-01-01T00:00:00Z",
                "latitude": 1.0,
                "longitude": 2.0,
                "vessel_name": "Test Vessel",
                "source_id": "fixture_ais",
                "source_url": "https://example.invalid/ais",
                "source_record_id": "AIS-1",
            }
            store_ais_observations(database, [track])
            designation = {
                "record_type": "sanctions_designation",
                "source_id": "fixture_sanctions",
                "jurisdiction": "GB",
                "source_url": "https://example.invalid/sanctions",
                "retrieved_at": "2026-01-02T00:00:00Z",
                "subject": {
                    "name": "Test Vessel",
                    "authority_subject_type": "Ship",
                    "mmsi": "123456789",
                },
                "designation": {"reference": "TEST-1"},
            }
            sanctions.write_text(json.dumps(designation) + "\n", encoding="utf-8")
            identity_rows = [
                {"imo": "1234567", "name": "Old Vessel Name", "observed_at": "2026-01-01T00:00:00Z",
                 "source_id": "registry_a", "source_url": "https://example.invalid/a"},
                {"imo": "1234567", "name": "New Vessel Name", "observed_at": "2026-02-01T00:00:00Z",
                 "source_id": "registry_b", "source_url": "https://example.invalid/b"},
            ]
            identity.write_text("".join(json.dumps(row) + "\n" for row in identity_rows), encoding="utf-8")

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main([
                    "investigate-vessel", "--mmsi", "123456789",
                    "--database", str(database), "--sanctions-file", str(sanctions),
                    "--imo", "1234567", "--identity-history-file", str(identity),
                    "--output", str(report),
                ]), 0)

            result = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(result["track"]["observation_count"], 1)
            self.assertEqual(result["sanctions_screening"]["exact_match_count"], 1)
            self.assertEqual(result["sanctions_screening"]["exact_identifier_matches"][0]["source_id"], "fixture_sanctions")
            self.assertEqual(result["identity_history"]["summary"]["reported_changes_requiring_review"], 1)


if __name__ == "__main__":
    unittest.main()
