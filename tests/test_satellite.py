"""Synthetic tests for Sentinel-1 STAC metadata discovery."""
import json
import unittest
from unittest.mock import patch

from darkfleet.satellite import (
    CDSE_STAC_SEARCH_URL,
    discover_sentinel1_grd,
    validate_bbox,
    validate_datetime_interval,
)


class FakeResponse:
    def __init__(self, document):
        self.body = json.dumps(document).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


class Sentinel1DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.bbox = [72.0, 10.0, 74.0, 12.0]
        self.interval = "2026-01-01T00:00:00Z/2026-01-31T23:59:59Z"
        self.feature = {
            "type": "Feature",
            "id": "S1A_IW_GRDH_1SDV_TEST",
            "collection": "sentinel-1-grd",
            "bbox": [72.0, 10.0, 74.0, 12.0],
            "geometry": {"type": "Polygon", "coordinates": []},
            "properties": {
                "datetime": "2026-01-10T05:00:00Z",
                "platform": "sentinel-1a",
                "sar:instrument_mode": "IW",
                "sar:polarizations": ["VV", "VH"],
                "sat:orbit_state": "ascending",
            },
            "assets": {
                "product": {"href": "https://example.invalid/product", "type": "application/zip",
                            "roles": ["data"], "title": "GRD product"},
            },
            "links": [{"rel": "self", "href": "https://example.invalid/item"}],
        }

    def test_bbox_validation(self):
        self.assertEqual(validate_bbox(self.bbox), self.bbox)
        for bad in ([1, 2, 1, 3], [181, 0, 182, 1], [0, -91, 1, -90], [1, 2]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_bbox(bad)

    def test_datetime_requires_ordered_timezone_aware_interval(self):
        self.assertEqual(validate_datetime_interval(self.interval), self.interval)
        for bad in (
            "2026-01-01/2026-02-01",
            "2026-02-01T00:00:00Z/2026-01-01T00:00:00Z",
            "not-a-date/2026-02-01T00:00:00Z",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_datetime_interval(bad)

    @patch("darkfleet.satellite.urlopen")
    def test_search_returns_metadata_and_explicit_non_detection_status(self, mocked):
        mocked.return_value = FakeResponse({
            "type": "FeatureCollection",
            "features": [self.feature],
            "links": [{"rel": "next", "href": "https://example.invalid/next"}],
        })
        result = discover_sentinel1_grd(self.bbox, self.interval)
        request = mocked.call_args.args[0]
        payload = json.loads(request.data.decode("utf-8"))
        self.assertEqual(request.full_url, CDSE_STAC_SEARCH_URL)
        self.assertEqual(payload["collections"], ["sentinel-1-grd"])
        self.assertEqual(result["returned_count"], 1)
        self.assertEqual(result["items"][0]["properties"]["platform"], "sentinel-1a")
        self.assertEqual(result["items"][0]["assets"]["product"]["href"], "https://example.invalid/product")
        self.assertTrue(result["next_page_available"])
        self.assertEqual(result["status"], "catalogue_metadata_discovered")
        self.assertIn("no vessel was detected", result["notice"])

    @patch("darkfleet.satellite.urlopen")
    def test_rejects_non_feature_collection_response(self, mocked):
        mocked.return_value = FakeResponse({"type": "Feature"})
        with self.assertRaises(ValueError):
            discover_sentinel1_grd(self.bbox, self.interval)

    def test_rejects_invalid_limit_and_unapproved_endpoint(self):
        with self.assertRaises(ValueError):
            discover_sentinel1_grd(self.bbox, self.interval, limit=101)
        with self.assertRaises(ValueError):
            discover_sentinel1_grd(self.bbox, self.interval, endpoint="https://example.invalid/search")


if __name__ == "__main__":
    unittest.main()
