import json
import tempfile
import unittest
from pathlib import Path
from darkfleet.ossdd_comparison import compare_ossdd_cfar_and_model


class OssddCfarModelComparisonTests(unittest.TestCase):
    def test_compares_both_methods_on_same_chips(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            annotations={"images":[
                {"id":1,"file_name":"Chip_VH/a.tif","width":512,"height":512},
                {"id":2,"file_name":"Chip_VH/b.tif","width":512,"height":512}],
                "annotations":[{"id":1,"image_id":1,"bbox":[10,10,20,20],"category_id":1}],
                "darkfleet_validation":{"split":"val","not_georeferenced":True}}
            model={"info":{"split":"val"},"predictions":[
                {"image_id":1,"bbox":[10,10,20,20],"score":0.9},
                {"image_id":2,"bbox":[100,100,20,20],"score":0.8}]}
            (root/"annotations.json").write_text(json.dumps(annotations))
            (root/"model.json").write_text(json.dumps(model))
            geo={"type":"FeatureCollection","darkfleet_metadata":{"detector":"CA-CFAR"},
                 "features":[{"type":"Feature","geometry":{"type":"Point","coordinates":[0,0]},
                   "properties":{"centroid_pixel":{"row":20,"column":20},"peak_to_background_ratio":8.0}}]}
            (root/"a.geojson").write_text(json.dumps(geo))
            empty={"type":"FeatureCollection","darkfleet_metadata":{"detector":"CA-CFAR"},"features":[]}
            (root/"b.geojson").write_text(json.dumps(empty))
            manifest={"split":"val","chips":[{"image_id":1,"geojson":"a.geojson"},{"image_id":2,"geojson":"b.geojson"}]}
            (root/"cfar.json").write_text(json.dumps(manifest))
            result=compare_ossdd_cfar_and_model(root/"annotations.json",root/"model.json",root/"cfar.json",root/"out.json")
            self.assertEqual(result["image_count"],2)
            self.assertEqual(result["model"]["true_positive"],1)
            self.assertEqual(result["model"]["false_positive"],1)
            self.assertEqual(result["cfar"]["true_positive"],1)
            self.assertEqual(result["cfar"]["false_positive"],0)
            self.assertTrue((root/"out.json").is_file())

    def test_rejects_split_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"ann.json").write_text(json.dumps({"images":[],"annotations":[],"darkfleet_validation":{"split":"test"}}))
            (root/"model.json").write_text(json.dumps({"info":{"split":"val"},"predictions":[]}))
            (root/"cfar.json").write_text(json.dumps({"split":"test","chips":[]}))
            with self.assertRaisesRegex(ValueError,"same val/test split"):
                compare_ossdd_cfar_and_model(root/"ann.json",root/"model.json",root/"cfar.json",root/"out.json")

    def test_requires_cfar_file_for_every_chip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            ann={"images":[{"id":1,"file_name":"a.tif","width":512,"height":512}],"annotations":[],
                 "darkfleet_validation":{"split":"val","not_georeferenced":True}}
            (root/"ann.json").write_text(json.dumps(ann))
            (root/"model.json").write_text(json.dumps({"info":{"split":"val"},"predictions":[]}))
            (root/"cfar.json").write_text(json.dumps({"split":"val","chips":[]}))
            with self.assertRaisesRegex(ValueError,"exactly one file per chip"):
                compare_ossdd_cfar_and_model(root/"ann.json",root/"model.json",root/"cfar.json",root/"out.json")


if __name__=="__main__": unittest.main()
