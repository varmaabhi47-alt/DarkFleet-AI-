"""Tests for persistent AIS SQLite track storage."""
import tempfile
import unittest
from pathlib import Path

from darkfleet.track_store import (
    get_track_store_summary,
    query_ais_track,
    store_ais_observations,
)


class TrackStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Path(self.temp_dir.name) / "nested" / "tracks.sqlite3"
        self.row = {
            "mmsi": "123456789",
            "timestamp": "2026-01-01T00:00:00+00:00",
            "latitude": 10.0,
            "longitude": 20.0,
            "source_id": "test_feed",
            "source_url": "https://example.invalid/ais",
            "source_record_id": "A-1",
            "raw": {"message_type": 1},
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_creates_database_and_persists_across_calls(self):
        result = store_ais_observations(self.database, [self.row])
        self.assertEqual(result["inserted_count"], 1)
        self.assertEqual(query_ais_track(self.database, "123456789")[0]["raw"]["message_type"], 1)
        self.assertEqual(get_track_store_summary(self.database)["vessel_count"], 1)

    def test_repeat_delivery_is_counted_without_duplicate_row(self):
        first = store_ais_observations(self.database, [self.row])
        second = store_ais_observations(self.database, [dict(self.row)])
        self.assertEqual(first["inserted_count"], 1)
        self.assertEqual(second["duplicate_delivery_count"], 1)
        track = query_ais_track(self.database, "123456789")
        self.assertEqual(len(track), 1)
        self.assertEqual(track[0]["store_metadata"]["seen_count"], 2)
        self.assertEqual(get_track_store_summary(self.database)["repeat_delivery_count"], 1)

    def test_distinct_source_record_is_preserved(self):
        other = dict(self.row, source_record_id="A-2")
        result = store_ais_observations(self.database, [self.row, other])
        self.assertEqual(result["inserted_count"], 2)
        self.assertEqual(len(query_ais_track(self.database, "123456789")), 2)

    def test_same_instant_with_different_timezone_offset_is_deduplicated(self):
        offset_row = dict(self.row, timestamp="2026-01-01T01:00:00+01:00")
        result = store_ais_observations(self.database, [self.row, offset_row])
        self.assertEqual(result["inserted_count"], 1)
        self.assertEqual(result["duplicate_delivery_count"], 1)
        self.assertEqual(len(query_ais_track(self.database, "123456789")), 1)

    def test_same_instant_with_different_timezone_offset_is_deduplicated(self):
        offset_row = dict(self.row, timestamp="2026-01-01T01:00:00+01:00")
        result = store_ais_observations(self.database, [self.row, offset_row])
        self.assertEqual(result["inserted_count"], 1)
        self.assertEqual(result["duplicate_delivery_count"], 1)
        self.assertEqual(len(query_ais_track(self.database, "123456789")), 1)

    def test_rejects_invalid_observation(self):
        with self.assertRaises(ValueError):
            store_ais_observations(self.database, [dict(self.row, latitude=91)])

    def test_rejects_malformed_source_url(self):
        with self.assertRaises(ValueError):
            store_ais_observations(self.database, [dict(self.row, source_url="https://bad host")])

    def test_query_validates_mmsi_and_limit(self):
        with self.assertRaises(ValueError):
            query_ais_track(self.database, "123")
        with self.assertRaises(ValueError):
            query_ais_track(self.database, "123456789", limit=0)

    def test_empty_store_summary(self):
        self.assertEqual(
            get_track_store_summary(self.database),
            {"observation_count": 0, "vessel_count": 0, "repeat_delivery_count": 0},
        )


if __name__ == "__main__":
    unittest.main()
