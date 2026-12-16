"""Tests for the Open Waters AIS adapter; all fixtures are synthetic."""
import unittest

from darkfleet.ais_open_waters import event_to_observation, validate_bbox


class OpenWatersAdapterTests(unittest.TestCase):
    def position_event(self, **overrides):
        event = {
            "type": "event", "id": "evt-1", "time": "2026-12-16T00:00:00Z",
            "source": "kystverket", "station": "station-1", "mmsi": 257090090,
            "msg_type": "PositionReport", "lat": 59.8, "lon": 10.7,
            "synthesized": False,
            "message": {"Sog": 10.5, "Cog": 180, "TrueHeading": 181,
                        "ImoNumber": 1234567, "Name": "TEST VESSEL"},
        }
        event.update(overrides)
        return event

    def test_valid_position_report_preserves_provenance(self):
        row = event_to_observation(self.position_event(), received_at="2026-12-16T00:00:02Z")
        self.assertEqual(row["mmsi"], "257090090")
        self.assertEqual(row["latitude"], 59.8)
        self.assertEqual(row["source_id"], "open_waters:kystverket/station-1")
        self.assertEqual(row["source_record_id"], "evt-1:2026-12-16T00:00:00Z")
        self.assertTrue(row["direct_reception"])
        self.assertFalse(row["synthesized"])
        self.assertEqual(row["received_at"], "2026-12-16T00:00:02Z")

    def test_rejects_synthesized_snapshot_even_when_it_has_coordinates(self):
        self.assertIsNone(event_to_observation(self.position_event(synthesized=True)))\n        self.assertIsNone(event_to_observation(self.position_event(synthesized=None)))

    def test_rejects_static_message_with_cached_position(self):
        self.assertIsNone(event_to_observation(
            self.position_event(msg_type="ShipStaticData")
        ))

    def test_rejects_non_event_and_invalid_mmsi(self):
        self.assertIsNone(event_to_observation(self.position_event(type="welcome")))
        self.assertIsNone(event_to_observation(self.position_event(mmsi=123)))

    def test_rejects_invalid_coordinates_and_missing_timestamp(self):
        self.assertIsNone(event_to_observation(self.position_event(lat=float("nan"))))
        self.assertIsNone(event_to_observation(self.position_event(time=None)))

    def test_anonymous_bbox_limits(self):
        self.assertAlmostEqual(validate_bbox([0, 0, 10, 10]), 100)
        with self.assertRaises(ValueError):
            validate_bbox([0, 0, 10, 10.1])
        with self.assertRaises(ValueError):
            validate_bbox([0, 0, 0, 1])


if __name__ == "__main__":
    unittest.main()
