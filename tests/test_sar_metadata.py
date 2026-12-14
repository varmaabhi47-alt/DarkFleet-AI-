import tempfile
import unittest
from pathlib import Path
from darkfleet.sar_metadata import extract_sentinel1_acquisition_time


class Sentinel1MetadataTests(unittest.TestCase):
    def test_extracts_namespaced_acquisition_start_as_utc(self):
        xml = """<xfdu:XFDU xmlns:xfdu="urn:test"><safe:acquisitionPeriod xmlns:safe="urn:safe"><safe:startTime>2026-01-15T04:32:10+01:00</safe:startTime><safe:stopTime>2026-01-15T04:33:10+01:00</safe:stopTime></safe:acquisitionPeriod></xfdu:XFDU>"""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.safe"
            path.write_text(xml, encoding="utf-8")
            self.assertEqual(extract_sentinel1_acquisition_time(path), "2026-01-15T03:32:10Z")

    def test_rejects_missing_acquisition_period(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.safe"
            path.write_text("<root/>", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "found 0"):
                extract_sentinel1_acquisition_time(path)

    def test_rejects_timezone_naive_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.safe"
            path.write_text("<root><acquisitionPeriod><startTime>2026-01-15T04:32:10</startTime></acquisitionPeriod></root>", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "timezone"):
                extract_sentinel1_acquisition_time(path)

    def test_requires_manifest_safe_filename(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "other.xml"
            path.write_text("<root/>", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "manifest.safe"):
                extract_sentinel1_acquisition_time(path)


if __name__ == "__main__":
    unittest.main()
