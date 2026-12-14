"""End-to-end tests for CFAR using a real temporary GeoTIFF."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

from darkfleet.sar_cfar import detect_sentinel1_cfar


class CfarGeoTiffIntegrationTests(unittest.TestCase):
    def test_reads_geotiff_and_emits_georeferenced_geojson(self):
        rng = np.random.default_rng(23)
        image = rng.exponential(scale=1.0, size=(80, 80)).astype("float32")
        image[40, 40] = 100.0
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "synthetic_scene.tif"
            output = root / "candidates.geojson"
            with rasterio.open(
                source, "w", driver="GTiff", height=80, width=80,
                count=1, dtype="float32", crs="EPSG:32631",
                transform=from_origin(500000, 1000000, 10, 10),
                nodata=-9999.0,
            ) as dataset:
                dataset.write(image, 1)
            result = detect_sentinel1_cfar(
                source, output, pfa=1e-4, guard_cells=1,
                reference_cells=4, min_cluster_pixels=1,
            )
            report = json.loads(output.read_text(encoding="utf-8"))
        self.assertGreaterEqual(result["cluster_count"], 1)
        self.assertEqual(report["darkfleet_metadata"]["status"], "experimental_image_candidates_only")
        self.assertEqual(report["features"][0]["geometry"]["type"], "Point")
        longitude, latitude = report["features"][0]["geometry"]["coordinates"]
        self.assertTrue(-180 <= longitude <= 180)
        self.assertTrue(-90 <= latitude <= 90)
        self.assertTrue(report["features"][0]["properties"]["human_review_required"])


if __name__ == "__main__":
    unittest.main()
