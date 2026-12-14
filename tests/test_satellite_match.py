"""Tests for AIS-to-Sentinel-1 scene footprint/time joins."""
import unittest

from darkfleet.satellite_match import match_ais_to_sentinel1_scenes, point_in_geojson_geometry


class SatelliteMatchTests(unittest.TestCase):
    def setUp(self):
        self.geometry = {
            "type": "Polygon",
            "coordinates": [[[70, 8], [75, 8], [75, 13], [70, 13], [70, 8]]],
        }
        self.ais = [{
            "mmsi": "123456789",
            "timestamp": "2026-01-10T05:05:00Z",
            "latitude": 10.0,
            "longitude": 72.0,
            "source_id": "ais_fixture",
            "source_url": "https://example.invalid/ais",
        }]
        self.scene = {
            "id": "S1_TEST",
            "collection": "sentinel-1-grd",
            "geometry": self.geometry,
            "properties": {"datetime": "2026-01-10T05:00:00Z"},
            "assets": {"product": {"href": "https://example.invalid/product"}},
        }

    def test_point_inside_and_outside_polygon(self):
        self.assertTrue(point_in_geojson_geometry(72, 10, self.geometry))
        self.assertFalse(point_in_geojson_geometry(80, 10, self.geometry))

    def test_excludes_point_inside_polygon_hole(self):
        geometry = {
            "type": "Polygon",
            "coordinates": [
                [[70, 8], [75, 8], [75, 13], [70, 13], [70, 8]],
                [[71, 9], [73, 9], [73, 11], [71, 11], [71, 9]],
            ],
        }
        self.assertFalse(point_in_geojson_geometry(72, 10, geometry))
        self.assertTrue(point_in_geojson_geometry(74, 12, geometry))

    def test_matches_only_when_space_and_time_overlap(self):
        result = match_ais_to_sentinel1_scenes(self.ais, [self.scene], time_tolerance_minutes=10)
        self.assertEqual(result["candidate_overlap_count"], 1)
        match = result["candidate_overlaps"][0]
        self.assertEqual(match["scene_id"], "S1_TEST")
        self.assertTrue(match["not_a_satellite_detection"])
        self.assertEqual(match["ais_source_id"], "ais_fixture")

    def test_excludes_outside_time_and_outside_footprint(self):
        late = dict(self.ais[0], timestamp="2026-01-10T08:00:00Z")
        distant = dict(self.ais[0], longitude=90.0)
        result = match_ais_to_sentinel1_scenes([late, distant], [self.scene])
        self.assertEqual(result["candidate_overlap_count"], 0)

    def test_supports_dateline_crossing_polygon(self):
        geometry = {
            "type": "Polygon",
            "coordinates": [[[179, -2], [-179, -2], [-179, 2], [179, 2], [179, -2]]],
        }
        self.assertTrue(point_in_geojson_geometry(179.5, 0, geometry))
        self.assertTrue(point_in_geojson_geometry(-179.5, 0, geometry))
        self.assertFalse(point_in_geojson_geometry(0, 0, geometry))

    def test_rejects_non_sentinel_collection_and_invalid_mmsi(self):
        other_scene = dict(self.scene, collection="sentinel-2-l2a")
        bad_ais = dict(self.ais[0], mmsi="123")
        result = match_ais_to_sentinel1_scenes(self.ais, [other_scene])
        self.assertEqual(result["catalogue_scenes_rejected"], 1)
        result = match_ais_to_sentinel1_scenes([bad_ais], [self.scene])
        self.assertEqual(result["ais_observations_rejected"], 1)
        self.assertEqual(result["candidate_overlap_count"], 0)

    def test_rejects_bad_scene_metadata_and_invalid_tolerance(self):
        bad_scene = {"id": "bad", "geometry": self.geometry, "properties": {}}
        result = match_ais_to_sentinel1_scenes(self.ais, [bad_scene])
        self.assertEqual(result["catalogue_scenes_rejected"], 1)
        for invalid in (-1, float("nan"), float("inf")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                match_ais_to_sentinel1_scenes(self.ais, [self.scene], time_tolerance_minutes=invalid)


if __name__ == "__main__":
    unittest.main()
