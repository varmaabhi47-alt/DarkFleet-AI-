import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from darkfleet.sanctions.cli import main


class Sentinel1PipelineCLITests(unittest.TestCase):
    @patch("darkfleet.sanctions.cli.run_sentinel1_scene_pipeline")
    def test_pipeline_command_forwards_arguments(self, runner):
        runner.return_value={"steps":{"cfar_detection":{"cluster_count":4}}}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); output=io.StringIO()
            with contextlib.redirect_stdout(output):
                result=main(["run-sentinel1-scene-pipeline","--manifest",str(root/"scene.SAFE"/"manifest.safe"),
                    "--ais-file",str(root/"ais.jsonl"),"--work-dir",str(root/"work"),
                    "--map-projection","EPSG:32643","--polarizations","VV","--band","1"])
        self.assertEqual(result,0)
        self.assertEqual(runner.call_args.args[0],root/"scene.SAFE"/"manifest.safe")
        self.assertEqual(runner.call_args.kwargs["map_projection"],"EPSG:32643")


if __name__ == "__main__": unittest.main()
