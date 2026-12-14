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


    def test_mocked_earth_engine_generates_vv_and_vh_chips(self):
        from unittest.mock import patch
        class Value:
            def __init__(self,value): self.value=value
            def getInfo(self): return self.value
        class Stats:
            def get(self,key): return Value(4.2)
        class FakeImage:
            def select(self,*args): return self
            def bitwiseAnd(self,*args): return self
            def eq(self,*args): return self
            def max(self,*args): return self
            def updateMask(self,*args): return self
            def focal_mean(self,**kwargs): return self
            def reduceNeighborhood(self,*args,**kwargs): return self
            def subtract(self,*args): return self
            def divide(self,*args): return self
            def rename(self,*args): return self
            def reduceRegion(self,**kwargs): return Stats()
            def visualize(self,**kwargs): return self
            def getThumbURL(self,kwargs): return "https://example.invalid/thumb.png"
            def toDictionary(self,keys):
                return Value({"system:id":"mock-scene","system:time_start":1797206400000,
                    "orbitProperties_pass":"DESCENDING",
                    "transmitterReceiverPolarisation":["VV","VH"],"instrumentMode":"IW"})
        class Collection:
            def __init__(self,dataset): self.dataset=dataset
            def sort(self,*args): return self
            def first(self): return FakeImage()
            def filterBounds(self,*args): return self
            def filterDate(self,*args): return self
            def filter(self,*args): return self
            def size(self): return Value(1)
        class Namespace:
            def buffer(self,*args,**kwargs): return self
            def bounds(self): return self
            @staticmethod
            def Point(coords): return Namespace()
            @staticmethod
            def square(**kwargs): return Namespace()
            @staticmethod
            def max(): return Namespace()
            @staticmethod
            def stdDev(): return Namespace()
            @staticmethod
            def eq(*args): return Namespace()
            @staticmethod
            def listContains(*args): return Namespace()
        class MockEE:
            Geometry=Namespace
            Filter=Namespace
            Kernel=Namespace
            Reducer=Namespace
            ImageCollection=staticmethod(lambda dataset: Collection(dataset))
            Image=staticmethod(lambda image: image)
            @staticmethod
            def ServiceAccountCredentials(*args,**kwargs): return object()
            @staticmethod
            def Initialize(*args,**kwargs): return None
        class ThumbResponse:
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self): return b"mock-png-bytes"
        with tempfile.TemporaryDirectory() as tmp:
            events=Path(tmp)/"events.jsonl"
            events.write_text(json.dumps({"id":"event-1","date":"2026-12-14","lat":12.0,"lon":34.0})+"\n",encoding="utf-8")
            with patch("darkfleet.satellite.gee_sar.urllib.request.urlopen",return_value=ThumbResponse()):
                result=verify_events(events,max_chips=2,output=Path(tmp)/"out.json",
                    chip_dir=Path(tmp)/"chips",ee_module=MockEE(),
                    environ={"GEE_PROJECT_ID":"mock-project",
                    "GEE_SERVICE_ACCOUNT_JSON":json.dumps({"client_email":"mock@example.invalid"})})
            self.assertEqual(len(result["verifications"]),2,result)
            self.assertEqual({x["polarization"] for x in result["verifications"]},{"VV","VH"})
            self.assertTrue(all(x["threshold_crossed"] for x in result["verifications"]))
            self.assertEqual(len(list((Path(tmp)/"chips").glob("*.png"))),2)


    def test_email_plus_private_key_secret_auth_path(self):
        class Credentials:
            def __init__(self,email,key_data): self.email=email;self.key_data=key_data
        class EE:
            def ServiceAccountCredentials(self,email,key_data=None):
                self.credentials=Credentials(email,key_data);return self.credentials
            def Initialize(self,credentials,project=None):
                self.initialized=(credentials,project)
        with tempfile.TemporaryDirectory() as tmp:
            events=Path(tmp)/"events.jsonl";events.write_text("",encoding="utf-8")
            ee=EE();private_key="-----BEGIN PRIVATE KEY-----\\nmock\\n-----END PRIVATE KEY-----\\n"
            result=verify_events(events,output=Path(tmp)/"out.json",ee_module=ee,
                environ={"GEE_PROJECT_ID":"mock-project","GEE_SERVICE_ACCOUNT_EMAIL":"mock@example.invalid",
                         "GEE_SERVICE_ACCOUNT_KEY":private_key})
            self.assertEqual(result["status"],"success_no_candidates")
            self.assertEqual(ee.credentials.email,"mock@example.invalid")
            self.assertIn("mock",json.loads(ee.credentials.key_data)["private_key"])

if __name__=="__main__": unittest.main()
