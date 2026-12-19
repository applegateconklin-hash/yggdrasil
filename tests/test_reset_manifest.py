"""The owner reset classifier is read-only and keeps uncertain files."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.classify_runtime_reset import build
from tools.disposable_world_reset import MARKER, reset
from yggdrasil.store import FileLease
from yggdrasil.world_manager import directory


class ResetManifestTests(unittest.TestCase):
    def test_allowlisted_disposable_world_and_experiment_data_only(self):
        root = r"C:\temp\ygg-disposable"
        names = [r"world.sqlite3", r"world.sqlite3-wal",
                 ".world-manager\\unit\\worlds\\" + "a" * 32 + r"\world.sqlite3",
                 r".test-lab\lab.sqlite3", ".test-lab\\runs\\" + "b" * 32 + r"\status.json",
                 r".test-lab\clearance.key", r"other-project\document.txt"]
        source = {"roots": [root], "files": [{"path": root + "\\" + name,
                   "kind": "file", "bytes": 10} for name in names]}
        report = build(source)
        self.assertFalse(report["deletion_authorized"])
        self.assertEqual(report["counts"]["PROPOSE_DELETE"], 5)
        self.assertEqual(report["counts"]["RETAIN_SECURITY"], 1)
        self.assertEqual(report["counts"]["RETAIN_REVIEW"], 1)
        self.assertEqual(report["entries"][-2]["reason"], "Owner keys or lease infrastructure")

    def test_redirected_path_cannot_be_candidate(self):
        root = r"C:\temp\ygg-disposable"
        source = {"roots": [root], "files": [{"path": root + r"\world.sqlite3",
                  "kind": "redirected", "bytes": None}]}
        self.assertEqual(build(source)["entries"][0]["classification"], "RETAIN_REDIRECT")

    def test_marked_disposable_reset_dry_run_and_confirmed_cleanup(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            base = root / "world.sqlite3"
            base.write_bytes(b"disposable")
            (root / MARKER).write_text("isolated test root", encoding="utf-8")
            (root / "retain.txt").write_text("unrelated", encoding="utf-8")
            manager = directory(base)
            manager.mkdir(parents=True)
            (manager / "catalog.sqlite3").write_bytes(b"disposable registry")
            lab = root / ".test-lab"
            (lab / "runs" / "fixture").mkdir(parents=True)
            (lab / "runs" / "fixture" / "result.json").write_text("{}", encoding="utf-8")
            (lab / "lab.sqlite3").write_bytes(b"disposable index")
            (lab / "clearance.key").write_bytes(b"retain private key")
            self.assertFalse(reset(root)["deleted"])
            self.assertTrue(base.exists())
            self.assertTrue((manager / "catalog.sqlite3").exists())
            lease = FileLease(base.with_suffix(base.suffix + ".lock"))
            try:
                with self.assertRaisesRegex(RuntimeError, "active"):
                    reset(root, confirm=True)
                self.assertTrue(base.exists())
            finally:
                lease.close()
            self.assertTrue(reset(root, confirm=True)["deleted"])
            self.assertFalse(base.exists())
            self.assertFalse(manager.exists())
            self.assertFalse((lab / "runs").exists())
            self.assertFalse((lab / "lab.sqlite3").exists())
            self.assertEqual((lab / "clearance.key").read_bytes(), b"retain private key")
            self.assertEqual((root / "retain.txt").read_text(), "unrelated")


if __name__ == "__main__":
    unittest.main()
