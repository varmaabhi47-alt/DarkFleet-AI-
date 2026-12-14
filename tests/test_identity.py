"""Synthetic-only tests for vessel identity comparison."""
import unittest

from darkfleet.identity import compare_vessels, is_valid_imo, normalize_vessel_name


class VesselIdentityTests(unittest.TestCase):
    def test_imo_check_digit(self):
        self.assertTrue(is_valid_imo("1234567"))
        self.assertFalse(is_valid_imo("1234568"))
        self.assertFalse(is_valid_imo("12345"))

    def test_same_valid_imo_is_strong_match_even_if_name_changed(self):
        result = compare_vessels(
            {"name": "SYNTHETIC OLD NAME", "imo": "1234567"},
            {"name": "SYNTHETIC NEW NAME", "imo": "1234567"},
        )
        self.assertEqual(result["result"], "strong_match")
        self.assertFalse(result["human_review_required"])

    def test_different_valid_imos_are_conflict(self):
        result = compare_vessels(
            {"name": "SYNTHETIC SHIP", "imo": "1234567"},
            {"name": "SYNTHETIC SHIP", "imo": "7654329"},
        )
        self.assertEqual(result["result"], "identifier_conflict")
        self.assertTrue(result["human_review_required"])

    def test_mmsi_match_requires_review(self):
        result = compare_vessels(
            {"name": "SYNTHETIC A", "mmsi": "123456789"},
            {"name": "SYNTHETIC B", "mmsi": "123456789"},
        )
        self.assertEqual(result["result"], "possible_match")
        self.assertTrue(result["human_review_required"])

    def test_name_only_is_low_confidence_candidate(self):
        result = compare_vessels(
            {"name": "Synthetic Vessel"},
            {"name": "SYNTHETIC-VESSEL"},
        )
        self.assertEqual(result["result"], "name_only_candidate")
        self.assertEqual(result["confidence"], "low")
        self.assertTrue(result["human_review_required"])

    def test_name_normalization(self):
        self.assertEqual(normalize_vessel_name("  M/V Synthetic—Vessel "), "m v synthetic vessel")


if __name__ == "__main__":
    unittest.main()
