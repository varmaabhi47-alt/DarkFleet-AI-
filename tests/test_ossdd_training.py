import json
import tempfile
import unittest
from pathlib import Path
from darkfleet.ossdd_training import validate_training_inputs


class OssddTrainingInputTests(unittest.TestCase):
    def write_manifest(self,path,split,name):
        path.write_text(json.dumps({"images":[{"id":1,"file_name":name,"width":512,"height":512}],
            "annotations":[{"id":1,"image_id":1,"bbox":[1,2,10,12]}],
            "darkfleet_validation":{"split":split}}),encoding="utf-8")

    def test_accepts_disjoint_official_splits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/"train.tif").write_bytes(b"x"); (root/"val.tif").write_bytes(b"x")
            self.write_manifest(root/"train.json","train","train.tif"); self.write_manifest(root/"val.json","val","val.tif")
            result=validate_training_inputs(root,root/"train.json",root/"val.json")
        self.assertTrue(result["disjoint_image_paths"]); self.assertEqual(result["train_image_count"],1)

    def test_rejects_same_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.write_manifest(root/"same.json","train","x.tif")
            with self.assertRaisesRegex(ValueError,"different"): validate_training_inputs(root,root/"same.json",root/"same.json")

    def test_rejects_split_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/"x.tif").write_bytes(b"x")
            self.write_manifest(root/"train.json","val","x.tif"); self.write_manifest(root/"val.json","val","x.tif")
            with self.assertRaisesRegex(ValueError,"split"): validate_training_inputs(root,root/"train.json",root/"val.json")

    def test_rejects_train_validation_leakage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); (root/"same.tif").write_bytes(b"x")
            self.write_manifest(root/"train.json","train","same.tif"); self.write_manifest(root/"val.json","val","same.tif")
            with self.assertRaisesRegex(ValueError,"leakage"): validate_training_inputs(root,root/"train.json",root/"val.json")

    def test_rejects_path_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.write_manifest(root/"train.json","train","../outside.tif")
            self.write_manifest(root/"val.json","val","val.tif")
            with self.assertRaisesRegex(ValueError,"Unsafe"): validate_training_inputs(root,root/"train.json",root/"val.json")


if __name__=="__main__": unittest.main()
