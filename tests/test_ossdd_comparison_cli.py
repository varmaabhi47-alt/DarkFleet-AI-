import contextlib
import io
import unittest
from unittest.mock import patch
from darkfleet.sanctions.cli import main

class OssddComparisonCLITests(unittest.TestCase):
    @patch("darkfleet.sanctions.cli.run_ossdd_cfar_baseline")
    def test_pixel_cfar_command(self, run):
        run.return_value={"predictions":[{"image_id":1}],"image_count":1}
        with contextlib.redirect_stdout(io.StringIO()):
            result=main(["run-ossdd-cfar","--dataset-root","data/ossdd","--annotations","val.json","--output","cfar.json"])
        self.assertEqual(result,0)
        run.assert_called_once()
        self.assertEqual(run.call_args.kwargs["pfa"],1e-6)

    @patch("darkfleet.sanctions.cli.compare_ossdd_cfar_and_model")
    def test_comparison_command(self, compare):
        compare.return_value={"image_count":2,"split":"val","model":{"f1":0.5},"cfar":{"f1":0.4}}
        with contextlib.redirect_stdout(io.StringIO()):
            result=main(["compare-ossdd-cfar-model","--annotations","val.json","--model-predictions","model.json","--cfar-predictions","cfar.json"])
        self.assertEqual(result,0)
        compare.assert_called_once()

if __name__=="__main__": unittest.main()
