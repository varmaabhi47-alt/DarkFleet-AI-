import tempfile
import unittest
from pathlib import Path

from darkfleet.sar_scene_inference import infer_sentinel1_scene


class Sentinel1SceneInferenceInputTests(unittest.TestCase):
    def test_rejects_missing_scene_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaisesRegex(FileNotFoundError, "must both exist"):
                infer_sentinel1_scene(root / "missing.tif", root / "missing.pt",
                                       root / "out.geojson", polarization="VV")

    def test_refuses_existing_output_before_writing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scene = root / "scene.tif"
            checkpoint = root / "model.pt"
            scene.touch()
            checkpoint.touch()
            output = root / "out.geojson"
            output.write_text("preserve", encoding="utf-8")
            with self.assertRaisesRegex(FileExistsError, "Refusing to overwrite"):
                infer_sentinel1_scene(scene, checkpoint, output, polarization="VV")


if __name__ == "__main__":
    unittest.main()
