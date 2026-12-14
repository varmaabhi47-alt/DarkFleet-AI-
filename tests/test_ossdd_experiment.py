import json
import tempfile
import unittest
from pathlib import Path

from darkfleet.ossdd_experiment import validate_paired_manifests


class ControlledPolarizationExperimentTests(unittest.TestCase):
    def _write(self, path, split, polarization, filename):
        path.write_text(json.dumps({
            "images": [{"id": 1, "file_name": filename, "width": 512, "height": 512}],
            "annotations": [{"id": 1, "image_id": 1, "bbox": [10, 20, 30, 40]}],
            "darkfleet_validation": {"split": split, "polarization": polarization}
        }), encoding="utf-8")

    def test_accepts_paired_train_and_validation_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / name for name in ("train_vv.json", "val_vv.json", "train_vh.json", "val_vh.json")]
            self._write(paths[0], "train", "VV", "Chip_VV/Chip_VV_001.tif")
            self._write(paths[1], "val", "VV", "Chip_VV/Chip_VV_002.tif")
            self._write(paths[2], "train", "VH", "Chip_VH/Chip_VH_001.tif")
            self._write(paths[3], "val", "VH", "Chip_VH/Chip_VH_002.tif")
            report = validate_paired_manifests(*paths)
        self.assertTrue(report["paired"])
        self.assertFalse(report["test_split_accessed"])
        self.assertEqual(report["splits"]["train"]["paired_chip_count"], 1)

    def test_rejects_test_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / name for name in ("train_vv.json", "test_vv.json", "train_vh.json", "val_vh.json")]
            self._write(paths[0], "train", "VV", "chip_001_VV.tif")
            self._write(paths[1], "test", "VV", "chip_002_VV.tif")
            self._write(paths[2], "train", "VH", "chip_001_VH.tif")
            self._write(paths[3], "val", "VH", "chip_002_VH.tif")
            with self.assertRaisesRegex(ValueError, "test data is never accepted"):
                validate_paired_manifests(*paths)

    def test_rejects_mismatched_paired_chip_membership(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / name for name in ("train_vv.json", "val_vv.json", "train_vh.json", "val_vh.json")]
            self._write(paths[0], "train", "VV", "chip_001_VV.tif")
            self._write(paths[1], "val", "VV", "chip_002_VV.tif")
            self._write(paths[2], "train", "VH", "Chip_VH/Chip_VH_different_001.tif")
            self._write(paths[3], "val", "VH", "chip_002_VH.tif")
            with self.assertRaisesRegex(ValueError, "membership differs"):
                validate_paired_manifests(*paths)


if __name__ == "__main__":
    unittest.main()
