"""Synthetic UN XML fixtures; not real sanctions records."""
import io
import unittest
from darkfleet.sanctions.un_xml import iter_un_consolidated_xml

XML = b"""<?xml version="1.0"?>
<CONSOLIDATED_LIST>
 <INDIVIDUALS><INDIVIDUAL>
  <FIRST_NAME>SYNTHETIC</FIRST_NAME><SECOND_NAME>PERSON</SECOND_NAME>
  <UN_LIST_TYPE>Test Committee</UN_LIST_TYPE><REFERENCE_NUMBER>QDi.TEST</REFERENCE_NUMBER>
  <LISTED_ON>2026-01-01</LISTED_ON>
  <INDIVIDUAL_ALIAS><ALIAS><ALIAS_NAME>SYNTHETIC ALIAS</ALIAS_NAME><QUALITY>Good</QUALITY></ALIAS></INDIVIDUAL_ALIAS>
  <INDIVIDUAL_DOCUMENT><DOCUMENT><TYPE_OF_DOCUMENT>Passport</TYPE_OF_DOCUMENT><NUMBER>TEST-123</NUMBER></DOCUMENT></INDIVIDUAL_DOCUMENT>
 </INDIVIDUAL></INDIVIDUALS>
 <ENTITIES><ENTITY>
  <FIRST_NAME>SYNTHETIC ORGANIZATION</FIRST_NAME><UN_LIST_TYPE>Second Test Committee</UN_LIST_TYPE>
  <REFERENCE_NUMBER>QDe.TEST</REFERENCE_NUMBER>
  <ENTITY_ALIAS><ALIAS><ALIAS_NAME>TEST ORG ALIAS</ALIAS_NAME></ALIAS></ENTITY_ALIAS>
 </ENTITY></ENTITIES>
</CONSOLIDATED_LIST>"""

class UnXmlTests(unittest.TestCase):
    def test_individual_preserves_type_alias_and_committee(self):
        records = list(iter_un_consolidated_xml(io.BytesIO(XML),
            source_url="https://example.invalid/un.xml",
            retrieved_at="2026-01-01T00:00:00+00:00"))
        person = records[0]
        self.assertEqual(person["subject"]["authority_subject_type"], "Individual")
        self.assertEqual(person["subject"]["reference"], "QDi.TEST")
        self.assertEqual(person["designation"]["committees_or_regimes"], ["Test Committee"])
        self.assertEqual(person["subject"]["aliases"][0]["alias_name"], "SYNTHETIC ALIAS")
        self.assertFalse(person["subject"]["is_vessel_designation"])

    def test_entity_is_not_classified_as_ship(self):
        records = list(iter_un_consolidated_xml(io.BytesIO(XML),
            source_url="https://example.invalid/un.xml"))
        entity = records[1]
        self.assertEqual(entity["subject"]["authority_subject_type"], "Entity")
        self.assertEqual(entity["subject"]["reference"], "QDe.TEST")
        self.assertFalse(entity["subject"]["is_vessel_designation"])
        self.assertEqual(entity["subject"]["aliases"][0]["alias_name"], "TEST ORG ALIAS")

if __name__ == "__main__":
    unittest.main()
