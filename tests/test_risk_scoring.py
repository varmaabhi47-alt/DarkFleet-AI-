import unittest
from darkfleet.risk_scoring import score_vessel, NOTICE

class RiskScoringTests(unittest.TestCase):
    def test_exact_authority_match_and_loitering_is_explainable(self):
        result=score_vessel("loitering",[{"match_tier":"exact","confidence_score":1.0,"matched_fields":["imo"]}])
        self.assertEqual(result["triage_score"],90)
        self.assertEqual([x["signal"] for x in result["triage_components"]],
            ["exact_imo_or_mmsi_authority_match","GFW_loitering_event"])
        self.assertIn("not a probability",result["triage_score_notice"])

    def test_no_match_event_is_low_priority_not_a_sanctions_finding(self):
        result=score_vessel("encounter",[])
        self.assertEqual(result["triage_score"],10)
        self.assertIn("not a probability",NOTICE)


    def test_ais_gap_is_a_research_signal_not_proof_of_disabling(self):
        result=score_vessel("ais_gap",[])
        self.assertEqual(result["triage_score"],20)
        self.assertEqual(result["triage_components"][0]["signal"],"GFW_AIS_gap_event")
        self.assertIn("not a probability",result["triage_score_notice"])

if __name__=="__main__": unittest.main()
