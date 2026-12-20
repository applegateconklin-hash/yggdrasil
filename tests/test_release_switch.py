import tempfile
import unittest
from pathlib import Path

from tools.release_switch import runtime_digest


class RuntimeDigestTests(unittest.TestCase):
    def make_release(self, root, launcher):
        (root / launcher).write_text("# launcher\n", encoding="utf-8")
        (root / "yggdrasil").mkdir()
        (root / "yggdrasil" / "__main__.py").write_text("pass\n", encoding="utf-8")
        (root / "web").mkdir()
        (root / "web" / "index.html").write_text("<!doctype html>", encoding="utf-8")

    def test_digest_accepts_installed_world_lab_launcher(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_release(root, "Launch-World-Lab.pyw")
            self.assertEqual(len(runtime_digest(root)), 64)

    def test_digest_prefers_unified_launcher_when_both_exist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.make_release(root, "Launch-World-Lab.pyw")
            (root / "Launch-Yggdrasil.pyw").write_text("# unified\n", encoding="utf-8")
            self.assertEqual(len(runtime_digest(root)), 64)

    def test_digest_rejects_missing_launcher(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "yggdrasil").mkdir()
            (root / "yggdrasil" / "__main__.py").write_text("pass\n", encoding="utf-8")
            (root / "web").mkdir()
            (root / "web" / "index.html").write_text("<!doctype html>", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "no recognized YGGDRASIL launcher"):
                runtime_digest(root)


if __name__ == "__main__":
    unittest.main()
