import json
import tempfile
import unittest
from pathlib import Path

import rasterio
from rasterio.transform import from_origin

from darkfleet.ossdd_georeference import georeference_ossdd_predictions


class OssddGeoreferenceTests(unittest.TestCase):
    def make_inputs(self, root, *, crs="EPSG:4326"):
        raster_dir = root / "Chip_VV"
        raster_dir.mkdir()
        raster = raster_dir / "chip.tif"
        with rasterio.open(raster, "w", driver="GTiff", width=100, height=100,
                           count=1, dtype="float32", crs=crs,
                           transform=from_origin(70, 20, 0.01, 0.01)) as dst:
            dst.write(__import__("numpy").zeros((100, 100), dtype="float32"), 1)
        report = {
            "info": {"split": "val", "not_georeferenced": True, "polarization": "VV",
                     "checkpoint": "best.pt"},
            "predictions": [{"image_id": 1, "file_name": "Chip_VV/chip.tif",
                             "bbox": [10, 20, 30, 40], "score": 0.9}],
        }
        pred = root / "predictions.json"
        pred.write_text(json.dumps(report), encoding="utf-8")
        return pred

    def test_uses_geotiff_transform_for_wgs84_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pred = self.make_inputs(root)
            result = georeference_ossdd_predictions(root, pred, root / "out.geojson")
        self.assertEqual(result["darkfleet_metadata"]["coordinate_reference_system"], "EPSG:4326")
        coords = result["features"][0]["geometry"]["coordinates"]
        self.assertAlmostEqual(coords[0], 70.255, places=5)
        self.assertAlmostEqual(coords[1], 19.595, places=5)
        self.assertTrue(result["features"][0]["properties"]["human_review_required"])

    def test_fails_closed_when_raster_has_no_crs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pred = self.make_inputs(root, crs=None)
            with self.assertRaisesRegex(ValueError, "no CRS"):
                georeference_ossdd_predictions(root, pred, root / "out.geojson")

    def test_rejects_training_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pred = self.make_inputs(root)
            doc = json.loads(pred.read_text())
            doc["info"]["split"] = "train"
            pred.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "validation or test"):
                georeference_ossdd_predictions(root, pred, root / "out.geojson")


if __name__ == "__main__":
    unittest.main()
