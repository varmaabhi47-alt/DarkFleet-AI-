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
