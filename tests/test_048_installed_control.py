"""The legacy control executes the installed source on a schema-18 clone."""

from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import sqlite3
import time
import unittest

from tools.qualify_048_live import make_seed, run_installed_arm, validate_fixture
from tools.qualify_048_migration import extract_old_source
from tools.analyze_048_live import analyze_arm
from tools.release_switch_qualify import ModelFixture


class InstalledControlTests(unittest.TestCase):
    def test_one_decision_uses_installed_runtime_without_changing_seed(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            seed = root / "none-0-seed.sqlite3"
            make_seed(seed, "none", 0)
            validate_fixture(seed, "none")
            before = seed.read_bytes()
            installed = root / "installed-source"
            extract_old_source(installed)
            with ThreadingHTTPServer(("127.0.0.1", 0), ModelFixture) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    client = type("Client", (), {"port": server.server_port})()
                    result = run_installed_arm(seed, root, "none", 0, client,
                                               time.time()+30, 1, installed)
                finally:
                    server.shutdown()
                    thread.join()
            self.assertTrue(result["complete"])
            self.assertEqual(result["accepted_decisions"], 1)
            self.assertEqual(seed.read_bytes(), before)
            analyzed = analyze_arm(root, {"scenario": "none", "trial": 0,
                                          "arm": "A_installed_compatible", **result})
            self.assertEqual(analyzed["wire_requests"], 1)
            self.assertEqual(analyzed["accepted_decisions"], 1)
            with closing(sqlite3.connect(result["database"])) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 18)
                self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='associations'").fetchone())


if __name__ == "__main__":
    unittest.main()
