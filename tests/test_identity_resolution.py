import unittest
from darkfleet.identity_resolution import match_vessel_to_sanctions

class IdentityResolutionTests(unittest.TestCase):
    def test_exact_imo_match_is_tier_one(self):
        vessel={"imo":"1234567","name":"SEA EXAMPLE"}
        sanction={"source_url":"https://authority.example/list","subject":{"imo":"1234567","name":"SEA EXAMPLE","authority_subject_type":"Ship"}}
        result=match_vessel_to_sanctions(vessel,[sanction])
        self.assertEqual(result[0]["match_tier"],"exact")
        self.assertEqual(result[0]["confidence_score"],1.0)
        self.assertIn("imo",result[0]["matched_fields"])

    def test_fuzzy_ship_name_is_review_candidate(self):
        vessel={"name":"OCEAN TRADER II","callsign":"ABCD"}
        sanction={"source_url":"https://authority.example/ship","subject":{"name":"OCEAN TRADER 2","authority_subject_type":"Ship","previous_flags":"PAN"}}
        result=match_vessel_to_sanctions(vessel,[sanction],fuzzy_threshold=.8)
        self.assertEqual(result[0]["match_tier"],"fuzzy")
        self.assertTrue(result[0]["human_review_required"])

    def test_fuzzy_person_record_is_not_promoted_to_vessel_match(self):
        vessel={"name":"SEA STAR"}
        person={"subject":{"name":"SEA STAR","authority_subject_type":"Individual"}}
        self.assertEqual(match_vessel_to_sanctions(vessel,[person]),[])

if __name__=="__main__": unittest.main()
