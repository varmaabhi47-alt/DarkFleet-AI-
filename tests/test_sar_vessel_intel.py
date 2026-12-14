import json
import tempfile
import unittest
from pathlib import Path
from darkfleet.sar_vessel_intel import associate_cfar_candidates_with_ais


class SarVesselIntelTests(unittest.TestCase):
    def fixture(self,root,ais_line=None):
        predictions={"type":"FeatureCollection","features":[
            {"type":"Feature","geometry":{"type":"Point","coordinates":[72.0,19.0]},
             "properties":{"candidate_id":1}}],
            "darkfleet_metadata":{"detector":"CA-CFAR","scene_id":"S1_TEST"}}
        p=root/"candidates.geojson"; p.write_text(json.dumps(predictions),encoding="utf-8")
        a=root/"ais.jsonl"; a.write_text((ais_line or "")+"\n",encoding="utf-8")
        return p,a

    def test_matches_nearby_ais_report_in_scene_time_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            line=json.dumps({"mmsi":"123456789","timestamp":"2026-01-01T00:02:00Z",
                "latitude":19.0001,"longitude":72.0001,"source_id":"feed_a",
                "source_url":"https://example.org/ais","source_record_id":"r1"})
            p,a=self.fixture(root,line)
            result=associate_cfar_candidates_with_ais(p,a,root/"out.json",
                scene_acquired_at="2026-01-01T00:00:00Z",max_distance_m=1000,time_tolerance_minutes=5)
        self.assertEqual(result["candidate_count"],1)
        self.assertEqual(result["associations"][0]["ais_association_status"],"nearby_ais_report_found")
        self.assertEqual(result["associations"][0]["nearby_ais_reports"][0]["mmsi"],"123456789")

    def test_no_nearby_report_is_not_labelled_dark_vessel(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            line=json.dumps({"mmsi":"123456789","timestamp":"2026-01-01T01:00:00Z",
                "latitude":19.0,"longitude":72.0})
            p,a=self.fixture(root,line)
            result=associate_cfar_candidates_with_ais(p,a,root/"out.json",
                scene_acquired_at="2026-01-01T00:00:00Z",time_tolerance_minutes=5)
        item=result["associations"][0]
        self.assertEqual(item["ais_association_status"],"no_nearby_ais_report_in_supplied_data")
        self.assertTrue(item["not_a_vessel_identification"])

    def test_rejects_timezone_naive_scene_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); p,a=self.fixture(root)
            with self.assertRaisesRegex(ValueError,"timezone-aware"):
                associate_cfar_candidates_with_ais(p,a,root/"out.json",scene_acquired_at="2026-01-01T00:00:00")

    def test_accepts_georeferenced_ossdd_detector_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); p,a=self.fixture(root)
            doc=json.loads(p.read_text())
            doc["darkfleet_metadata"]["detector"]="DarkFleet-OSSDD-FasterRCNN"
            p.write_text(json.dumps(doc))
            result=associate_cfar_candidates_with_ais(p,a,root/"out.json",
                scene_acquired_at="2026-01-01T00:00:00Z")
        self.assertEqual(result["candidate_count"],1)
        self.assertTrue(result["associations"][0]["not_a_vessel_identification"])

    def test_rejects_non_cfar_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); p,a=self.fixture(root)
            doc=json.loads(p.read_text()); doc["darkfleet_metadata"]["detector"]="other"; p.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError,"CA-CFAR"):
                associate_cfar_candidates_with_ais(p,a,root/"out.json",scene_acquired_at="2026-01-01T00:00:00Z")

    def test_rejects_invalid_ais_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); p,a=self.fixture(root,"{bad json")
            with self.assertRaisesRegex(ValueError,"line 1"):
                associate_cfar_candidates_with_ais(p,a,root/"out.json",scene_acquired_at="2026-01-01T00:00:00Z")


if __name__=="__main__": unittest.main()
