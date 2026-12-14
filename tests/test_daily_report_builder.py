import json, tempfile, unittest
from pathlib import Path
from darkfleet.reports.builder import build_report

class ReportBuilderTests(unittest.TestCase):
    def test_report_keeps_provenance_and_exact_sanctions_match(self):
        with tempfile.TemporaryDirectory() as tmp:
            sanctions=Path(tmp)/"ofac.jsonl"
            sanctions.write_text(json.dumps({"source_url":"https://authority.example/sdn",
                "source_id":"test","raw_source_record":{"original_imo":"1234567"},"subject":{"name":"TEST SHIP","imo":"1234567",
                "authority_subject_type":"Ship"}})+"\n",encoding="utf-8")
            event={"record_type":"encounter","id":"event-1","start":"2026-12-01T00:00:00Z",
                "position":{"lat":12.0,"lon":34.0},"source_url":"https://gfw.example/events",
                "retrieved_at":"2026-12-14T00:00:00Z","vessel":{"name":"TEST SHIP","imo":"1234567"}}
            output=Path(tmp)/"latest.json"
            report=build_report(gfw={"status":"success","records":[event]},
                gee={"status":"success_no_candidates","verifications":[]},
                sanctions_files=[sanctions],output=output)
            vessel=report["flagged_vessels"][0]
            self.assertEqual(vessel["sanctions_matches"][0]["match_tier"],"exact")
            self.assertEqual(vessel["source_url"],"https://gfw.example/events")
            self.assertEqual(vessel["sanctions_matches"][0]["raw_authority_fields"]["original_imo"],"1234567")
            self.assertEqual(report["pipeline_status"]["source_counts"]["sanctions_records"],1)
            self.assertTrue(output.exists())

if __name__=="__main__": unittest.main()
