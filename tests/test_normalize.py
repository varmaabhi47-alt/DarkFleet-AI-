"""Synthetic fixtures only; these are not real sanctions records."""
import unittest\nimport tempfile\nfrom pathlib import Path\nfrom unittest.mock import patch\nfrom darkfleet.sanctions.cli import ingest_csv

from darkfleet.sanctions.normalize import normalize_csv_row, normalize_uk_row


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

    def test_uk_ship_row_extracts_imo_and_ship_attributes(self):
        record = normalize_uk_row(
            {
                "Unique ID": "UKTEST-001",
                "Name 6": "SYNTHETIC TEST SHIP",
                "Individual, Entity, Ship": "Ship",
                "Regime Name": "Synthetic Test Regime",
                "IMO number": "1234567",
                "Current believed flag of ship": "Test Flag",
                "Type of ship": "Synthetic tanker",
                "Date Designated": "01/01/2026",
            },
            source_url="https://example.invalid/uk.csv",
            retrieved_at="2026-01-01T00:00:00+00:00",
        )
        self.assertEqual(record["subject"]["name"], "SYNTHETIC TEST SHIP")
        self.assertEqual(record["subject"]["authority_subject_type"], "Ship")
        self.assertEqual(record["subject"]["imo"], "1234567")
        self.assertEqual(record["subject"]["flag_current_believed"], "Test Flag")
        self.assertEqual(record["subject"]["vessel_type"], "Synthetic tanker")
        self.assertEqual(record["designation"]["reference"], "UKTEST-001")

    def test_uk_company_is_not_misclassified_as_ship(self):
        record = normalize_uk_row(
            {
                "Unique ID": "UKTEST-002",
                "Name 6": "SYNTHETIC TEST COMPANY",
                "Individual, Entity, Ship": "Entity",
                "IMO number": "",
            },
            source_url="https://example.invalid/uk.csv",
        )
        self.assertEqual(record["subject"]["authority_subject_type"], "Entity")
        self.assertIsNone(record["subject"]["imo"])
        self.assertIsNone(record["subject"]["vessel_type"])

    def test_generic_normalizer_does_not_invent_identifiers(self):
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
