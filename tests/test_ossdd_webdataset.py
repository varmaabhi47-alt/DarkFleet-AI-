import json
import tempfile
import unittest
from pathlib import Path

from darkfleet.ossdd_webdataset import _write_sample


class OssddWebDatasetMaterializationTests(unittest.TestCase):
    def test_writes_paired_polarizations_and_annotation_without_test_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample = {
                "__key__": "sample_001",
                "meta.json": json.dumps({"file_name": "sample_001.tif", "split": "train"}).encode(),
                "vv.tif": b"vv-raster-bytes",
                "vh.tif": b"vh-raster-bytes",
                "aabb.txt": b"1\n0 10 20 30 40 20 30\n",
            }
            row = _write_sample(root, sample, "train")
            self.assertEqual(row, {"file_name": "sample_001.tif", "split": "train"})
            self.assertEqual((root / "Chip_VV" / "Chip_VV_sample_001.tif").read_bytes(), b"vv-raster-bytes")
            self.assertEqual((root / "Chip_VH" / "Chip_VH_sample_001.tif").read_bytes(), b"vh-raster-bytes")
            self.assertTrue((root / "Metadata_aabb" / "Metadata_aabb_sample_001.txt").is_file())
            self.assertFalse((root / "Chip_VV" / "Chip_VV_test.tif").exists())

    def test_rejects_wrong_split_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample = {
                "__key__": "sample_001",
                "meta.json": json.dumps({"file_name": "sample_001.tif", "split": "test"}).encode(),
                "vv.tif": b"vv", "vh.tif": b"vh", "aabb.txt": b"0\n",
            }
            with self.assertRaisesRegex(ValueError, "split mismatch"):
                _write_sample(root, sample, "val")
            self.assertFalse((root / "Chip_VV").exists())

    def test_rejects_invalid_annotation_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sample = {
                "__key__": "sample_001",
                "meta.json": json.dumps({"file_name": "sample_001.tif", "split": "val"}).encode(),
                "vv.tif": b"vv", "vh.tif": b"vh", "aabb.txt": b"2\n0 1 2 3 4 2 3\n",
            }
            with self.assertRaisesRegex(ValueError, "row count mismatch"):
                _write_sample(root, sample, "val")


if __name__ == "__main__":
    unittest.main()
