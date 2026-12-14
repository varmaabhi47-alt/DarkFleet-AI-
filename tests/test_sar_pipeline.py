import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from darkfleet.sar_pipeline import run_sentinel1_scene_pipeline


class Sentinel1PipelineTests(unittest.TestCase):
    @patch("darkfleet.sar_pipeline.associate_cfar_candidates_with_ais")
    @patch("darkfleet.sar_pipeline.detect_sentinel1_cfar")
    @patch("darkfleet.sar_pipeline.inspect_sentinel1_raster")
    @patch("darkfleet.sar_pipeline.run_sentinel1_snap_graph")
    @patch("darkfleet.sar_pipeline.write_sentinel1_grd_graph")
    @patch("darkfleet.sar_pipeline.extract_sentinel1_acquisition_time")
    def test_runs_ordered_stages_and_writes_report(self, get_time, graph, snap, qa, cfar, ais):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); safe=root/"scene.SAFE"; safe.mkdir()
            manifest=safe/"manifest.safe"; manifest.write_text("<root/>")
            aisfile=root/"ais.jsonl"; aisfile.write_text("{}\n")
            work=root/"work"
            get_time.return_value="2026-01-01T00:00:00Z"
            def create_graph(*args, **kwargs):
                Path(args[2]).write_text("<graph/>")
                return {"status":"graph_created_not_executed"}
            def execute_snap(*args, **kwargs):
                Path(args[2]).write_bytes(b"II*\\x00data")
                return {"status":"processed","output_bytes":8,"command":["/usr/bin/gpt"]}
            graph.side_effect=create_graph
            snap.side_effect=execute_snap
            qa.return_value={"status":"sampled_values_plausible_not_calibration_verified","errors":[],"band_pixel_statistics":[{"positive_intensity_compatible":True}]}
            cfar.return_value={"cluster_count":2}
            ais.return_value={"candidate_count":2}
            result=run_sentinel1_scene_pipeline(manifest,aisfile,work,map_projection="EPSG:32643")
            self.assertEqual(result["scene_id"],"scene.SAFE")
            self.assertEqual(result["scene_acquisition_time_source"],"SAFE_manifest_acquisitionPeriod_startTime")
            self.assertTrue((work/"pipeline_report.json").is_file())
            self.assertTrue((work/"scene_provenance.json").is_file())
            self.assertEqual(cfar.call_args.kwargs["scene_id"],"scene.SAFE")
            self.assertEqual(ais.call_args.kwargs["scene_acquired_at"],"2026-01-01T00:00:00Z")

    @patch("darkfleet.sar_pipeline.inspect_sentinel1_raster")
    @patch("darkfleet.sar_pipeline.run_sentinel1_snap_graph")
    @patch("darkfleet.sar_pipeline.write_sentinel1_grd_graph")
    @patch("darkfleet.sar_pipeline.extract_sentinel1_acquisition_time")
    def test_stops_before_detection_if_raster_metadata_has_errors(self, get_time, graph, snap, qa):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); safe=root/"scene.SAFE"; safe.mkdir()
            manifest=safe/"manifest.safe"; manifest.write_text("<root/>")
            aisfile=root/"ais.jsonl"; aisfile.write_text("{}\n")
            get_time.return_value="2026-01-01T00:00:00Z"
            graph.return_value={}; snap.return_value={}
            qa.return_value={"errors":["missing CRS"]}
            with self.assertRaisesRegex(RuntimeError,"metadata QA failed"):
                run_sentinel1_scene_pipeline(manifest,aisfile,root/"work",map_projection="EPSG:32643")

    @patch("darkfleet.sar_pipeline.detect_sentinel1_cfar")
    @patch("darkfleet.sar_pipeline.inspect_sentinel1_raster")
    @patch("darkfleet.sar_pipeline.run_sentinel1_snap_graph")
    @patch("darkfleet.sar_pipeline.write_sentinel1_grd_graph")
    @patch("darkfleet.sar_pipeline.extract_sentinel1_acquisition_time")
    def test_stops_if_selected_band_is_not_positive_intensity_compatible(self, get_time, graph, snap, qa, cfar):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); safe=root/"scene.SAFE"; safe.mkdir()
            manifest=safe/"manifest.safe"; manifest.write_text("<root/>")
            aisfile=root/"ais.jsonl"; aisfile.write_text("{}\\n")
            get_time.return_value="2026-01-01T00:00:00Z"
            graph.return_value={}; snap.return_value={}
            qa.return_value={"errors":[],"band_pixel_statistics":[{"positive_intensity_compatible":False}]}
            with self.assertRaisesRegex(RuntimeError,"positive-linear-intensity"):
                run_sentinel1_scene_pipeline(manifest,aisfile,root/"work",map_projection="EPSG:32643")
            cfar.assert_not_called()

    def test_refuses_nonempty_work_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); safe=root/"scene.SAFE"; safe.mkdir(); (safe/"manifest.safe").write_text("<root/>")
            (root/"ais.jsonl").write_text("{}\\n")
            work=root/"work"; work.mkdir(); (work/"keep").write_text("x")
            with self.assertRaises(FileExistsError):
                run_sentinel1_scene_pipeline(safe/"manifest.safe",root/"ais.jsonl",work,map_projection="EPSG:32643")


if __name__ == "__main__": unittest.main()
