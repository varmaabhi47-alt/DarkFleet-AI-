import unittest
from darkfleet.reports.ai_brief import generate_brief, DISCLAIMER

class AIBriefTests(unittest.TestCase):
    def test_no_key_uses_deterministic_evidence_only_fallback(self):
        result=generate_brief({"name":"TEST VESSEL","risk_flags":["reported flag change"],
            "evidence_links":["https://authority.example/record"]},api_key="")
        self.assertEqual(result["status"],"fallback_no_api_key")
        self.assertIn("TEST VESSEL",result["brief"])
        self.assertIn("https://authority.example/record",result["brief"])
        self.assertIn(DISCLAIMER,result["brief"])


    def test_openai_compatible_endpoint_uses_only_structured_evidence(self):
        import json
        class Response:
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self): return json.dumps({"choices":[{"message":{"content":"Evidence-based review."}}]}).encode()
        seen={}
        def opener(req,timeout=0):
            seen["body"]=json.loads(req.data.decode())
            seen["authorization"]=req.headers.get("Authorization")
            return Response()
        result=generate_brief({"name":"VESSEL A","evidence_links":["https://authority.example/a"]},
            api_key="test-key",api_url="https://llm.example/v1/chat/completions",
            model="free-model",opener=opener)
        self.assertEqual(result["status"],"success")
        self.assertEqual(seen["body"]["model"],"free-model")
        self.assertEqual(seen["authorization"],"Bearer test-key")
        self.assertIn(DISCLAIMER,result["brief"])

    def test_gemini_rest_endpoint_is_supported(self):
        import json
        class Response:
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self): return json.dumps({"candidates":[{"content":{"parts":[{"text":"Review summary."}]}}]}).encode()
        seen={}
        def opener(req,timeout=0):
            seen["url"]=req.full_url
            seen["key"]=req.get_header("X-goog-api-key")
            seen["body"]=json.loads(req.data.decode())
            return Response()
        result=generate_brief({"name":"VESSEL B"},api_key="test-key",
            api_url="https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            model="gemini-flash",opener=opener)
        self.assertEqual(result["provider"],"gemini")
        self.assertNotIn("key=",seen["url"])
        self.assertEqual(seen["key"],"test-key")
        self.assertIn("contents",seen["body"])
        self.assertIn(DISCLAIMER,result["brief"])

if __name__=="__main__": unittest.main()
