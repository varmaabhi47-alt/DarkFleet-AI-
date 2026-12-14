"""Synthetic-only tests for vessel history and relationship provenance."""
import unittest
from darkfleet.identity_history import build_vessel_history

class VesselHistoryTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"imo":"1234567","observed_at":"2026-01-01T10:00:00Z",
             "source_id":"registry_a","source_url":"https://example.invalid/a",
             "source_record_id":"A-1","name":"SYNTHETIC ONE","flag":"Flag A",
             "owner":"Example Holdings A","operator":"Example Operator A"},
            {"imo":"1234567","observed_at":"2026-02-01T10:00:00Z",
             "source_id":"registry_b","source_url":"https://example.invalid/b",
             "source_record_id":"B-1","name":"SYNTHETIC TWO","flag":"Flag B",
             "owner":"Example Holdings B","operator":"Example Operator A"},
        ]

    def test_changes_keep_both_sources_and_no_inferred_effective_date(self):
        vessel = build_vessel_history(self.rows)["vessels"][0]
        self.assertEqual(vessel["observation_count"], 2)
        self.assertEqual({e["field"] for e in vessel["history_events"]},
                         {"name","flag","owner"})
        owner = next(e for e in vessel["history_events"] if e["field"] == "owner")
        self.assertEqual(owner["previous_source_id"], "registry_a")
        self.assertEqual(owner["source_id"], "registry_b")
        self.assertIsNone(owner["effective_date"])
        self.assertTrue(owner["human_review_required"])

    def test_invalid_imo_is_rejected(self):
        result = build_vessel_history([dict(self.rows[0], imo="1234568")])
        self.assertEqual(result["vessels"], [])
        self.assertEqual(result["rejected_observations"][0]["reason"],
                         "missing_or_invalid_imo")

    def test_missing_field_is_not_treated_as_deletion(self):
        second = {"imo":"1234567","observed_at":"2026-02-01T10:00:00Z",
                  "source_id":"registry_b","source_url":"https://example.invalid/b",
                  "flag":"Flag B"}
        result = build_vessel_history([self.rows[0], second])
        self.assertEqual([e["field"] for e in result["vessels"][0]["history_events"]],
                         ["flag"])

    def test_timezone_and_provenance_are_required(self):
        rows = [dict(self.rows[0], observed_at="2026-01-01T10:00:00"),
                dict(self.rows[1], source_url="")]
        result = build_vessel_history(rows)
        self.assertEqual(len(result["rejected_observations"]), 2)
        self.assertEqual(result["summary"]["accepted_observations"], 0)

    def test_input_order_does_not_change_history_order(self):
        result = build_vessel_history(list(reversed(self.rows)))
        observations = result["vessels"][0]["observations"]
        self.assertLess(observations[0]["observed_at"], observations[1]["observed_at"])

if __name__ == "__main__":
    unittest.main()
