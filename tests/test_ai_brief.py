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

if __name__=="__main__": unittest.main()
