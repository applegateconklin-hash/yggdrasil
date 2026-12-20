import threading
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen
from pathlib import Path

from tools.local_api import local_request
from yggdrasil.server import LocalServer


class ResidentComputingNavigationTests(unittest.TestCase):
    root = Path(__file__).resolve().parents[1]

    def setUp(self):
        self.server = LocalServer(0, None)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .05})
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(3)
        self.server.server_close()

    def test_owner_workspace_is_served_and_integrated_admin_links_to_it(self):
        with urlopen(self.server.origin + "/resident-computing/") as response:
            page = response.read().decode("utf-8")
        self.assertIn("Resident computing", page)
        self.assertIn('src="/resident-computing.js"', page)
        self.assertIn('href="/resident-computing.css"', page)
        app = (self.root / "web" / "app.js").read_text(encoding="utf-8")
        self.assertIn('href = "/resident-computing/"', app)

    def test_world_inventory_is_admin_only_and_empty_when_no_world_is_running(self):
        admin = local_request(self.server.origin, "/api/admin/resident-computing/worlds", mode="admin")
        self.assertEqual(admin["contract"], "ResidentComputingHTTPV1")
        self.assertEqual(admin["worlds"], [])
        with self.assertRaises(HTTPError) as denied:
            local_request(self.server.origin, "/api/admin/resident-computing/worlds", mode="visitor")
        self.assertEqual(denied.exception.code, 403)

    def test_non_running_or_invalid_world_cannot_be_inspected(self):
        with self.assertRaises(HTTPError) as denied:
            local_request(self.server.origin,
                "/api/admin/resident-computing/projects?world=not-a-world", mode="admin")
        self.assertEqual(denied.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
