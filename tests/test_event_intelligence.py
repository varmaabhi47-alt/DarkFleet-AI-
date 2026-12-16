"""Tests for automated vessel screening, alerts and dossier assembly."""
import unittest
from darkfleet.event_intelligence import (
    screen_observed_vessel, compare_designation_snapshots,
    build_explainable_alerts, build_vessel_dossiers,
)

SANCTION = {
    "record_type": "sanctions_designation", "source_id": "test_authority",
    "jurisdiction": "XX", "source_url": "https://example.org/list",
    "retrieved_at": "2026-12-16T00:00:00Z",
    "subject": {"name": "TEST SHIP", "authority_subject_type": "Ship",
               "imo": "9074729", "mmsi": "123456789"},
    "designation": {"reference": "R-1", "programs": "TEST"},
}

class EventIntelligenceTests(unittest.TestCase):
    def test_screen_new_observation_exact_identifier(self):
        result = screen_observed_vessel({"imo": "9074729", "mmsi": "123456789"}, [SANCTION])
        self.assertEqual(result["trigger"], "vessel_observed")
        self.assertEqual(result["screening_status"], "exact_identifier_candidate")
        self.assertEqual(result["exact_identifier_candidates"][0]["match_tier"], "exact")

    def test_designation_snapshot_detects_add_change_remove(self):
        changed = {**SANCTION, "designation": {"reference": "R-1", "programs": "UPDATED"}}
        added = {**SANCTION, "designation": {"reference": "R-2"}}
        result = compare_designation_snapshots([SANCTION], [changed, added])
        self.assertEqual(result["added_count"], 1)
        self.assertEqual(result["changed_count"], 1)
        self.assertEqual(result["removed_count"], 0)

    def test_alerts_keep_gfw_event_and_ais_gap_context(self):
        track = [
            {"mmsi": "123456789", "timestamp": "2026-12-01T00:00:00Z", "latitude": 1, "longitude": 1, "source_id": "x", "source_url": "https://example.org"},
            {"mmsi": "123456789", "timestamp": "2026-12-02T00:00:00Z", "latitude": 1.1, "longitude": 1.1, "source_id": "x", "source_url": "https://example.org"},
        ]
        events = [{"record_type": "dark_rendezvous", "id": "e1", "mmsi": "123456789", "source_url": "https://example.org"}]
        alerts = build_explainable_alerts(track=track, maritime_events=events)
        self.assertTrue(any(a["alert_type"] == "ais_reporting_gap" for a in alerts))
        self.assertTrue(any(a["alert_type"] == "dark_rendezvous" for a in alerts))
        self.assertTrue(all(a["human_review_required"] for a in alerts))

    def test_dossier_does_not_merge_name_only_evidence(self):
        result = build_vessel_dossiers(
            track_observations=[{"mmsi": "123456789", "timestamp": "2026-12-16T00:00:00Z",
                "latitude": 1, "longitude": 2, "source_id": "ais", "source_url": "https://example.org"}],
            maritime_events=[{"record_type": "encounter", "name": "SAME NAME", "source_url": "https://example.org"}],
            sanctions_records=[SANCTION],
        )
        self.assertEqual(result["dossier_count"], 1)
        self.assertEqual(result["dossiers"][0]["sanctions_screening"]["status"], "exact_identifier_candidate")
        self.assertEqual(len(result["unresolved_evidence"]), 1)

if __name__ == "__main__":
    unittest.main()
