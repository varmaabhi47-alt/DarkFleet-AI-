"""Tests for scene-level SAR candidate evaluation."""
import json
import tempfile
import unittest
from pathlib import Path

from darkfleet.sar_evaluation import evaluate_sar_candidates


def geojson(points, *, scene_id=None, labels=False):
    features = []
    for lon, lat in points:
        properties = {"class": "vessel"} if labels else {}
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": properties})
    doc = {"type": "FeatureCollection", "features": features}
    if scene_id:
        doc["darkfleet_metadata"] = {"scene_id": scene_id}
    return doc


class SarEvaluationTests(unittest.TestCase):
    def write(self, path, value):
        path.write_text(json.dumps(value), encoding="utf-8")

    def test_metrics_and_one_to_one_matching(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, a = Path(tmp)/"p.geojson", Path(tmp)/"a.geojson"
            self.write(p, geojson([[0, 0], [0.0001, 0], [1, 1]], scene_id="S1"))
            self.write(a, geojson([[0, 0], [1, 1]], scene_id="S1", labels=True))
            result = evaluate_sar_candidates(p, a, scene_id="S1", annotation_source="fixture", annotation_license="CC0", max_distance_m=100, surveyed_area_km2=2)
        s = result["summary"]
        self.assertEqual((s["true_positive_matches"], s["false_positive_candidates"], s["false_negative_labels"]), (2, 1, 0))
        self.assertAlmostEqual(s["precision"], 2/3)
        self.assertEqual(s["recall"], 1.0)
        self.assertEqual(s["false_alarms_per_km2"], 0.5)
        self.assertIsNone(result["interpretation"]["true_negative_count"])

    def test_scene_mismatch_and_missing_provenance_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, a = Path(tmp)/"p.geojson", Path(tmp)/"a.geojson"
            self.write(p, geojson([], scene_id="A"))
            self.write(a, geojson([], scene_id="B", labels=True))
            with self.assertRaisesRegex(ValueError, "does not match"):
                evaluate_sar_candidates(p, a, scene_id="A", annotation_source="fixture", annotation_license="CC0")
            with self.assertRaisesRegex(ValueError, "source and license"):
                evaluate_sar_candidates(p, a, scene_id="A", annotation_source="", annotation_license="")

    def test_rejects_non_point_and_non_vessel_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, a = Path(tmp)/"p.geojson", Path(tmp)/"a.geojson"
            self.write(p, geojson([], scene_id="S"))
            self.write(a, {"type":"FeatureCollection","features":[{"type":"Feature","geometry":{"type":"Point","coordinates":[0,0]},"properties":{"class":"buoy"}}]})
            with self.assertRaisesRegex(ValueError, "not labelled vessel"):
                evaluate_sar_candidates(p, a, scene_id="S", annotation_source="fixture", annotation_license="CC0")

    def test_no_labels_does_not_claim_true_negatives(self):
        with tempfile.TemporaryDirectory() as tmp:
            p, a = Path(tmp)/"p.geojson", Path(tmp)/"a.geojson"
            self.write(p, geojson([], scene_id="S"))
            self.write(a, geojson([], scene_id="S", labels=True))
            result = evaluate_sar_candidates(p, a, scene_id="S", annotation_source="fixture", annotation_license="CC0")
        self.assertIsNone(result["summary"]["false_alarms_per_km2"])
        self.assertIsNone(result["interpretation"]["true_negative_count"])


if __name__ == "__main__":
    unittest.main()
