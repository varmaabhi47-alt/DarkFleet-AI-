"""CLI integration test for the bounded SAR parameter sweep."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

from darkfleet.sanctions.cli import main


class SarParameterSweepCliTests(unittest.TestCase):
    def test_cli_runs_validation_sweep_and_writes_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raster = root/"scene.tif"
            with rasterio.open(
                raster,"w",driver="GTiff",height=80,width=80,count=1,
                dtype="float32",crs="EPSG:4326",
                transform=from_origin(9.996,0.004,0.0001,0.0001),
                nodata=-9999.0,
            ) as ds:
                values=np.ones((80,80),dtype="float32")
                values[40,40]=100.0
                ds.write(values,1)
            annotation=root/"labels.geojson"
            annotation.write_text(json.dumps({
                "type":"FeatureCollection",
                "features":[{"type":"Feature","geometry":{"type":"Point","coordinates":[10,0]},"properties":{"class":"vessel"}}],
            }),encoding="utf-8")
            manifest=root/"sweep.json"
            manifest.write_text(json.dumps({
                "scenes":[{"scene_id":"SYNTHETIC","split":"validation","raster":"scene.tif","annotations":"labels.geojson","annotation_source":"fixture","annotation_license":"CC0"}],
                "parameter_grid":{"pfa":[1e-4],"guard_cells":[1],"reference_cells":[4],"band":[1],"min_cluster_pixels":[1]},
            }),encoding="utf-8")
            output_dir=root/"sweep_output"
            code=main(["sweep-sentinel1-cfar","--manifest",str(manifest),"--output-dir",str(output_dir)])
            report=json.loads((output_dir/"parameter_sweep.json").read_text(encoding="utf-8"))
        self.assertEqual(code,0)
        self.assertEqual(report["configuration_count"],1)
        self.assertEqual(report["scene_count"],1)
        self.assertEqual(report["split"],"validation")


if __name__ == "__main__":
    unittest.main()
