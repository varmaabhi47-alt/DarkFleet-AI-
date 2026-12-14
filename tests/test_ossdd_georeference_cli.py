import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from darkfleet.sanctions.cli import main


class OssddGeoreferenceCliTests(unittest.TestCase):
    @patch("darkfleet.sanctions.cli.georeference_ossdd_predictions")
    def test_cli_runs_georeferencing_and_reports_count(self, georef):
        georef.return_value={"darkfleet_metadata":{"georeferenced_candidate_count":3}}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); output=io.StringIO()
            with contextlib.redirect_stdout(output):
                code=main(["georeference-ossdd-predictions","--dataset-root",str(root),
                    "--predictions",str(root/"predictions.json"),"--output",str(root/"candidates.geojson")])
        self.assertEqual(code,0)
        self.assertIn("Georeferenced 3 OSSDD candidates",output.getvalue())
        georef.assert_called_once_with(root,root/"predictions.json",root/"candidates.geojson")


if __name__=="__main__": unittest.main()
