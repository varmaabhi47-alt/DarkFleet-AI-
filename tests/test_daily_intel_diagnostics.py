import unittest
from scripts.daily_intel import compact_source_diagnostics

class DailyIntelDiagnosticsTests(unittest.TestCase):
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
