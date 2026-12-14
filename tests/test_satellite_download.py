"""Tests for authenticated, bounded CDSE product acquisition."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from darkfleet.satellite_download import (
    ODATA_PRODUCTS_URL,
    download_sentinel1_product,
    resolve_product_id,
)


PRODUCT_ID = "1d42f2d3-2456-485f-a93e-92f08bdd5c51"
PRODUCT_NAME = "S1A_IW_GRDH_1SDV_TEST.SAFE"


class FakeResponse:
    def __init__(self, body, headers=None):
        self.body = body
        self.headers = headers or {}
        self.offset = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, size=-1):
        if size < 0:
            size = len(self.body) - self.offset
        result = self.body[self.offset:self.offset + size]
        self.offset += len(result)
        return result


class FakeOpener:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def open(self, request, timeout=None):
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class SatelliteDownloadTests(unittest.TestCase):
    def test_resolves_exact_name_and_uuid(self):
        body = json.dumps({"value": [{
            "Id": PRODUCT_ID, "Name": PRODUCT_NAME,
            "ContentLength": 12, "Checksum": None,
        }]}).encode()
        opener = FakeOpener([FakeResponse(body)])
        result = resolve_product_id(PRODUCT_NAME, opener=opener)
        self.assertEqual(result["id"], PRODUCT_ID)
        self.assertEqual(result["name"], PRODUCT_NAME)
        self.assertIn(ODATA_PRODUCTS_URL, opener.requests[0].full_url)

    def test_rejects_zero_or_multiple_exact_matches(self):
        for rows in ([], [
            {"Id": PRODUCT_ID, "Name": PRODUCT_NAME},
            {"Id": PRODUCT_ID, "Name": PRODUCT_NAME},
        ]):
            opener = FakeOpener([FakeResponse(json.dumps({"value": rows}).encode())])
            with self.assertRaises(ValueError):
                resolve_product_id(PRODUCT_NAME, opener=opener)

    def test_download_streams_hash_and_uses_bearer_header(self):
        payload = b"synthetic-sar-product"
        metadata = FakeResponse(json.dumps({"value": [{
            "Id": PRODUCT_ID, "Name": PRODUCT_NAME,
            "ContentLength": len(payload), "Checksum": None,
        }]}).encode())
        binary = FakeResponse(payload, {"Content-Length": str(len(payload))})
        opener = FakeOpener([metadata, binary])
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "scene.zip"
            result = download_sentinel1_product(
                PRODUCT_NAME, output, access_token="test-token",
                max_bytes=1000, opener=opener,
            )
            self.assertEqual(output.read_bytes(), payload)
            self.assertEqual(result["sha256"], hashlib.sha256(payload).hexdigest())
            self.assertEqual(opener.requests[1].get_header("Authorization"), "Bearer test-token")

    def test_refuses_missing_token_and_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "scene.zip"
            with patch.dict("os.environ", {}, clear=True):
                with self.assertRaises(ValueError):
                    download_sentinel1_product(PRODUCT_NAME, output)
            output.write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                download_sentinel1_product(PRODUCT_NAME, output, access_token="token")
            self.assertEqual(output.read_bytes(), b"keep")

    def test_rejects_declared_oversize_before_download(self):
        metadata = FakeResponse(json.dumps({"value": [{
            "Id": PRODUCT_ID, "Name": PRODUCT_NAME,
            "ContentLength": 5000,
        }]}).encode())
        opener = FakeOpener([metadata])
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):
                download_sentinel1_product(
                    PRODUCT_NAME, Path(directory) / "scene.zip",
                    access_token="token", max_bytes=100, opener=opener,
                )
        self.assertEqual(len(opener.requests), 1)

    def test_removes_partial_file_when_stream_exceeds_limit(self):
        metadata = FakeResponse(json.dumps({"value": [{
            "Id": PRODUCT_ID, "Name": PRODUCT_NAME,
            "ContentLength": None,
        }]}).encode())
        binary = FakeResponse(b"x" * 20)
        opener = FakeOpener([metadata, binary])
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "scene.zip"
            with self.assertRaises(ValueError):
                download_sentinel1_product(
                    PRODUCT_NAME, output, access_token="token",
                    max_bytes=10, opener=opener,
                )
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
