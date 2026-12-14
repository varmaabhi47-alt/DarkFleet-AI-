import tempfile
import unittest
from pathlib import Path
from darkfleet.ossdd import inspect_ossdd_dataset


class OssddTests(unittest.TestCase):
    def make_dataset(self, root):
        (root/"Chip_VV").mkdir()
        (root/"Metadata_aabb").mkdir()
        (root/"Chip_VV"/"Chip_VV_sample.tif").write_bytes(b"fixture")
        (root/"Metadata_aabb"/"Metadata_aabb_sample.txt").write_text("1\n0 10 20 30 40 20 30\n", encoding="utf-8")
        (root/"metadata.csv").write_text("file_name,split,class\nsample.tif,val,water\n", encoding="utf-8")

    def test_inspects_chip_and_keeps_pixel_coordinates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.make_dataset(root)
            result=inspect_ossdd_dataset(root, split="val")
        self.assertEqual(result["inspected_chip_count"],1)
        self.assertEqual(result["inspected_box_count"],1)
        self.assertEqual(result["records"][0]["boxes"][0]["center_x"],20)
        self.assertIn("not geographic",result["coordinate_system"])

    def test_rejects_out_of_bounds_box(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.make_dataset(root)
            (root/"Metadata_aabb"/"Metadata_aabb_sample.txt").write_text("1\n0 10 20 600 40 305 30\n",encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"outside"):
                inspect_ossdd_dataset(root,split="val")

    def test_rejects_missing_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.make_dataset(root)
            (root/"Chip_VV"/"Chip_VV_sample.tif").unlink()
            with self.assertRaisesRegex(ValueError,"Missing VV chip"):
                inspect_ossdd_dataset(root,split="val")

    def test_rejects_invalid_chip_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.make_dataset(root)
            with self.assertRaisesRegex(ValueError,"max_chips"):
                inspect_ossdd_dataset(root,max_chips=0)


if __name__=="__main__":
    unittest.main()
