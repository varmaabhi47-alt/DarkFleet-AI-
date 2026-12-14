"""Synthetic tests for conservative relationship graph construction."""
import unittest
from darkfleet.identity_graph import build_relationship_graph


class IdentityGraphTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"vessel_imo":"1234567","relationship_type":"owner",
             "party":{"name":"Example Maritime Ltd","identifier_type":"LEI","identifier":"549300TEST00000000001"},
             "observed_at":"2026-01-01T00:00:00Z","source_id":"registry_a",
             "source_url":"https://example.invalid/a","source_record_id":"A1"},
            {"vessel_imo":"1234567","relationship_type":"operator",
             "party":{"name":"Example Operator","identifier_type":"company_number","identifier":"REG-123"},
             "observed_at":"2026-01-02T00:00:00Z","source_id":"registry_b",
             "source_url":"https://example.invalid/b","source_record_id":"B2"},
        ]

    def test_stable_identifiers_create_company_nodes_and_edges(self):
        graph = build_relationship_graph(self.rows)
        self.assertEqual(graph["summary"]["node_count"], 3)
        self.assertEqual(graph["summary"]["edge_count"], 2)
        self.assertEqual({e["relationship_type"] for e in graph["edges"]},
                         {"owner", "operator"})
        self.assertTrue(all(e["source_url"].startswith("https://") for e in graph["edges"]))

    def test_name_only_parties_are_not_merged_into_company_nodes(self):
        row = dict(self.rows[0], party={"name":"Same Name Ltd"})
        graph = build_relationship_graph([row])
        self.assertEqual(graph["nodes"][0]["node_type"], "vessel")
        self.assertEqual(len(graph["unresolved_name_only_parties"]), 1)
        self.assertEqual(graph["summary"]["edge_count"], 1)
        self.assertTrue(graph["edges"][0]["human_review_required"])

    def test_invalid_imo_and_missing_provenance_are_rejected(self):
        bad = dict(self.rows[0], vessel_imo="1234568")
        missing = dict(self.rows[1], source_url="")
        graph = build_relationship_graph([bad, missing])
        self.assertEqual(len(graph["rejected_observations"]), 2)
        self.assertEqual(graph["summary"]["edge_count"], 0)

    def test_name_only_same_company_is_not_auto_linked(self):
        rows = [
            dict(self.rows[0], party={"name":"Shared Name Ltd"}),
            dict(self.rows[1], party={"name":"Shared Name Ltd"}),
        ]
        graph = build_relationship_graph(rows)
        self.assertEqual(len(graph["unresolved_name_only_parties"]), 2)
        self.assertNotEqual(graph["edges"][0]["to_node"], graph["edges"][1]["to_node"])
        self.assertEqual(graph["summary"]["node_count"], 1)

    def test_invalid_timestamp_is_rejected(self):
        row = dict(self.rows[0], observed_at="2026-01-01T00:00:00")
        graph = build_relationship_graph([row])
        self.assertEqual(graph["rejected_observations"][0]["reason"],
                         "invalid_timezone_aware_observed_at")


if __name__ == "__main__":
    unittest.main()
