import tempfile
import threading
import unittest
from urllib.error import HTTPError
from pathlib import Path

from tools.local_api import local_request
from yggdrasil.server import LocalServer, build_information
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from tests.support import MockProvider


class BuildInformationTests(unittest.TestCase):
    def test_release_manifest_returns_only_declared_build_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "release.json").write_text(
                '{"application":"YGGDRASIL","version":"046.07a",'
                '"source_commit":"' + "a" * 40 + '","files":{}}', encoding="utf-8")
            self.assertEqual(build_information(root), {
                "version": "046.07a", "source_revision": "a" * 40,
                "identity_source": "release manifest"})

    def test_local_admin_can_read_build_info_and_visitor_cannot(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(Path(folder) / "world.sqlite3")
            sim = Simulation(store, MockProvider([]), None)
            try:
                with LocalServer(0, sim) as server:
                    worker = threading.Thread(target=server.serve_forever)
                    worker.start()
                    try:
                        admin = local_request(server.origin, "/api/admin/build-info", mode="admin")
                        self.assertIn("source_revision", admin)
                        self.assertIn("version", admin)
                        with self.assertRaises(HTTPError) as denied:
                            local_request(server.origin, "/api/admin/build-info", mode="visitor")
                        self.assertEqual(denied.exception.code, 403)
                    finally:
                        server.shutdown()
                        worker.join(3)
            finally:
                sim.stop()


if __name__ == "__main__":
    unittest.main()
