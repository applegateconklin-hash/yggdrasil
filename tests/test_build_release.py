import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from tools.build_release import build


class BuildReleaseTests(unittest.TestCase):
    def test_build_is_reproducible_and_contains_no_world_or_evidence_data(self):
        with tempfile.TemporaryDirectory() as folder:
            first = Path(folder) / "first.zip"
            second = Path(folder) / "second.zip"
            a = build(first, "test-1", "HEAD")
            b = build(second, "test-1", "HEAD")
            self.assertEqual(a["package_sha256"], b["package_sha256"])
            self.assertEqual(first.read_bytes(), second.read_bytes())
            with ZipFile(first) as package:
                names = package.namelist()
                self.assertTrue(any(name.endswith("/Launch-Yggdrasil.pyw") for name in names))
                self.assertTrue(any(name.endswith("/web/style.css") for name in names))
                self.assertTrue(any(name.endswith("/yggdrasil/__main__.py") for name in names))
                self.assertTrue(any(name.endswith("/docs/resident-compute/README.md") for name in names))
                self.assertFalse(any("/tests/" in name or "/evidence/" in name or "/data/" in name
                                     for name in names))
                manifest_name = next(name for name in names if name.endswith("/release.json"))
                manifest = json.loads(package.read(manifest_name))
                self.assertEqual(manifest["source_commit"], a["source_commit"])
                for name, details in manifest["files"].items():
                    payload = package.read(manifest_name.removesuffix("release.json") + name)
                    self.assertEqual(details["bytes"], len(payload))
                    self.assertEqual(details["sha256"], hashlib.sha256(payload).hexdigest())

    def test_refuses_to_overwrite_package(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "existing.zip"
            output.write_bytes(b"owner sentinel")
            with self.assertRaises(FileExistsError):
                build(output, "test-1", "HEAD")
            self.assertEqual(output.read_bytes(), b"owner sentinel")


if __name__ == "__main__":
    unittest.main()
