"""Synthetic-only tests for EU financial-sanctions XML."""
import io
import unittest
from darkfleet.sanctions.eu_xml import iter_eu_financial_sanctions_xml

XML = b"""<?xml version="1.0"?>
<export generationDate="2026-12-14T00:00:00">
 <sanctionEntity euReferenceNumber="EU.TEST.1" logicalId="TEST-1">
  <subjectType>P</subjectType>
  <nameAlias wholeName="SYNTHETIC PERSON" firstName="SYNTHETIC" lastName="PERSON"/>
  <address country="XX"><city>TEST CITY</city></address>
  <birthdate year="1900" circa="true"/>
  <identification identificationType="passport"><number>TEST-ONLY</number></identification>
  <regulation numberTitle="Synthetic Regulation" programme="TEST"/>
  <remark>Synthetic fixture only.</remark>
 </sanctionEntity>
 <sanctionEntity euReferenceNumber="EU.TEST.2" logicalId="TEST-2">
  <subjectType>E</subjectType><nameAlias wholeName="SYNTHETIC COMPANY"/>
  <regulation numberTitle="Another synthetic regulation"/>
 </sanctionEntity>
 <sanctionEntity euReferenceNumber="EU.TEST.3">
  <nameAlias wholeName="UNKNOWN TYPE"/>
 </sanctionEntity>
</export>"""

class EuXmlTests(unittest.TestCase):
    def setUp(self):
        self.records = list(iter_eu_financial_sanctions_xml(
            io.BytesIO(XML), source_url="https://example.invalid/eu.xml",
            retrieved_at="2026-12-14T01:00:00+00:00"))

    def test_explicit_person_and_generation_date(self):
        p = self.records[0]
        self.assertEqual(p["subject"]["authority_subject_type"], "Individual")
        self.assertEqual(p["subject"]["raw_subject_type"], "P")
        self.assertEqual(p["subject"]["eu_reference_number"], "EU.TEST.1")
        self.assertEqual(p["subject"]["name"], "SYNTHETIC PERSON")
        self.assertEqual(p["source_generation_date"], "2026-12-14T00:00:00")

    def test_entity_and_regulation_are_preserved(self):
        e = self.records[1]
        self.assertEqual(e["subject"]["authority_subject_type"], "Entity")
        self.assertEqual(e["subject"]["logical_id"], "TEST-2")
        self.assertTrue(e["designation"]["legal_basis_and_regulations"])

    def test_unknown_type_is_not_guessed(self):
        self.assertEqual(self.records[2]["subject"]["authority_subject_type"], "Unknown")

    def test_financial_list_is_not_misrepresented_as_ship_designations(self):
        for record in self.records:
            self.assertFalse(record["subject"]["is_vessel_designation"])

    def test_raw_structure_and_identifiers_are_retained(self):
        p = self.records[0]
        self.assertEqual(p["raw_source_record"]["tag"], "sanctionEntity")
        self.assertTrue(p["subject"]["identifiers"])
        self.assertEqual(p["source_id"], "eu_consolidated_financial_sanctions")

if __name__ == "__main__":
    unittest.main()
