"""Tests for evidence-based vessel investigation reports."""
import unittest

from darkfleet.investigation import build_vessel_investigation


class VesselInvestigationTests(unittest.TestCase):
    def setUp(self):
        self.track = [{
            "mmsi": "123456789",
            "timestamp": "2026-01-01T00:00:00+00:00",
            "latitude": 10.0,
            "longitude": 20.0,
            "vessel_name": "BLUE HORIZON",
            "source_id": "ais_fixture",
            "source_url": "https://example.invalid/ais",
        }]

    def test_exact_mmsi_match_is_reported_with_provenance(self):
        record = {
            "record_type": "sanctions_designation",
            "source_id": "ofac_sdn",
            "jurisdiction": "US",
            "source_url": "https://example.invalid/ofac",
            "retrieved_at": "2026-01-02T00:00:00Z",
            "subject": {"name": "Blue Horizon", "authority_subject_type": "Vessel", "mmsi": "123456789"},
            "designation": {"reference": "X1"},
        }
        result = build_vessel_investigation("123456789", self.track, [record])
        matches = result["sanctions_screening"]["exact_identifier_matches"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["match_type"], "exact_mmsi")
        self.assertEqual(matches[0]["source_id"], "ofac_sdn")
        self.assertTrue(result["human_review_required"])

    def test_name_only_match_is_candidate_not_sanctions_match(self):
        record = {
            "source_id": "uk_sanctions_list",
            "jurisdiction": "GB",
            "source_url": "https://example.invalid/uk",
            "subject": {"name": "Blue Horizon", "authority_subject_type": "Ship", "mmsi": None},
        }
        result = build_vessel_investigation("123456789", self.track, [record])
        self.assertEqual(result["sanctions_screening"]["exact_match_count"], 0)
        candidate = result["sanctions_screening"]["name_only_review_candidates"][0]
        self.assertTrue(candidate["not_a_sanctions_match"])
        self.assertEqual(candidate["confidence"], "low")

    def test_non_vessel_subject_is_not_name_matched(self):
        record = {
            "source_id": "un_sc",
            "jurisdiction": "UN",
            "source_url": "https://example.invalid/un",
            "subject": {"name": "Blue Horizon", "authority_subject_type": "Entity"},
        }
        result = build_vessel_investigation("123456789", self.track, [record])
        self.assertEqual(result["sanctions_screening"]["name_candidate_count"], 0)

    def test_empty_track_and_sanctions_are_explicit(self):
        result = build_vessel_investigation("123456789", [])
        self.assertIsNone(result["track"]["latest_reported_position"])
        self.assertEqual(result["track"]["observation_count"], 0)
        self.assertEqual(result["sanctions_screening"]["exact_match_count"], 0)

    def test_identity_history_is_attached_only_for_valid_requested_imo(self):
        identity_rows = [
            {"imo": "1234567", "name": "Old Name", "observed_at": "2026-01-01T00:00:00Z",
             "source_id": "registry_a", "source_url": "https://example.invalid/a"},
            {"imo": "1234567", "name": "New Name", "observed_at": "2026-02-01T00:00:00Z",
             "source_id": "registry_b", "source_url": "https://example.invalid/b"},
        ]
        result = build_vessel_investigation(
            "123456789", self.track, imo="1234567", identity_observations=identity_rows
        )
        self.assertEqual(result["vessel_query"]["imo"], "1234567")
        self.assertEqual(result["identity_history"]["summary"]["reported_changes_requiring_review"], 1)
        self.assertTrue(result["human_review_required"])

    def test_invalid_requested_imo_rejected(self):
        with self.assertRaises(ValueError):
            build_vessel_investigation("123456789", self.track, imo="1234568")

    def test_ais_track_anomalies_are_included(self):
        second = dict(self.track[0], timestamp="2026-01-01T12:00:00Z", latitude=11.0)
        result = build_vessel_investigation("123456789", self.track + [second])
        self.assertGreater(result["ais_track_screening"]["summary"]["anomaly_count"], 0)

    def test_invalid_mmsi_rejected(self):
        with self.assertRaises(ValueError):
            build_vessel_investigation("123", self.track)


if __name__ == "__main__":
    unittest.main()
