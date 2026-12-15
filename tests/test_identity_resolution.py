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


    def test_ofac_vessel_alias_dictionary_and_callsign_are_supported(self):
        vessel={"name":"OCEAN STAR","callsign":"ABCD"}
        sanction={"source_url":"https://ofac.example/record","subject":{
            "authority_subject_type":"Vessel","name":"FORMER NAME",
            "aliases":[{"first_name":"OCEAN","last_name":"STAR"}],"call_sign":"ABCD"}}
        result=match_vessel_to_sanctions(vessel,[sanction],fuzzy_threshold=.8)
        self.assertEqual(result[0]["match_tier"],"fuzzy")
        self.assertIn("name_or_alias",result[0]["matched_fields"])
        self.assertIn("callsign",result[0]["matched_fields"])

    def test_identical_seven_digit_imo_is_exact_but_checksum_warning_is_preserved(self):
        vessel={"imo":"1234568"}
        sanction={"subject":{"authority_subject_type":"Vessel","imo":"1234568"}}
        result=match_vessel_to_sanctions(vessel,[sanction])
        self.assertEqual(result[0]["match_tier"],"review")
        self.assertIn("imo_checksum_invalid",result[0]["matched_fields"])

    def test_person_or_entity_record_with_matching_imo_is_excluded(self):
        vessel={"imo":"1234560"}
        person={"subject":{"authority_subject_type":"Entity","imo":"1234560","name":"SEA EXAMPLE"}}
        self.assertEqual(match_vessel_to_sanctions(vessel,[person]),[])

    def test_formatted_imo_and_mmsi_are_normalized_before_exact_matching(self):
        vessel={"imo":"IMO 1234567","mmsi":"MMSI: 123 456 789"}
        sanction={"subject":{"authority_subject_type":"Vessel",
                            "imo":"IMO-1234567","mmsi":"123456789"}}
        result=match_vessel_to_sanctions(vessel,[sanction])
        self.assertEqual(len(result),1)
        self.assertEqual(result[0]["match_tier"],"exact")
        self.assertEqual(set(result[0]["matched_fields"]),{"imo","mmsi"})

if __name__=="__main__": unittest.main()
