import json
import tempfile
import unittest
from pathlib import Path

from darkfleet.reports.builder import build_report


class ReportBuilderScreeningTests(unittest.TestCase):
    def test_identityless_events_are_not_reported_as_vessel_candidates(self):
        report = build_report(
            gfw={"status": "success", "records": [
                {"record_type": "loitering", "id": "event-1",
                 "start": "2026-12-01T00:00:00Z",
                 "source_url": "https://gfw.example/events/event-1",
                 "vessel": None, "position": {"lat": None, "lon": None}}
            ]},
            gee={"status": "skipped_disabled", "verifications": []},
            sanctions_files=[],
            output=Path(tempfile.gettempdir()) / "darkfleet-test-report.json",
        )
        self.assertEqual(report["flagged_vessels"], [])
        self.assertEqual(len(report["unresolved_events"]), 1)
        self.assertEqual(report["unresolved_events"][0]["screening_status"],
                         "not_screened_no_matchable_identity")
        self.assertEqual(report["screening_summary"]["vessel_candidates_screened"], 0)

    def test_nested_gfw_vessel_identity_is_screened(self):
        report = build_report(
            gfw={"status": "success", "records": [
                {"record_type": "encounter", "id": "event-2",
                 "start": "2026-12-01T00:00:00Z",
                 "source_url": "https://gfw.example/events/event-2",
                 "vessel": {"name": "OCEAN EXAMPLE", "ssvid": "123456789",
                            "flag": "PAN", "id": "gfw-vessel-1"},
                 "position": {"lat": "12.5", "lon": "44.2"}}
            ]},
            gee={"status": "skipped_disabled", "verifications": []},
            sanctions_files=[],
            output=Path(tempfile.gettempdir()) / "darkfleet-test-report-2.json",
        )
        self.assertEqual(len(report["flagged_vessels"]), 1)
        candidate = report["flagged_vessels"][0]
        self.assertEqual(candidate["mmsi"], "123456789")
        self.assertEqual(candidate["gfw_vessel_id"], "gfw-vessel-1")
        self.assertEqual(candidate["latitude"], 12.5)
        self.assertEqual(candidate["longitude"], 44.2)
        self.assertEqual(candidate["screening_status"],
                         "screened_no_match_in_supplied_sources")

    def test_invalid_coordinates_are_not_published_as_positions(self):
        report = build_report(
            gfw={"status": "success", "records": [
                {"record_type": "ais_gap", "id": "event-3",
                 "source_url": "https://gfw.example/events/event-3",
                 "vessel": {"name": "SEA EXAMPLE", "ssvid": "123456789"},
                 "position": {"lat": "125.2", "lon": "44.2"}}
            ]},
            gee={"status": "skipped_disabled", "verifications": []},
            sanctions_files=[],
            output=Path(tempfile.gettempdir()) / "darkfleet-test-report-3.json",
        )
        candidate = report["flagged_vessels"][0]
        self.assertIsNone(candidate["latitude"])
        self.assertIsNone(candidate["longitude"])


if __name__ == "__main__":
    unittest.main()
