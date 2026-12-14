"""Tests for bounded SAR parameter sweeps using synthetic GeoTIFF scenes."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

from darkfleet.sar_parameter_sweep import run_sar_parameter_sweep


class SarParameterSweepTests(unittest.TestCase):
    def make_scene(self, root, name, lon, scene_id):
        raster = root / f"{name}.tif"
        with rasterio.open(
            raster, "w", driver="GTiff", height=80, width=80,
            count=1, dtype="float32", crs="EPSG:4326",
            transform=from_origin(lon-0.004, 0.004, 0.0001, 0.0001),
            nodata=-9999.0,
        ) as ds:
            values = np.ones((80, 80), dtype="float32")
            values[40, 40] = 100.0
            ds.write(values, 1)
        ann = root / f"{name}.geojson"
        ann.write_text(json.dumps({
            "type":"FeatureCollection",
            "features":[{"type":"Feature","geometry":{"type":"Point","coordinates":[lon,0]},"properties":{"class":"vessel"}}],
            "darkfleet_metadata":{"scene_id":scene_id},
        }), encoding="utf-8")
        return raster, ann

    def test_runs_configurations_on_each_scene_and_ranks_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scenes = []
            for name, lon in (("A", 10.0), ("B", 20.0)):
                raster, ann = self.make_scene(root, name, lon, f"SCENE-{name}")
                scenes.append({
                    "scene_id":f"SCENE-{name}","split":"validation",
                    "raster":raster.name,"annotations":ann.name,
                    "annotation_source":"synthetic fixture","annotation_license":"CC0",
                })
            manifest = root/"sweep.json"
            manifest.write_text(json.dumps({
                "dataset":"synthetic","dataset_version":"1","scenes":scenes,
                "parameter_grid":{"pfa":[1e-4,1e-5],"guard_cells":[1],"reference_cells":[4],"band":[1],"min_cluster_pixels":[1]},
            }), encoding="utf-8")
            result = run_sar_parameter_sweep(manifest, root/"out", required_split="validation", max_pixels=10000)
            saved = json.loads((root/"out"/"parameter_sweep.json").read_text(encoding="utf-8"))
            candidate_exists = (root/"out"/"config_01"/"scene_001.geojson").exists()
        self.assertEqual(result["configuration_count"], 2)
        self.assertEqual(result["scene_count"], 2)
        self.assertEqual(saved["best_configuration_by_micro_f1"], result["best_configuration_by_micro_f1"])
        self.assertTrue(candidate_exists)

    def test_rejects_wrong_split_and_excessive_grid(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raster, ann = self.make_scene(root, "A", 10.0, "SCENE-A")
            manifest = root/"sweep.json"
            base = {
                "scenes":[{"scene_id":"SCENE-A","split":"test","raster":raster.name,"annotations":ann.name,"annotation_source":"fixture","annotation_license":"CC0"}],
                "parameter_grid":{"pfa":[1e-4],"guard_cells":[1],"reference_cells":[4],"band":[1],"min_cluster_pixels":[1]},
            }
            manifest.write_text(json.dumps(base), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "not in requested split"):
                run_sar_parameter_sweep(manifest, root/"out", required_split="validation")
            base["parameter_grid"]["pfa"] = [1e-3,1e-4]
            manifest.write_text(json.dumps(base), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "safety limit"):
                run_sar_parameter_sweep(manifest, root/"out2", max_configurations=1)


if __name__ == "__main__":
    unittest.main()
