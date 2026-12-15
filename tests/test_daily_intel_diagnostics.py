import unittest
from scripts.daily_intel import (compact_source_diagnostics, summarize_gfw_regions,
                                 select_dashboard_gfw_records, compact_report_for_dashboard)

class DailyIntelDiagnosticsTests(unittest.TestCase):
    def test_gfw_region_summary_keeps_stats_but_drops_grid_rows(self):
        regions = {
            "Test region": {
                "event_stats": {
                    "status": "success", "record_count": 1,
                    "data": {"numEvents": 12, "numVessels": 4,
                             "timeseries": [{"date": "2026-12-01", "value": 12}],
                             "raw_large_field": [{"x": "large"}]},
                    "records": [{"raw": "omit"}],
                },
                "fourwings_extra": {
                    "ais_presence": {"status": "success", "record_count": 9000,
                                     "records": [{"grid": "omit"}]},
                },
            }
        }
        result = summarize_gfw_regions(regions)
        stats = result["Test region"]["event_stats"]
        self.assertEqual(stats["data"]["numEvents"], 12)
        self.assertEqual(stats["data"]["numVessels"], 4)
        self.assertNotIn("records", stats)
        self.assertNotIn("raw_large_field", stats["data"])
        self.assertNotIn("records", result["Test region"]["fourwings_extra"]["ais_presence"])

    def test_dashboard_gfw_record_selection_caps_sar_and_excludes_aggregate_layers(self):
        from scripts.daily_intel import select_dashboard_gfw_records
        rows = [{"record_type": "ais_gap", "id": "event-1"}]
        rows.extend({"record_type": "sar_unmatched_grid_cell",
                     "detections": i, "id": f"sar-{i}"} for i in range(600))
        rows.extend([
            {"record_type": "gfw_4wings_grid_cell", "id": "grid"},
            {"record_type": "gfw_ais_presence_vessel", "id": "presence"},
        ])
        selected, total_events, total_sar = select_dashboard_gfw_records(
            rows, event_limit=1, sar_limit=500)
        self.assertEqual(total_events, 1)
        self.assertEqual(total_sar, 600)
        self.assertEqual(len(selected), 501)
        self.assertEqual(selected[0]["record_type"], "ais_gap")
        self.assertEqual(selected[1]["detections"], 599)
        self.assertEqual(selected[-1]["detections"], 100)
        self.assertNotIn("gfw_4wings_grid_cell", {x["record_type"] for x in selected})
        self.assertNotIn("gfw_ais_presence_vessel", {x["record_type"] for x in selected})

    def test_compact_report_bounds_unresolved_and_related_event_arrays(self):
        report = {
            "events": [{"id": "full"}],
            "unresolved_events": [{"id": str(i), "start": f"2026-12-{i+1:02d}"} for i in range(5)],
            "flagged_vessels": [{"related_events": [
                {"event_id": str(i), "event_start": f"2026-12-{i+1:02d}"} for i in range(10)
            ]}],
        }
        compact = compact_report_for_dashboard(
            report, [{"id": "sample"}], unresolved_limit=2, related_limit=3)
        self.assertEqual(compact["events"], [{"id": "sample"}])
        self.assertEqual(compact["unresolved_events_total"], 5)
        self.assertEqual(len(compact["unresolved_events"]), 2)
        self.assertEqual(compact["flagged_vessels"][0]["related_events_total"], 10)
        self.assertEqual(len(compact["flagged_vessels"][0]["related_events"]), 3)
        self.assertEqual(compact["dashboard_limits"]["related_event_evidence_shown"], 3)

    def test_compact_report_limits_flagged_vessels_and_sanctions_payloads(self):
        from scripts.daily_intel import compact_report_for_dashboard
        report = {
            "events": [],
            "unresolved_events": [],
            "flagged_vessels": [
                {"triage_score": i, "confidence_score": 0.5,
                 "sanctions_matches": [{
                     "match_tier": "review", "confidence_score": 0.7,
                     "matched_fields": ["name"],
                     "sanctions_record": {"record_type": "vessel", "source_id": "x",
                         "jurisdiction": "US", "source_url": "https://example.test",
                         "raw_source_record": {"huge": "remove"}},
                     "raw_authority_fields": {
                         "uid": "1", "programs": ["P1"],
                         "aliases": [{"last_name": "Alias", "type": "aka"}],
                         "identifiers": [{"type": "MMSI", "number": "123456789"}],
                         "unused_large_field": "remove"},
                     "evidence_links": ["https://example.test"],
                     "human_review_required": True,
                 }]}
                for i in range(10)
            ],
        }
        compact = compact_report_for_dashboard(
            report, [], unresolved_limit=2, related_limit=2,
            flagged_limit=3, sanctions_match_limit=1)
        self.assertEqual(compact["flagged_vessels_total"], 10)
        self.assertEqual(compact["flagged_vessels_shown"], 3)
        match = compact["flagged_vessels"][0]["sanctions_matches"][0]
        self.assertNotIn("raw_source_record", match["sanctions_record"])
        self.assertNotIn("unused_large_field", match["raw_authority_fields"])
        self.assertEqual(match["raw_authority_fields"]["identifiers"][0]["number"], "123456789")

    def test_compact_diagnostics_exclude_raw_records(self):
        source = {
            "status": "partial",
            "record_count": 1200,
            "records": [{"vessel": {"name": "must-not-be-logged"}}],
            "pages": [{"event_type": "ais_gap", "page": 2, "returned": 500,
                       "truncated": True, "next_offset": 1000}],
            "fourwings_extra": {
                "sentinel2_unmatched": {
                    "status": "error", "record_count": 0,
                    "error": {"message": "upstream failed", "http_status": 422},
                    "records": [{"private": "raw payload"}],
                }
            },
        }
        result = compact_source_diagnostics(source)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["record_count"], 1200)
        self.assertNotIn("records", result)
        self.assertNotIn("must-not-be-logged", str(result))
        self.assertEqual(result["pages"][0]["next_offset"], 1000)
        nested = result["fourwings_extra"]["sentinel2_unmatched"]
        self.assertEqual(nested["error"]["http_status"], 422)
        self.assertNotIn("records", nested)

if __name__ == "__main__":
    unittest.main()
