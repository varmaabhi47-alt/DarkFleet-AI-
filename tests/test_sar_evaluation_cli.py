"""CLI integration test for scene-level SAR evaluation."""
import json
import tempfile
import unittest
from pathlib import Path

from darkfleet.sanctions.cli import main


class SarEvaluationCliTests(unittest.TestCase):
    def test_evaluation_command_writes_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            predictions = Path(tmp) / "predictions.geojson"
            annotations = Path(tmp) / "annotations.geojson"
            output = Path(tmp) / "report.json"
            predictions.write_text(json.dumps({"type":"FeatureCollection","features":[
                {"type":"Feature","geometry":{"type":"Point","coordinates":[0,0]},"properties":{}}
            ]}), encoding="utf-8")
            annotations.write_text(json.dumps({"type":"FeatureCollection","features":[
                {"type":"Feature","geometry":{"type":"Point","coordinates":[0,0]},"properties":{"class":"vessel"}}
            ]}), encoding="utf-8")
            code = main([
                "evaluate-sentinel1-cfar", "--predictions", str(predictions),
                "--annotations", str(annotations), "--scene-id", "SYNTHETIC-SCENE",
                "--annotation-source", "unit fixture", "--annotation-license", "CC0",
                "--output", str(output),
            ])
            report = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(report["summary"]["true_positive_matches"], 1)
        self.assertEqual(report["summary"]["f1"], 1.0)


if __name__ == "__main__":
    unittest.main()
