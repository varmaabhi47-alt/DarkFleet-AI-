"""Synthetic contract tests for the optional Pelyr OPEN-AIS adapter."""
import unittest

from darkfleet.ais_pelyr import build_subscription, frame_to_observation, source_directory, validate_bbox_km2


class PelyrAdapterTests(unittest.TestCase):
    def welcome(self, **overrides):
        limits = {"mmsi_per_account": 500, "bbox_area_km2_per_account": 0}
        limits.update(overrides)
        return {"type": "welcome", "key": {"scope": "collector"}, "limits": limits,
                "sources": [
                    {"id": "0", "license": "NOASSERTION", "source": "", "attribution": ""},
                    {"id": "1", "license": "LicenseRef-Pelyr-2.0", "source": "Pelyr",
                     "attribution": "Pelyr data"},
                    {"id": "100", "license": "CC-BY-4.0", "source": "Fintraffic",
                     "attribution": "Fintraffic CC BY 4.0"},
                ]}

    def frame(self, **overrides):
        frame = {"type": "position", "id": "frame-1", "license": "100",
                 "data": {"mmsi": 230123456, "msg_type": 1, "lat": 60.16, "lon": 24.93,
                          "rx_ts": "2026-12-16T06:00:00Z",
                          "ingest_ts": "2026-12-16T06:00:00.500Z",
                          "sog": 12.3, "cog": 45.6, "heading": 47,
                          "shipname": "TEST VESSEL", "imo": 1234567,
                          "callsign": "CALL1", "shiptype": 70, "dedupe_key": "abc123"}}
        frame.update(overrides)
        return frame

    def test_area_calculation_and_antimeridian(self):
        self.assertGreater(validate_bbox_km2([0, 0, 10, 10]), 1_000_000)
        self.assertGreater(validate_bbox_km2([170, -10, -170, 10]), 0)
        with self.assertRaises(ValueError):
            validate_bbox_km2([0, 10, 0, 0])
        with self.assertRaises(ValueError):
            validate_bbox_km2([5, 0, 5, 1])

    def test_global_subscription_requires_explicit_unlimited_area(self):
        self.assertNotIn("bbox", build_subscription(self.welcome()))
        with self.assertRaises(ValueError):
            build_subscription(self.welcome(bbox_area_km2_per_account=3_500_000))

    def test_bounded_subscription_checks_area_cap(self):
        sub = build_subscription(self.welcome(bbox_area_km2_per_account=3_500_000),
                                  bbox=[0, 0, 1, 1])
        self.assertEqual(sub["bbox"][0]["west"], 0.0)
        with self.assertRaises(ValueError):
            build_subscription(self.welcome(bbox_area_km2_per_account=1000), bbox=[0, 0, 1, 1])

    def test_mmsi_watchlist_checks_account_cap(self):
        sub = build_subscription(self.welcome(mmsi_per_account=2), mmsi=["230123456", "230123457"])
        self.assertEqual(sub["mmsi"], [230123456, 230123457])
        with self.assertRaises(ValueError):
            build_subscription(self.welcome(mmsi_per_account=1), mmsi=["230123456", "230123457"])

    def test_position_keeps_license_and_source_timestamp(self):
        sources = source_directory(self.welcome())
        row = frame_to_observation(self.frame(), sources=sources)
        self.assertEqual(row["mmsi"], "230123456")
        self.assertEqual(row["timestamp"], "2026-12-16T06:00:00+00:00")
        self.assertEqual(row["source_id"], "pelyr:100")
        self.assertEqual(row["provider_license"], "CC-BY-4.0")
        self.assertEqual(row["source_record_id"], "pelyr:100:abc123")
        self.assertIsNone(row["direct_reception"])
        self.assertIsNone(row["synthesized"])

    def test_pelyr_license_is_marked_nonredistributable(self):
        row = frame_to_observation(self.frame(license="1"), sources=source_directory(self.welcome()))
        self.assertEqual(row["redistribution_status"], "restricted_do_not_redistribute")

    def test_unknown_or_unasserted_license_is_rejected(self):
        sources = source_directory(self.welcome())
        self.assertIsNone(frame_to_observation(self.frame(license="999"), sources=sources))
        self.assertIsNone(frame_to_observation(self.frame(license="0"), sources=sources))

    def test_invalid_position_or_timestamp_is_rejected(self):
        sources = source_directory(self.welcome())
        data = dict(self.frame()["data"], lat=91)
        self.assertIsNone(frame_to_observation(self.frame(data=data), sources=sources))
        data = dict(self.frame()["data"], rx_ts="not-a-time")
        self.assertIsNone(frame_to_observation(self.frame(data=data), sources=sources))


if __name__ == "__main__":
    unittest.main()
