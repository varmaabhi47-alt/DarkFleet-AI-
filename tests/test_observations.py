"""Synthetic tests for structural observation validation."""
import unittest

from darkfleet.observations import validate_observations


class ObservationValidationTests(unittest.TestCase):
    def setUp(self):
        self.valid = {
            "imo": "1234567",
            "observed_at": "2026-01-01T10:00:00Z",
            "source_id": "synthetic_registry",
            "source_url": "https://example.invalid/record/1",
        }

    def test_accepts_valid_source_backed_record(self):
        result = validate_observations([self.valid])
        self.assertEqual(result["summary"]["accepted_count"], 1)
        self.assertEqual(result["accepted_observations"][0]["normalized_imo"], "1234567")

    def test_accepts_graph_field_name_vessel_imo(self):
        row = dict(self.valid)
        row["vessel_imo"] = row.pop("imo")
        result = validate_observations([row])
        self.assertEqual(result["summary"]["accepted_count"], 1)
        self.assertEqual(result["accepted_observations"][0]["normalized_imo"], "1234567")

    def test_rejects_missing_provenance_and_naive_timestamp(self):
        row = dict(self.valid, source_id="", observed_at="2026-01-01T10:00:00")
        result = validate_observations([row])
        reasons = result["rejected_observations"][0]["reasons"]
        self.assertIn("missing_source_id", reasons)
        self.assertIn("invalid_or_missing_timezone_aware_observed_at", reasons)

    def test_rejects_bad_url_and_invalid_imo(self):
        row = dict(self.valid, source_url="file:///tmp/data", imo="1234568")
        result = validate_observations([row])
        reasons = result["rejected_observations"][0]["reasons"]
        self.assertIn("invalid_or_missing_http_source_url", reasons)
        self.assertIn("invalid_imo", reasons)

    def test_rejects_non_object_record(self):
        result = validate_observations([None])
        self.assertEqual(result["rejected_observations"][0]["reasons"], ["record_not_object"])

    def test_never_claims_source_truth(self):
        self.assertIn("does not verify source authenticity",
                      validate_observations([self.valid])["notice"])


if __name__ == "__main__":
    unittest.main()
