import json
import tempfile
import unittest
from pathlib import Path
from darkfleet.ossdd_inference import evaluate_ossdd_predictions, run_ossdd_inference, _validate_checkpoint_metadata


class OssddInferenceEvaluationTests(unittest.TestCase):
    def fixture(self,root,split="val"):
        ann={"info":{"description":"fixture"},"images":[{"id":1,"file_name":"Chip_VH/a.tif","width":512,"height":512}],
             "annotations":[{"id":1,"image_id":1,"bbox":[10,10,20,20],"category_id":1}],
             "categories":[{"id":1,"name":"ship"}],
             "darkfleet_validation":{"split":split,"not_georeferenced":True}}
        pred={"info":{"split":split,"not_georeferenced":True},
              "predictions":[{"image_id":1,"file_name":"Chip_VH/a.tif","bbox":[10,10,20,20],"score":0.9,"category_id":1},
                             {"image_id":1,"file_name":"Chip_VH/a.tif","bbox":[100,100,20,20],"score":0.8,"category_id":1}]}
        a=root/"annotations.json"; p=root/"predictions.json"
        a.write_text(json.dumps(ann),encoding="utf-8"); p.write_text(json.dumps(pred),encoding="utf-8")
        return p,a

    def test_ap_and_threshold_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,a=self.fixture(Path(tmp))
            result=evaluate_ossdd_predictions(p,a,score_threshold=0.5,iou_threshold=0.5)
        self.assertEqual(result["true_positive"],1)
        self.assertEqual(result["false_positive"],1)
        self.assertEqual(result["false_negative"],0)
        self.assertAlmostEqual(result["precision_at_score_threshold"],0.5)
        self.assertEqual(result["recall_at_score_threshold"],1.0)
        self.assertGreater(result["average_precision_at_iou"],0.99)
        self.assertTrue(result["not_georeferenced"])

    def test_rejects_test_validation_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,a=self.fixture(Path(tmp),split="test")
            prediction=json.loads(p.read_text()); prediction["info"]["split"]="val"
            p.write_text(json.dumps(prediction))
            with self.assertRaisesRegex(ValueError,"split labels"):
                evaluate_ossdd_predictions(p,a)

    def test_inference_refuses_training_split_before_loading_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            manifest={"images":[{"id":1,"file_name":"missing.tif","width":512,"height":512}],
                      "annotations":[],"darkfleet_validation":{"split":"train","not_georeferenced":True}}
            path=root/"train.json"; path.write_text(json.dumps(manifest),encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"only on val or test"):
                run_ossdd_inference(root,path,root/"checkpoint.pt",root/"predictions.json")


    def test_checkpoint_requires_matching_polarization(self):
        checkpoint={"model":"fasterrcnn_mobilenet_v3_large_fpn","num_classes":2,
          "checkpoint_schema_version":"1.0","dataset":{"train_polarization":"VV"},
          "normalization":"per-chip 1st-99th percentile amplitude scaling to [0,1], repeated to 3 channels"}
        manifest={"darkfleet_validation":{"polarization":"VH"}}
        with self.assertRaisesRegex(ValueError,"Polarization mismatch"):
            _validate_checkpoint_metadata(checkpoint,manifest)

    def test_checkpoint_requires_explicit_metadata(self):
        checkpoint={"model":"fasterrcnn_mobilenet_v3_large_fpn","num_classes":2}
        with self.assertRaisesRegex(ValueError,"metadata schema"):
            _validate_checkpoint_metadata(checkpoint,{"darkfleet_validation":{"polarization":"VV"}})

    def test_checkpoint_accepts_matching_polarization(self):
        checkpoint={"model":"fasterrcnn_mobilenet_v3_large_fpn","num_classes":2,
          "checkpoint_schema_version":"1.0","dataset":{"train_polarization":"VV"},
          "normalization":"per-chip 1st-99th percentile amplitude scaling to [0,1], repeated to 3 channels"}
        _validate_checkpoint_metadata(checkpoint,{"darkfleet_validation":{"polarization":"VV"}})

    def test_rejects_unknown_image_prediction(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,a=self.fixture(Path(tmp))
            doc=json.loads(p.read_text()); doc["predictions"][0]["image_id"]=99
            p.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError,"unknown image"):
                evaluate_ossdd_predictions(p,a)


if __name__=="__main__": unittest.main()
