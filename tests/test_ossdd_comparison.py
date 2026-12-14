import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
import rasterio
from darkfleet.ossdd_comparison import run_ossdd_cfar_baseline, compare_ossdd_cfar_and_model

class OssddCfarModelComparisonTests(unittest.TestCase):
    def test_compares_both_methods_on_same_chips(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            annotations={"images":[{"id":1,"file_name":"Chip_VH/a.tif","width":512,"height":512},{"id":2,"file_name":"Chip_VH/b.tif","width":512,"height":512}],
                "annotations":[{"id":1,"image_id":1,"bbox":[10,10,20,20],"category_id":1}],
                "darkfleet_validation":{"split":"val","not_georeferenced":True}}
            model={"info":{"split":"val"},"predictions":[{"image_id":1,"bbox":[10,10,20,20],"score":0.9},{"image_id":2,"bbox":[100,100,20,20],"score":0.8}]}
            cfar={"info":{"split":"val"},"predictions":[{"image_id":1,"x":20,"y":20,"score":8.0},{"image_id":2,"x":250,"y":250,"score":5.0}]}
            (root/"annotations.json").write_text(json.dumps(annotations)); (root/"model.json").write_text(json.dumps(model)); (root/"cfar.json").write_text(json.dumps(cfar))
            result=compare_ossdd_cfar_and_model(root/"annotations.json",root/"model.json",root/"cfar.json",root/"out.json")
            self.assertEqual(result["image_count"],2); self.assertEqual(result["model"]["true_positive"],1)
            self.assertEqual(result["model"]["false_positive"],1); self.assertEqual(result["cfar"]["true_positive"],1)
            self.assertEqual(result["cfar"]["false_positive"],1); self.assertTrue((root/"out.json").is_file())

    def test_rejects_split_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"ann.json").write_text(json.dumps({"images":[],"annotations":[],"darkfleet_validation":{"split":"test","not_georeferenced":True}}))
            (root/"model.json").write_text(json.dumps({"info":{"split":"val"},"predictions":[]}))
            (root/"cfar.json").write_text(json.dumps({"info":{"split":"test"},"predictions":[]}))
            with self.assertRaisesRegex(ValueError,"same val/test split"):
                compare_ossdd_cfar_and_model(root/"ann.json",root/"model.json",root/"cfar.json",root/"out.json")

    def test_runs_pixel_only_cfar_without_georeferencing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); chip=root/"chip.tif"; arr=np.ones((32,32),dtype=np.float32); arr[16,16]=100.0
            with rasterio.open(chip,"w",driver="GTiff",height=32,width=32,count=1,dtype="float32") as dst: dst.write(arr,1)
            ann={"images":[{"id":1,"file_name":"chip.tif","width":32,"height":32}],"annotations":[],"darkfleet_validation":{"split":"val","not_georeferenced":True}}
            (root/"ann.json").write_text(json.dumps(ann))
            result=run_ossdd_cfar_baseline(root,root/"ann.json",root/"cfar.json",pfa=0.1)
            self.assertEqual(result["info"]["coordinate_system"],"top-left-origin image pixels")
            self.assertEqual(result["image_count"],1); self.assertTrue((root/"cfar.json").is_file())

if __name__=="__main__": unittest.main()
