import tempfile
import unittest
import zipfile
from pathlib import Path

from darkfleet.safe_archive import extract_sentinel1_safe_archive
from darkfleet.sar_provenance import build_sentinel1_provenance


class SafeArchiveTests(unittest.TestCase):
    def test_extracts_safe_archive_and_hashes_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); archive=root/"scene.zip"
            with zipfile.ZipFile(archive,"w") as z:
                z.writestr("S1_TEST.SAFE/manifest.safe","<safe/>")
                z.writestr("S1_TEST.SAFE/measurement/test.tiff","data")
            result=extract_sentinel1_safe_archive(archive,root/"out")
            self.assertEqual(result["status"],"extracted_and_manifest_verified")
            self.assertTrue(Path(result["manifest_path"]).is_file())
            self.assertEqual(len(result["archive_sha256"]),64)

    def test_rejects_path_traversal_and_cleans_partial_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); archive=root/"bad.zip"
            with zipfile.ZipFile(archive,"w") as z:
                z.writestr("../escape.txt","bad")
                z.writestr("S1.SAFE/manifest.safe","<safe/>")
            with self.assertRaises(ValueError):
                extract_sentinel1_safe_archive(archive,root/"out")
            self.assertFalse((root/"escape.txt").exists())
            self.assertEqual(list((root/"out").iterdir()),[])

    def test_requires_one_manifest_and_empty_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); archive=root/"no_manifest.zip"
            with zipfile.ZipFile(archive,"w") as z: z.writestr("readme.txt","x")
            with self.assertRaisesRegex(ValueError,"exactly one manifest"):
                extract_sentinel1_safe_archive(archive,root/"out")
            (root/"occupied").mkdir(); (root/"occupied"/"keep").write_text("x")
            with self.assertRaises(FileExistsError):
                extract_sentinel1_safe_archive(archive,root/"occupied")

    def test_size_and_file_count_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); archive=root/"scene.zip"
            with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_STORED) as z:
                z.writestr("S1.SAFE/manifest.safe","<safe/>")
                z.writestr("S1.SAFE/data.bin","123456789")
            with self.assertRaisesRegex(ValueError,"expanded size"):
                extract_sentinel1_safe_archive(archive,root/"out",max_uncompressed_bytes=10)
            with self.assertRaisesRegex(ValueError,"file count"):
                extract_sentinel1_safe_archive(archive,root/"out2",max_files=1)


if __name__ == "__main__":
    unittest.main()
