"""Integration tests for the vessel dossier workflow runner."""
import gzip
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_vessel_dossiers.py"
SPEC = importlib.util.spec_from_file_location("build_vessel_dossiers", SCRIPT)
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)


class VesselDossierRunnerTests(unittest.TestCase):
    def test_runner_screens_observations_and_writes_dossier_and_snapshot_diff(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sanctions_dir = root / "sanctions"
            sanctions_dir.mkdir()
            record = {
                "record_type": "sanctions_designation",
                "source_id": "ofac_sdn",
                "jurisdiction": "US",
                "source_url": "https://example.org/ofac",
                "retrieved_at": datetime.now(timezone.utc).isoformat(),
                "subject": {"name": "TEST SHIP", "authority_subject_type": "Vessel",
                            "imo": "9074729", "mmsi": "123456789"},
                "designation": {"reference": "SDN-1"},
            }
            (sanctions_dir / "ofac_sdn.jsonl").write_text(
                json.dumps(record) + chr(10), encoding="utf-8")
            ais_path = root / "ais.jsonl"
            ais_path.write_text(json.dumps({
                "mmsi": "123456789", "imo": "9074729",
                "timestamp": "2026-12-16T00:00:00Z", "received_at": "2026-12-16T00:00:01Z",
                "latitude": 1.0, "longitude": 2.0,
                "source_id": "test_ais", "source_url": "https://example.org/ais",
            }) + chr(10), encoding="utf-8")
            snapshot = root / "state" / "snapshot.jsonl"
            outdir = root / "dossiers"
            alerts = root / "alerts.json"
            diff = root / "changes.json"
            old_argv = sys.argv
            try:
                sys.argv = ["build_vessel_dossiers.py",
                    "--sanctions-dir", str(sanctions_dir),
                    "--ais-jsonl", str(ais_path),
                    "--events-jsonl", str(root / "missing-events.jsonl"),
                    "--gfw-intelligence-json", str(root / "missing-gfw.json"),
                    "--satellite-json", str(root / "missing-satellite.json"),
                    "--snapshot", str(snapshot),
                    "--observed-vessels-state", str(root / "state" / "observed.jsonl"),
                    "--output-dir", str(outdir),
                    "--alerts-output", str(alerts),
                    "--diff-output", str(diff)]
                self.assertEqual(RUNNER.main(), 0)
            finally:
                sys.argv = old_argv
            dossier = json.loads((outdir / "IMO_9074729.json").read_text(encoding="utf-8"))
            alert_doc = json.loads(alerts.read_text(encoding="utf-8"))
            diff_doc = json.loads(diff.read_text(encoding="utf-8"))
            self.assertEqual(dossier["sanctions_screening"]["status"], "exact_identifier_candidate")
            self.assertEqual(dossier["sanctions_screening"]["exact_identifier_candidates"][0]["subject_name"], "TEST SHIP")
            self.assertNotIn("sanctions_record", dossier["sanctions_screening"]["exact_identifier_candidates"][0])
            self.assertEqual(alert_doc["observation_screening_count"], 1)
            self.assertEqual(alert_doc["observed_vessel_registry_count"], 1)
            self.assertTrue((root / "state" / "observed.jsonl").exists())
            self.assertEqual(diff_doc["added_count"], 0)
            self.assertEqual(diff_doc["comparison_status"], "baseline_initialized_no_prior_snapshot")
            self.assertEqual(diff_doc["baseline_sources"], ["ofac_sdn"])
            self.assertFalse(diff_doc["truncated"])
            self.assertEqual(alert_doc["designation_change_summary"]["added_count"], 0)
            self.assertNotIn("designation_changes", alert_doc)
            full_diff_path = root / "changes.full.json.gz"
            self.assertTrue(full_diff_path.exists())
            with gzip.open(full_diff_path, "rt", encoding="utf-8") as full_file:
                full_diff = json.load(full_file)
            self.assertEqual(full_diff["added_count"], diff_doc["added_count"])
            self.assertTrue(alert_doc["baseline_initialized"])
            self.assertNotIn("exact_identifier_candidates", alert_doc["observation_screenings"][0])
            self.assertIn("explainable_alerts", dossier)
            self.assertNotIn("track", dossier)
            self.assertTrue(snapshot.exists())

            # Change an existing designation while no new AIS positions arrive.
            record["designation"] = {"reference": "SDN-1", "remarks": "Updated designation"}
            (sanctions_dir / "ofac_sdn.jsonl").write_text(
                json.dumps(record) + chr(10), encoding="utf-8")
            ais_path.write_text("", encoding="utf-8")
            try:
                sys.argv = ["build_vessel_dossiers.py",
                    "--sanctions-dir", str(sanctions_dir),
                    "--ais-jsonl", str(ais_path),
                    "--events-jsonl", str(root / "missing-events.jsonl"),
                    "--gfw-intelligence-json", str(root / "missing-gfw.json"),
                    "--satellite-json", str(root / "missing-satellite.json"),
                    "--snapshot", str(snapshot),
                    "--observed-vessels-state", str(root / "state" / "observed.jsonl"),
                    "--output-dir", str(outdir),
                    "--alerts-output", str(alerts),
                    "--diff-output", str(diff)]
                self.assertEqual(RUNNER.main(), 0)
            finally:
                sys.argv = old_argv
            second_alerts = json.loads(alerts.read_text(encoding="utf-8"))
            second_diff = json.loads(diff.read_text(encoding="utf-8"))
            self.assertEqual(second_diff["changed_count"], 1)
            self.assertTrue(second_alerts["designation_change_triggered_rescreen"])
            self.assertEqual(second_alerts["observation_screenings"][0]["trigger"],
                             "designation_snapshot_changed")

    def test_compact_dossier_keeps_alert_evidence_sources(self):
        dossier = {
            "vessel_key": "IMO:9074729",
            "identity": {"imo": "9074729", "name": "TEST SHIP"},
            "sanctions_screening": {
                "exact_identifier_candidates": [{"source_id": "ofac_sdn", "source_url": "https://example.org/ofac", "subject": {"name": "TEST SHIP"}}],
                "review_candidates": [],
            },
            "associated_party_sanctions_screening": [{
                "relationship_type": "operator", "reported_party_name": "TEST OPERATOR",
                "sanctions_source_url": "https://example.org/associated-party",
            }],
            "explainable_alerts": [
                {"alert_type": "direct_vessel_sanctions_candidate", "severity": "high_review", "evidence_count": 1, "human_review_required": True},
                {"alert_type": "associated_party_sanctions_candidate", "severity": "review", "evidence_count": 1, "human_review_required": True},
            ],
        }
        compacted = RUNNER._compact_dossier(dossier)
        alerts = {x["alert_type"]: x for x in compacted["explainable_alerts"]}
        direct = alerts["direct_vessel_sanctions_candidate"]
        associated = alerts["associated_party_sanctions_candidate"]
        self.assertEqual(direct["evidence_count"], 1)
        self.assertEqual(direct["evidence_sources"], ["https://example.org/ofac"])
        self.assertEqual(associated["evidence_count"], 1)
        self.assertEqual(associated["evidence_sources"], ["https://example.org/associated-party"])
    def test_missing_sanctions_does_not_overwrite_previous_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            snapshot = root / "state" / "snapshot.jsonl"
            snapshot.parent.mkdir()
            original = '{"source_id":"old","subject":{"name":"old"}}' + chr(10)
            snapshot.write_text(original, encoding="utf-8")
            old_argv = sys.argv
            try:
                sys.argv = ["build_vessel_dossiers.py",
                    "--sanctions-dir", str(root / "empty"),
                    "--events-jsonl", str(root / "missing-events.jsonl"),
                    "--gfw-intelligence-json", str(root / "missing-gfw.json"),
                    "--satellite-json", str(root / "missing-satellite.json"),
                    "--snapshot", str(snapshot),
                    "--observed-vessels-state", str(root / "state" / "observed.jsonl"),
                    "--output-dir", str(root / "dossiers"),
                    "--alerts-output", str(root / "alerts.json"),
                    "--diff-output", str(root / "changes.json")]
                self.assertEqual(RUNNER.main(), 0)
            finally:
                sys.argv = old_argv
            self.assertEqual(snapshot.read_text(encoding="utf-8"), original)
            status = json.loads((root / "changes.json").read_text(encoding="utf-8"))
            self.assertEqual(status["comparison_status"], "unavailable_no_fresh_sanctions_sources")


if __name__ == "__main__":
    unittest.main()
