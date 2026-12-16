"""Tests for mobile-sized dashboard report compaction."""
import unittest

from scripts.compact_dashboard_report import compact_report


class CompactDashboardReportTests(unittest.TestCase):
    def test_compacts_raw_sanctions_and_event_payloads_but_keeps_ui_fields(self):
        report = {
            "schema_version": "1.1",
            "pipeline_status": {"overall": "partial"},
            "flagged_vessels_total": 100,
            "flagged_vessels": [{
                "name": "SEA WISE", "imo": None, "mmsi": "511100774",
                "flag": "PLW", "event_type": "loitering", "triage_score": 90,
                "triage_components": [{"signal": "example", "points": 5}],
                "evidence_links": ["https://gfw.example/events"],
                "related_events_total": 1, "sanctions_matches_total": 1,
                "brief_status": "fallback_no_api_key",
                "confidence_score": 1, "match_tier": "exact",
                "source_url": "https://gfw.example/events",
                "sanctions_matches": [{
                    "match_tier": "exact", "confidence_score": 1,
                    "matched_fields": ["mmsi"],
                    "sanctions_record": {
                        "source_id": "ofac_sdn", "jurisdiction": "US",
                        "source_url": "https://ofac.example/list",
                        "subject": {"name": "SEA WISE", "authority_subject_type": "Vessel",
                                    "mmsi": "511100774", "aliases": ["A", "B"]},
                        "designation": {"programs": ["IRAN-EO13902"], "reference": "56639",
                                        "remarks": "linked", "extra_large_blob": "x" * 1000},
                    },
                    "raw_authority_fields": {"large": "x" * 5000},
                }],
                "gfw_registry_link": {"status": "no_exact_registry_match",
                                      "match_basis": [], "large_raw": "x" * 1000},
                "gfw_ais_presence": {"status": "unique_exact_identifier_candidate",
                                     "mmsi": "511100774", "coordinate_semantics": "regional"},
                "related_events": [{"raw": "x" * 5000}],
                "compliance_brief": "x" * 1000,
            }],
            "events": [{
                "id": "event-1", "record_type": "ais_gap", "start": "2026-12-09T00:00:00Z",
                "query_region": "Strait of Hormuz", "source_url": "https://gfw.example/events",
                "position": {"lat": 24.9, "lon": 56.8},
                "vessel": {"name": "SEA WISE", "ssvid": "511100774", "flag": "PLW",
                           "raw": "x" * 2000},
                "gap": {"durationHours": 12, "distanceKm": "100", "intentionalDisabling": True,
                        "offPosition": {"lat": 24.1, "lon": 56.2, "raw": "x" * 1000},
                        "onPosition": {"lat": 25.1, "lon": 57.2}, "raw": "x" * 2000},
                "regions": {"mpa": ["MPA-1"], "eez": ["EEZ-1"], "large": "x" * 3000},
                "boundingBox": [1, 2, 3, 4],
                "distances": {"startDistanceFromShoreKm": 782, "endDistanceFromPortKm": 23,
                              "large": "x" * 3000},
            }],
            "unresolved_events": [{"raw": "x" * 10000}],
            "unresolved_events_total": 1,
        }
        compact = compact_report(report)
        vessel = compact["flagged_vessels"][0]
        match = vessel["sanctions_matches"][0]
        event = compact["events"][0]

        self.assertEqual(vessel["name"], "SEA WISE")
        self.assertEqual(vessel["sanctions_matches"][0]["match_tier"], "exact")
        self.assertEqual(match["sanctions_record"]["subject"]["name"], "SEA WISE")
        self.assertNotIn("aliases", match["sanctions_record"]["subject"])
        self.assertNotIn("raw_authority_fields", match)
        self.assertNotIn("related_events", vessel)
        self.assertNotIn("compliance_brief", vessel)
        self.assertNotIn("triage_components", vessel)
        self.assertNotIn("evidence_links", vessel)
        self.assertNotIn("related_events_total", vessel)
        self.assertNotIn("brief_status", vessel)
        self.assertNotIn("evidence_links", match)
        self.assertEqual(vessel["gfw_ais_presence"]["mmsi"], "511100774")
        self.assertEqual(event["position"], {"lat": 24.9, "lon": 56.8})
        self.assertEqual(event["gap"]["durationHours"], 12)
        self.assertEqual(event["gap"]["offPosition"], {"lat": 24.1, "lon": 56.2})
        self.assertEqual(event["gap"]["onPosition"], {"lat": 25.1, "lon": 57.2})
        self.assertEqual(event["regions"]["mpa"], ["MPA-1"])
        self.assertEqual(event["boundingBox"], [1, 2, 3, 4])
        self.assertEqual(event["distances"]["startDistanceFromShoreKm"], 782)
        self.assertNotIn("large", event["regions"])
        self.assertNotIn("large", event["distances"])
        self.assertNotIn("unresolved_events", compact)
        self.assertEqual(compact["unresolved_events_total"], 1)
        self.assertLess(len(str(compact)), len(str(report)))


if __name__ == "__main__":
    unittest.main()
