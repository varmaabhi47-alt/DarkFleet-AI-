"""Tests for multi-scene SAR benchmark aggregation."""
import json
import tempfile
import unittest
from pathlib import Path

from darkfleet.sar_benchmark import evaluate_sar_benchmark


CONFIG = {
    "detector": "CA-CFAR",
    "input_band": 1,
    "false_alarm_probability_parameter": 1e-6,
    "guard_cells": 2,
    "reference_cells": 8,
}


def write_geojson(path, points, *, labels=False, scene_id=None):
    features = []
    for lon, lat in points:
        features.append({
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": {"class": "vessel"} if labels else {},
        })
    doc = {"type": "FeatureCollection", "features": features}
    if not labels:
        doc["darkfleet_metadata"] = {**CONFIG, "scene_id": scene_id}
    elif scene_id:
        doc["darkfleet_metadata"] = {"scene_id": scene_id}
    path.write_text(json.dumps(doc), encoding="utf-8")


class SarBenchmarkTests(unittest.TestCase):
    def make_manifest(self, root, *, split="test", changed_config=False):
        entries = []
        for i in (1, 2):
            pred, ann = root / f"p{i}.geojson", root / f"a{i}.geojson"
            write_geojson(pred, [[float(i), 0]], scene_id=f"S{i}")
            if changed_config and i == 2:
                doc = json.loads(pred.read_text())
                doc["darkfleet_metadata"]["guard_cells"] = 3
                pred.write_text(json.dumps(doc))
            write_geojson(ann, [[float(i), 0]], labels=True, scene_id=f"S{i}")
            entries.append({
                "scene_id": f"S{i}", "split": split,
                "predictions": pred.name, "annotations": ann.name,
                "annotation_source": "synthetic fixture", "annotation_license": "CC0",
            })
        manifest = root / "manifest.json"
        manifest.write_text(json.dumps({"dataset":"synthetic","dataset_version":"1","scenes":entries}))
        return manifest

    def test_aggregates_multiple_scenes_and_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = self.make_manifest(Path(tmp))
            result = evaluate_sar_benchmark(manifest)
        self.assertEqual(result["scene_count"], 2)
        self.assertEqual(result["micro_averaged"]["true_positive_matches"], 2)
        self.assertEqual(result["micro_averaged"]["f1"], 1.0)
        self.assertEqual(result["macro_averaged"]["f1"], 1.0)
        self.assertEqual(result["provenance"]["scene_ids"], ["S1", "S2"])

    def test_rejects_wrong_split_duplicate_scene_and_mixed_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, "expected 'test'"):
                evaluate_sar_benchmark(self.make_manifest(root, split="train"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self.make_manifest(root)
            doc = json.loads(manifest.read_text())
            doc["scenes"][1]["scene_id"] = doc["scenes"][0]["scene_id"]
            manifest.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "duplicate scene_id"):
                evaluate_sar_benchmark(manifest)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(ValueError, "settings differ"):
                evaluate_sar_benchmark(self.make_manifest(root, changed_config=True))

    def test_requires_prediction_detector_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = self.make_manifest(root)
            doc = json.loads((root / "p1.geojson").read_text())
            doc["darkfleet_metadata"] = {"scene_id":"S1"}
            (root / "p1.geojson").write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError, "missing detector configuration"):
                evaluate_sar_benchmark(manifest)


if __name__ == "__main__":
    unittest.main()
