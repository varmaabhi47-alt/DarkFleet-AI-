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

    def test_retrieval_timestamp_refresh_is_not_a_designation_change(self):
        previous = {
            **SANCTION,
            "retrieved_at": "2026-12-15T00:00:00Z",
            "source_metadata": {"retrieved_at": "2026-12-15T00:00:00Z"},
        }
        current = {
            **SANCTION,
            "retrieved_at": "2026-12-16T00:00:00Z",
            "source_metadata": {"retrieved_at": "2026-12-16T00:00:00Z"},
        }
        result = compare_designation_snapshots([previous], [current])
        self.assertEqual(result["added_count"], 0)
        self.assertEqual(result["changed_count"], 0)
        self.assertEqual(result["removed_count"], 0)

    def test_authority_record_change_still_triggers_designation_diff(self):
        previous = {**SANCTION, "retrieved_at": "2026-12-15T00:00:00Z"}
        current = {
            **SANCTION,
            "retrieved_at": "2026-12-16T00:00:00Z",
            "designation": {"reference": "R-1", "programs": "TEST", "remarks": "material amendment"},
        }
        result = compare_designation_snapshots([previous], [current])
        self.assertEqual(result["changed_count"], 1)
        self.assertEqual(result["human_review_required"], True)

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
        self.assertTrue(any(a["alert_type"] == "multi_signal_correlation" for a in alerts))

    def test_owner_name_screen_is_separate_from_vessel_designation(self):
        entity = {**SANCTION, "subject": {"name": "ACME SHIPPING LTD", "authority_subject_type": "Entity"}}
        result = build_vessel_dossiers(
            identity_observations=[{"imo": "9074729", "owner": "Acme Shipping Ltd",
                "observed_at": "2026-12-16T00:00:00Z", "source_id": "registry",
                "source_url": "https://example.org/registry"}],
            sanctions_records=[entity],
        )
        dossier = result["dossiers"][0]
        self.assertEqual(dossier["sanctions_screening"]["status"], "no_match_in_supplied_snapshot")
        self.assertEqual(len(dossier["associated_party_sanctions_screening"]), 1)
        self.assertTrue(dossier["associated_party_sanctions_screening"][0]["not_a_direct_vessel_designation"])
        self.assertTrue(dossier["owner_operator_company_graph"]["edges"])

    def test_unassigned_satellite_candidate_is_not_merged_to_vessel(self):
        result = build_vessel_dossiers(
            track_observations=[{"mmsi": "123456789", "timestamp": "2026-12-16T00:00:00Z",
                "latitude": 1, "longitude": 2, "source_id": "ais", "source_url": "https://example.org"}],
            satellite_detections=[{"candidate_id": "sar-1", "latitude": 1, "longitude": 2}],
        )
        self.assertEqual(result["dossier_count"], 1)
        self.assertTrue(any(a["alert_type"] == "unassigned_satellite_candidate" for a in result["alerts"]))
        self.assertEqual(result["unresolved_evidence"][0]["source_kind"], "satellite_candidate")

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


    def test_related_party_fuzzy_name_is_review_only_and_not_direct_vessel_match(self):
        from darkfleet.event_intelligence import _screen_related_parties
        entity = {
            "source_id": "test_authority", "source_url": "https://example.org/list",
            "jurisdiction": "XX", "retrieved_at": "2026-12-16T00:00:00Z",
            "subject": {"name": "ACME MARITIME HOLDINGS LIMITED",
                        "authority_subject_type": "Entity", "aliases": ["ACME MARITIME"]},
            "designation": {"reference": "ENTITY-1"},
        }
        observed = [{"imo": "9074729", "owner": "ACME MARITIME HOLDING LIMITED",
                     "observed_at": "2026-12-16T00:00:00Z", "source_id": "registry",
                     "source_url": "https://example.org/registry"}]
        matches = _screen_related_parties(observed, [entity])
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["match_type"], "fuzzy_name_review_candidate")
        self.assertTrue(matches[0]["not_a_direct_vessel_designation"])
        self.assertTrue(matches[0]["human_review_required"])

    def test_related_party_short_name_does_not_fuzzy_match(self):
        from darkfleet.event_intelligence import _screen_related_parties
        entity = {"source_id": "authority", "subject": {
            "name": "ABC LTD", "authority_subject_type": "Entity"}}
        observed = [{"owner": "ABD LTD"}]
        self.assertEqual(_screen_related_parties(observed, [entity]), [])

    def test_same_mmsi_linked_to_multiple_valid_imos_is_flagged_not_merged(self):
        result = build_vessel_dossiers(track_observations=[
            {"imo": "9074729", "mmsi": "123456789", "timestamp": "2026-12-15T00:00:00Z",
             "source_id": "ais_a", "source_url": "https://example.org/a"},
            {"imo": "1234567", "mmsi": "123456789", "timestamp": "2026-12-16T00:00:00Z",
             "source_id": "ais_b", "source_url": "https://example.org/b"},
        ])
        self.assertEqual(result["dossier_count"], 2)
        self.assertEqual(len(result["mmsi_identity_conflicts"]), 1)
        conflict = result["mmsi_identity_conflicts"][0]
        self.assertEqual(conflict["conflicting_imos"], ["1234567", "9074729"])
        self.assertTrue(all(d["identity_conflicts"] for d in result["dossiers"]))
        self.assertTrue(all(any(a["alert_type"] == "mmsi_multiple_imo_identity_conflict"
                                for a in d["explainable_alerts"]) for d in result["dossiers"]))


if __name__ == "__main__":
    unittest.main()
