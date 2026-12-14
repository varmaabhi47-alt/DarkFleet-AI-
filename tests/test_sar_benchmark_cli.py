"""CLI test for the multi-scene SAR benchmark."""
import json
import tempfile
import unittest
from pathlib import Path

from darkfleet.sanctions.cli import main


class SarBenchmarkCliTests(unittest.TestCase):
    def test_benchmark_command_writes_aggregate_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = {
                "detector": "CA-CFAR", "input_band": 1,
                "false_alarm_probability_parameter": 1e-6,
                "guard_cells": 2, "reference_cells": 8,
            }
            scenes = []
            for scene_id, lon in (("SCENE-A", 10.0), ("SCENE-B", 20.0)):
                pred, ann = root/f"{scene_id}-p.geojson", root/f"{scene_id}-a.geojson"
                pred.write_text(json.dumps({
                    "type":"FeatureCollection",
                    "features":[{"type":"Feature","geometry":{"type":"Point","coordinates":[lon,0]},"properties":{}}],
                    "darkfleet_metadata":{**config,"scene_id":scene_id},
                }), encoding="utf-8")
                ann.write_text(json.dumps({
                    "type":"FeatureCollection",
                    "features":[{"type":"Feature","geometry":{"type":"Point","coordinates":[lon,0]},"properties":{"class":"vessel"}}],
                    "darkfleet_metadata":{"scene_id":scene_id},
                }), encoding="utf-8")
                scenes.append({
                    "scene_id":scene_id,"split":"test",
                    "predictions":pred.name,"annotations":ann.name,
                    "annotation_source":"synthetic fixture","annotation_license":"CC0",
                })
            manifest = root/"manifest.json"
            output = root/"benchmark.json"
            manifest.write_text(json.dumps({"dataset":"fixture","dataset_version":"1","scenes":scenes}), encoding="utf-8")
            code = main(["benchmark-sentinel1-cfar","--manifest",str(manifest),"--output",str(output)])
            report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(report["scene_count"], 2)
        self.assertEqual(report["micro_averaged"]["f1"], 1.0)


if __name__ == "__main__":
    unittest.main()
