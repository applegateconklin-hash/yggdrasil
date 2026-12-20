"""Authenticated owner computer routes and separate public-game execution."""
from pathlib import Path
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError

from resident_compute.runtime import WasiRuntime
from tests.support import MockProvider
from tools.local_api import local_request
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world_types import normalize_configuration


ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "resident_compute" / ".runtime"
RUNTIME = WasiRuntime(None, ASSETS / "python-wasi/python.wasm", ASSETS / "python-wasi/lib")


class ResidentComputingHTTPTests(unittest.TestCase):
    def setUp(self):
        if not RUNTIME.available():
            self.skipTest("Pinned CPython-WASI assets are not bootstrapped in this checkout")
        self.temp = tempfile.TemporaryDirectory(prefix="ygg-owner-compute-http-")
        self.addCleanup(self.temp.cleanup)
        config = normalize_configuration({"laboratory_mode": True, "computing_enabled": True},
            world_type="GINNUNGAGAP", preset="VOID", seed=460606)
        store = Store(Path(self.temp.name) / "world.sqlite3", terrain_seed=460606,
                      world_type="GINNUNGAGAP", environment_preset="VOID", world_configuration=config)
        self.sim = Simulation(store, MockProvider(), LocalArchive(), held=True, compute_runtime=RUNTIME,
                              installation_id="synthetic-http-integration")
        self.addCleanup(self.sim.stop)
        self.server = LocalServer(0, self.sim)
        self.addCleanup(self.server.server_close)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .05})
        self.thread.start()
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)

    def session(self, mode):
        result = local_request(self.server.origin, "/api/session", {"mode": mode})
        return "Bearer " + result["token"]

    def api(self, token, path, payload=None):
        headers = {"Authorization": token} if token else {}
        return local_request(self.server.origin, path, payload, headers)

    def post_action(self, token, operation, arguments):
        return self.api(token, "/api/admin/resident-computing/action", {
            "world": self.sim.store.world_id, "operation": operation, "arguments": arguments})

    def test_admin_inspection_and_separate_owner_play_preserve_resident_project(self):
        computer = self.sim.computer
        project = computer.dispatch("project_create", {"name": "lantern-game"}, "http-project")
        project_id = project["result"]["project_id"]
        source = "name = input('Name? ')\nprint('Lantern welcomes ' + name)\nopen('save-owner.json', 'w').write(name)\n"
        computer.dispatch("file_create", {"project_id": project_id, "path": "main.py", "text": source},
                          "http-source")
        revision = computer.dispatch("revision_save", {"project_id": project_id, "label": "first"},
                                     "http-revision")["result"]["revision_id"]
        original_hash = computer.adapter.project_hash(project_id)

        observer = self.session("observer")
        with self.assertRaises(HTTPError) as denied:
            self.api(observer, "/api/admin/resident-computing/worlds")
        self.assertEqual(denied.exception.code, 403)

        owner = self.session("admin")
        worlds = self.api(owner, "/api/admin/resident-computing/worlds")
        self.assertEqual(worlds["contract"], "ResidentComputingHTTPV1")
        self.assertEqual(worlds["worlds"][0]["world_id"], self.sim.store.world_id)
        projects = self.api(owner, f"/api/admin/resident-computing/projects?world={self.sim.store.world_id}")
        self.assertEqual(projects["projects"][0]["id"], project_id)
        facts = self.api(owner,
            f"/api/admin/resident-computing/project?world={self.sim.store.world_id}&project={project_id}")
        self.assertEqual(facts["project"]["project"]["name"], "lantern-game")
        excerpt = self.api(owner,
            f"/api/admin/resident-computing/source?world={self.sim.store.world_id}&project={project_id}&path=main.py&start=1&end=3")
        self.assertEqual(excerpt["excerpt"]["text"], source)

        publication = self.post_action(owner, "publish", {"project_id": project_id, "revision_id": revision})
        self.assertTrue(publication["result"]["published"])
        started = self.post_action(owner, "start", {"project_id": project_id, "revision_id": revision})
        owner_session = started["result"]["session_id"]
        owner_gateway = computer.owner_games
        owner_environment = owner_gateway.bridge._session(owner_session)[0]
        self.assertNotEqual(owner_environment.meta["environment_id"], computer.adapter.meta["environment_id"])
        self.assertEqual(owner_environment.project_hash(owner_gateway.bridge._session(owner_session)[1]), original_hash)
        run = self.post_action(owner, "run", {"session_id": owner_session})["result"]
        execution = run["execution_id"]
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            status = self.post_action(owner, "status", {"session_id": owner_session,
                "execution_id": execution})["result"]["state"]
            if status == "waiting_for_input":
                break
            time.sleep(.02)
        self.assertEqual(status, "waiting_for_input")
        self.post_action(owner, "input", {"session_id": owner_session, "execution_id": execution, "text": "Matthew"})
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            status = self.post_action(owner, "status", {"session_id": owner_session,
                "execution_id": execution})["result"]["state"]
            if status == "completed":
                break
            time.sleep(.02)
        self.assertEqual(status, "completed")
        output = self.post_action(owner, "output", {"session_id": owner_session, "execution_id": execution})
        self.assertIn("Lantern welcomes Matthew", "".join(item["text"] for item in output["result"]["events"]))
        saved = self.post_action(owner, "save", {"session_id": owner_session, "execution_id": execution,
                                                  "path": "save-owner.json"})
        self.assertTrue(saved["result"]["saved"])

        second_owner = self.session("admin")
        with self.assertRaises(HTTPError) as denied_owner:
            self.api(second_owner, "/api/admin/resident-computing/action", {
                "world": self.sim.store.world_id, "operation": "status",
                "arguments": {"session_id": owner_session, "execution_id": execution}})
        self.assertEqual(denied_owner.exception.code, 403)
        self.assertEqual(computer.adapter.project_hash(project_id), original_hash)
        self.assertEqual(computer.adapter.read_file(computer.adapter.context("verify-original-save"),
                                                    project_id, "main.py")["text"], source)
        self.post_action(owner, "end", {"session_id": owner_session})


if __name__ == "__main__":
    unittest.main()
