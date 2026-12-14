""""Synthetic fixtures only; these are not real sanctions records."""
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from darkfleet.sanctions.cli import ingest_csv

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

    def test_current_uk_schema_ship_row_extracts_imo_and_attributes(self):
        record = normalize_uk_row(
            {
                "Unique ID": "UKTEST-NEW-001",
                "Type of entity": "Ship",
                "Name 1": "SYNTHETIC CURRENT-SCHEMA TANKER",
                "IMO number": "7654321",
                "Current believed flag of ship": "Test Flag",
                "Type of ship": "Synthetic tanker",
            },
            source_url="https://example.invalid/uk.csv",
            retrieved_at="2026-01-01T00:00:00+00:00",
        )
        self.assertEqual(record["subject"]["name"], "SYNTHETIC CURRENT-SCHEMA TANKER")
        self.assertEqual(record["subject"]["authority_subject_type"], "Ship")
        self.assertEqual(record["subject"]["imo"], "7654321")
        self.assertEqual(record["subject"]["flag_current_believed"], "Test Flag")

    def test_current_uk_schema_entity_is_not_misclassified_as_ship(self):
        record = normalize_uk_row(
            {
                "Unique ID": "UKTEST-NEW-002",
                "Type of entity": "Entity",
                "Name 1": "SYNTHETIC CURRENT-SCHEMA COMPANY",
                "IMO number": "7654321",
            },
            source_url="https://example.invalid/uk.csv",
        )
        self.assertEqual(record["subject"]["authority_subject_type"], "Entity")
        self.assertIsNone(record["subject"]["imo"])

    def test_uk_csv_ingestion_accepts_current_type_of_entity_header(self):
        csv_text = (
            "Report Date: 14-Dec-2026\\n"
            "Unique ID,Type of entity,Name 1,IMO number,Regime Name\\n"
            "UKTEST-NEW-003,Ship,SYNTHETIC CURRENT-SCHEMA SHIP,7654321,Test Regime\\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "uk.jsonl"
            with patch("darkfleet.sanctions.cli.download_text", return_value=csv_text):
                count = ingest_csv(
                    "uk_sanctions_list", "GB", "https://example.invalid/uk.csv",
                    output, normalizer=normalize_uk_row, skip_report_date=True
                )
            self.assertEqual(count, 1)
            row = __import__("json").loads(output.read_text(encoding="utf-8"))
            self.assertEqual(row["subject"]["authority_subject_type"], "Ship")
            self.assertEqual(row["subject"]["imo"], "7654321")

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

    def test_uk_csv_ingestion_skips_report_date_preamble(self):
        csv_text = (
            "\\n\\ufeffReport Date: 14-Dec-2026\\n"
            '\\ufeff Unique ID ,"Individual, Entity, Ship",Name 6,IMO number,Regime Name\\n'
            "UKTEST-003,Ship,SYNTHETIC TEST TANKER,1234567,Test Regime\\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "uk.jsonl"
            with patch("darkfleet.sanctions.cli.download_text", return_value=csv_text):
                count = ingest_csv("uk_sanctions_list", "GB", "https://example.invalid/uk.csv",
                    output, normalizer=normalize_uk_row, skip_report_date=True)
            self.assertEqual(count, 1)
            row = __import__("json").loads(output.read_text(encoding="utf-8"))
            self.assertEqual(row["subject"]["authority_subject_type"], "Ship")
            self.assertEqual(row["subject"]["imo"], "1234567")

    def test_uk_csv_ingestion_rejects_unexpected_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "uk.jsonl"
            with patch("darkfleet.sanctions.cli.download_text",
                       return_value="Report Date: today\\nwrong,header\\nvalue,here\\n"):
                with self.assertRaisesRegex(ValueError, "supported UKSL schema"):
                    ingest_csv("uk_sanctions_list", "GB", "https://example.invalid/uk.csv",
                        output, normalizer=normalize_uk_row, skip_report_date=True)

if __name__ == "__main__":
    unittest.main()
