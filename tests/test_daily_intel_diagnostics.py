import unittest
from scripts.daily_intel import compact_source_diagnostics, summarize_gfw_regions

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
        selected, total_sar = select_dashboard_gfw_records(rows, sar_limit=500)
        self.assertEqual(total_sar, 600)
        self.assertEqual(len(selected), 501)
        self.assertEqual(selected[0]["record_type"], "ais_gap")
        self.assertEqual(selected[1]["detections"], 599)
        self.assertEqual(selected[-1]["detections"], 100)
        self.assertNotIn("gfw_4wings_grid_cell", {x["record_type"] for x in selected})
        self.assertNotIn("gfw_ais_presence_vessel", {x["record_type"] for x in selected})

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
