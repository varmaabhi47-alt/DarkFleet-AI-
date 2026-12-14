"""Synthetic tests for decoded AIS normalization and screening."""
import unittest

from darkfleet.ais import normalize_ais_observations, detect_ais_track_anomalies


class AISNormalizationTests(unittest.TestCase):
    def setUp(self):
        self.base = {
            "mmsi": "123456789", "timestamp": "2026-01-01T00:00:00Z",
            "received_at": "2026-01-01T00:00:10Z",
            "latitude": 0.0, "longitude": 0.0,
            "sog": 12.5, "cog": 90,
            "source_id": "synthetic_feed",
            "source_url": "https://example.invalid/ais/1",
            "source_record_id": "SYN-1",
        }

    def test_normalizes_decoded_position_and_latency(self):
        result = normalize_ais_observations([self.base])
        self.assertEqual(result["summary"]["accepted_count"], 1)
        row = result["observations"][0]
        self.assertEqual(row["mmsi"], "123456789")
        self.assertEqual(row["latency_seconds"], 10)
        self.assertEqual(row["sog_knots"], 12.5)
        self.assertIn("raw", row)

    def test_retains_only_valid_imo_identifiers(self):
        valid = normalize_ais_observations([dict(self.base, imo="1234567")])["observations"][0]
        invalid = normalize_ais_observations([dict(self.base, imo="7654321")])["observations"][0]
        self.assertEqual(valid["imo"], "1234567")
        self.assertEqual(valid["imo_status"], "valid")
        self.assertIsNone(invalid["imo"])
        self.assertEqual(invalid["imo_status"], "invalid_or_bad_check_digit")

    def test_rejects_invalid_mmsi_coordinates_and_timestamp(self):
        row = dict(self.base, mmsi="123", latitude=91, timestamp="2026-01-01T00:00:00")
        result = normalize_ais_observations([row])
        reasons = result["rejected_observations"][0]["reasons"]
        self.assertIn("invalid_mmsi", reasons)
        self.assertIn("invalid_latitude", reasons)
        self.assertIn("invalid_or_missing_timezone_aware_timestamp", reasons)

    def test_rejects_missing_provenance(self):
        row = dict(self.base, source_id="", source_url="file:///tmp/ais")
        result = normalize_ais_observations([row])
        reasons = result["rejected_observations"][0]["reasons"]
        self.assertIn("missing_source_id", reasons)
        self.assertIn("missing_or_invalid_source_url", reasons)

    def test_rejects_malformed_http_url(self):
        row = dict(self.base, source_url="https:///missing-host")
        result = normalize_ais_observations([row])
        self.assertIn("missing_or_invalid_source_url", result["rejected_observations"][0]["reasons"])

    def test_rejects_malformed_url_authority_without_crashing(self):
        for bad_url in ("https://[broken", "https://example.com:bad"):
            result = normalize_ais_observations([dict(self.base, source_url=bad_url)])
            self.assertIn("missing_or_invalid_source_url", result["rejected_observations"][0]["reasons"])

    def test_flags_clock_skew_without_clamping_latency(self):
        row = dict(self.base, received_at="2025-12-31T23:59:00Z")
        result = normalize_ais_observations([row])
        normalized = result["observations"][0]
        self.assertEqual(normalized["latency_seconds"], -60)
        self.assertEqual(normalized["latency_status"], "clock_skew_or_future_position_timestamp")
        self.assertEqual(result["summary"]["clock_skew_count"], 1)

    def test_marks_exact_duplicate_reports_but_retains_them(self):
        result = normalize_ais_observations([self.base, dict(self.base)])
        self.assertEqual(result["summary"]["accepted_count"], 2)
        self.assertEqual(result["summary"]["duplicate_count"], 1)
        self.assertFalse(result["observations"][0]["duplicate_observation"])
        self.assertTrue(result["observations"][1]["duplicate_observation"])

    def test_rejects_invalid_received_timestamp_when_supplied(self):
        row = dict(self.base, received_at="not-a-time")
        result = normalize_ais_observations([row])
        self.assertIn("invalid_received_at_timestamp", result["rejected_observations"][0]["reasons"])

    def test_accepts_valid_longitude_boundaries(self):
        row = dict(self.base, latitude=90, longitude=180)
        self.assertEqual(normalize_ais_observations([row])["summary"]["accepted_count"], 1)


class AISTrackTests(unittest.TestCase):
    def row(self, timestamp, latitude, longitude):
        return {
            "mmsi": "123456789", "timestamp": timestamp,
            "latitude": latitude, "longitude": longitude,
            "source_id": "synthetic", "source_url": "https://example.invalid/ais",
        }

    def test_flags_reporting_gap(self):
        result = detect_ais_track_anomalies([
            self.row("2026-01-01T00:00:00Z", 0, 0),
            self.row("2026-01-01T08:00:00Z", 0, 0.1),
        ])
        self.assertEqual(result["summary"]["reporting_gaps"], 1)

    def test_flags_implausible_position_transition(self):
        result = detect_ais_track_anomalies([
            self.row("2026-01-01T00:00:00Z", 0, 0),
            self.row("2026-01-01T01:00:00Z", 0, 20),
        ])
        self.assertEqual(result["summary"]["implausible_transitions"], 1)

    def test_no_flag_for_plausible_transition(self):
        result = detect_ais_track_anomalies([
            self.row("2026-01-01T00:00:00Z", 0, 0),
            self.row("2026-01-01T01:00:00Z", 0, 0.1),
        ])
        self.assertEqual(result["summary"]["anomaly_count"], 0)

    def test_invalid_thresholds_fail_closed(self):
        with self.assertRaises(ValueError):
            detect_ais_track_anomalies([], gap_hours=0)


if __name__ == "__main__":
    unittest.main()
