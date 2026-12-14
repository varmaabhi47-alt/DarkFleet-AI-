"""Synthetic fixtures only; these are not real sanctions records."""
import unittest

from darkfleet.sanctions.normalize import normalize_csv_row


class NormalizeTests(unittest.TestCase):
    def test_preserves_source_and_extracts_vessel_identifiers(self):
        record = normalize_csv_row(
            {
                "SDN_Name": "SYNTHETIC TEST VESSEL",
                "SDN_Type": "vessel",
                "Program": "TEST",
                "Remarks": "IMO 1234567; MMSI 123456789",
                "ent_num": "TEST-001",
            },
            source_id="synthetic_test",
            jurisdiction="ZZ",
            source_url="https://example.invalid/test.csv",
            retrieved_at="2026-01-01T00:00:00+00:00",
        )
        self.assertEqual(record["subject"]["imo"], "1234567")
        self.assertEqual(record["subject"]["mmsi"], "123456789")
        self.assertEqual(record["subject"]["authority_subject_type"], "vessel")
        self.assertEqual(record["raw_source_record"]["SDN_Name"], "SYNTHETIC TEST VESSEL")
        self.assertEqual(record["source_id"], "synthetic_test")

    def test_does_not_invent_vessel_type_or_identifiers(self):
        record = normalize_csv_row(
            {"Name": "SYNTHETIC COMPANY", "Type": "Entity"},
            source_id="synthetic_test",
            jurisdiction="ZZ",
            source_url="https://example.invalid/test.csv",
        )
        self.assertEqual(record["subject"]["authority_subject_type"], "Entity")
        self.assertIsNone(record["subject"]["imo"])
        self.assertIsNone(record["subject"]["mmsi"])


if __name__ == "__main__":
    unittest.main()
