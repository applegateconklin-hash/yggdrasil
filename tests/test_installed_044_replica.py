import json
import tempfile
import unittest
from pathlib import Path

from tools.replicate_installed_044 import create_replica


class Installed044ReplicaTests(unittest.TestCase):
    def fixture(self, root):
        for folder in ("yggdrasil", "web", "tools", "data"):
            (root / folder).mkdir()
        (root / "yggdrasil" / "server.py").write_text("pass\n", encoding="utf-8")
        (root / "web" / "index.html").write_text("<main>fixture</main>", encoding="utf-8")
        (root / "tools" / "tool.py").write_text("pass\n", encoding="utf-8")
        (root / "data" / "world.sqlite3").write_bytes(b"PRIVATE FIXTURE MUST NOT COPY")
        (root / "Launch-World-Lab.pyw").write_text(
            'import os\nfrom pathlib import Path\nROOT = Path(__file__).resolve().parent\n'
            'DATA = ROOT / "data" / "world.sqlite3"\nPORT = 8765\nOLLAMA_PORT = 11434\n'
            'ORIGIN = f"http://127.0.0.1:{PORT}"\n', encoding="utf-8")

    def test_replica_excludes_data_and_records_source_hashes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "source"
            replica = Path(temp) / "replica"
            root.mkdir()
            self.fixture(root)
            report = create_replica(root, replica)
            self.assertFalse((replica / "data").exists())
            self.assertNotIn("world.sqlite3", (replica / "replica-manifest.json").read_text())
            self.assertIn("YGGDRASIL_REHEARSAL_DATA", (replica / "Launch-World-Lab.pyw").read_text())
            self.assertEqual(report["kind"], "disposable-code-replica")
            self.assertTrue(all("sha256" in row or "source_sha256" in row for row in report["files"]))

    def test_refuses_existing_destination(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "source"
            root.mkdir()
            self.fixture(root)
            replica = Path(temp) / "replica"
            replica.mkdir()
            with self.assertRaises(FileExistsError):
                create_replica(root, replica)

    def test_refuses_unrecognized_launcher_constants(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "source"
            root.mkdir()
            self.fixture(root)
            p = root / "Launch-World-Lab.pyw"
            p.write_text(p.read_text().replace("PORT = 8765", "PORT = 8877"), encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "constants differ"):
                create_replica(root, Path(temp) / "replica")


if __name__ == "__main__":
    unittest.main()
