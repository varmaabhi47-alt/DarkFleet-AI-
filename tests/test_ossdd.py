import tempfile
import unittest
from pathlib import Path
from darkfleet.ossdd import inspect_ossdd_dataset, build_ossdd_coco
import numpy as np
import rasterio
from rasterio.transform import from_origin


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

    def test_exports_coco_with_pixel_boxes_and_empty_chips(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.make_dataset(root)
            (root/"Chip_VV"/"Chip_VV_empty.tif").write_bytes(b"fixture")
            (root/"Metadata_aabb"/"Metadata_aabb_empty.txt").write_text("0\n",encoding="utf-8")
            with (root/"metadata.csv").open("a",encoding="utf-8") as handle:
                handle.write("empty.tif,val,water\n")
            result=build_ossdd_coco(root,split="val")
        self.assertEqual(len(result["images"]),2)
        self.assertEqual(len(result["annotations"]),1)
        self.assertEqual(result["annotations"][0]["bbox"],[10.0,20.0,20.0,20.0])
        self.assertTrue(result["darkfleet_validation"]["not_georeferenced"])

    def test_supports_annotation_filename_with_tif_suffix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.make_dataset(root)
            old=root/"Metadata_aabb"/"Metadata_aabb_sample.txt"
            old.rename(root/"Metadata_aabb"/"Metadata_aabb_sample.tif.txt")
            result=inspect_ossdd_dataset(root,split="val")
        self.assertEqual(result["inspected_box_count"],1)

    def test_optional_raster_verification_checks_real_tiff(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); self.make_dataset(root)
            with rasterio.open(root/"Chip_VV"/"Chip_VV_sample.tif","w",driver="GTiff",
                               height=512,width=512,count=1,dtype="float32",
                               transform=from_origin(0,512,1,1)) as ds:
                pixels=np.ones((512,512),dtype="float32")
                pixels[0,0]=-1.0
                ds.write(pixels,1)
            result=inspect_ossdd_dataset(root,split="val",verify_rasters=True)
        check=result["records"][0]["raster_validation"]
        self.assertTrue(check["readable"])
        self.assertEqual(check["negative_pixel_count"],1)
        self.assertEqual(check["dtype"],"float32")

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
