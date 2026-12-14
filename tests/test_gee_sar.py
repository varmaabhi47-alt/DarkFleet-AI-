import json, tempfile, unittest
from pathlib import Path
from darkfleet.satellite.gee_sar import verify_events

class FakeEE:
    def Initialize(self,*args,**kwargs): pass
    def ServiceAccountCredentials(self,*args,**kwargs): raise RuntimeError("mock credential rejected")

class GEETests(unittest.TestCase):
    def test_missing_project_is_explicit_without_import(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/"gee.json"
            result=verify_events(Path(tmp)/"empty.jsonl",output=out,
                ee_module=FakeEE(),environ={})
            self.assertEqual(result["status"],"skipped_missing_credentials")
            self.assertTrue(out.exists())

    def test_mocked_auth_failure_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            events=Path(tmp)/"events.jsonl";events.write_text("",encoding="utf-8")
            result=verify_events(events,output=Path(tmp)/"out.json",
                ee_module=FakeEE(),environ={"GEE_PROJECT_ID":"test-project",
                "GEE_SERVICE_ACCOUNT_JSON":json.dumps({"client_email":"mock@example.invalid"})})
            self.assertEqual(result["status"],"error")
            self.assertIn("mock credential rejected",result["error"])

if __name__=="__main__": unittest.main()
