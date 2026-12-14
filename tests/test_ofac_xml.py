"""Synthetic XML fixtures only; no real sanctions records."""
import io
import unittest

from darkfleet.sanctions.ofac_xml import iter_ofac_sdn_xml


SYNTHETIC_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<sdnList xmlns="https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/XML">
  <sdnEntry>
    <uid>TEST-UID-1</uid>
    <lastName>SYNTHETIC TEST SHIP</lastName>
    <sdnType>Vessel</sdnType>
    <programList><program>TEST-PROGRAM</program></programList>
    <idList>
      <id><idType>IMO Number</idType><idNumber>1234567</idNumber></id>
      <id><idType>MMSI</idType><idNumber>123456789</idNumber></id>
      <id><idType>Vessel Registration Identification</idType><idNumber>NOT-AN-IMO</idNumber></id>
    </idList>
    <akaList><aka><lastName>SYNTHETIC FORMER NAME</lastName><type>a.k.a.</type><category>strong</category></aka></akaList>
    <vesselInfo>
      <callSign>TESTCALL</callSign>
      <vesselType>Tanker</vesselType>
      <vesselFlag>Test Flag</vesselFlag>
      <tonnage>1000</tonnage>
    </vesselInfo>
  </sdnEntry>
  <sdnEntry>
    <uid>TEST-UID-2</uid>
    <lastName>SYNTHETIC TEST COMPANY</lastName>
    <sdnType>Entity</sdnType>
    <programList><program>TEST-ENTITY-PROGRAM</program></programList>
    <idList><id><idType>IMO Number</idType><idNumber>1234567</idNumber></id></idList>
  </sdnEntry>
</sdnList>
"""


class OfacXmlTests(unittest.TestCase):
    def test_vessel_identifiers_and_details(self):
        records = list(iter_ofac_sdn_xml(
            io.BytesIO(SYNTHETIC_XML),
            source_url="https://example.invalid/synthetic.xml",
            retrieved_at="2026-01-01T00:00:00+00:00",
        ))
        vessel = records[0]
        self.assertEqual(vessel["subject"]["authority_subject_type"], "Vessel")
        self.assertEqual(vessel["subject"]["imo"], "1234567")
        self.assertEqual(vessel["subject"]["mmsi"], "123456789")
        self.assertEqual(vessel["subject"]["flag"], "Test Flag")
        self.assertEqual(vessel["subject"]["call_sign"], "TESTCALL")
        self.assertEqual(vessel["designation"]["programs"], ["TEST-PROGRAM"])
        self.assertEqual(len(vessel["subject"]["aliases"]), 1)

    def test_non_vessel_is_not_given_vessel_identifiers(self):
        records = list(iter_ofac_sdn_xml(
            io.BytesIO(SYNTHETIC_XML),
            source_url="https://example.invalid/synthetic.xml",
        ))
        company = records[1]
        self.assertEqual(company["subject"]["authority_subject_type"], "Entity")
        self.assertIsNone(company["subject"]["imo"])
        self.assertIsNone(company["subject"]["mmsi"])


if __name__ == "__main__":
    unittest.main()
