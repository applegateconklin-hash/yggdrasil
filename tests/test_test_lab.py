"""Disposable Test Lab functional and access boundary checks."""

from contextlib import closing
from hashlib import sha256
import http.client
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import patch

from yggdrasil.test_lab import TestLab, validate_config
from yggdrasil.server import LocalServer, WatchtowerServer
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.watchtower import DeviceAccess
from tests.support import MockProvider
from tools.test_lab_worker import Control


def config():
    switches = dict.fromkeys(("memory", "working", "procedural", "curiosity", "interests",
                              "intentions", "learning"), False)
    return {"name": "Fixture comparison", "model": "mock:fixture", "device": "mock",
            "cpu_threads": 8, "context": 4096, "tokens": 640, "temperature": .65,
            "thinking": False, "decisions": 3, "fixture": "fresh", "speed": "fast",
            "arms": [{"name": name, "opportunities": True, "habituation": False,
                      "cognitive": switches.copy()} for name in ("A", "B")]}


class TestLabTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.lab = TestLab(self.root / "lab", mock_enabled=True)

    def test_validation_rejects_unavailable_or_unsafe_options(self):
        sample = config()
        with self.assertRaisesRegex(ValueError, "available"):
            validate_config(sample)
        sample["arms"][0]["habituation"] = True
        with self.assertRaisesRegex(ValueError, "unavailable"):
            validate_config(sample, mock_enabled=True)
        sample["arms"][0]["habituation"] = False
        sample["model"] = "https://remote.example/model"
        with self.assertRaisesRegex(ValueError, "installed local"):
            validate_config(sample, mock_enabled=True)

    def test_two_arm_mock_run_replay_exports_and_fixture_preservation(self):
        saved = self.lab.save({"config": config()})
        duplicate = self.lab.duplicate({"id": saved["id"]})
        self.assertNotEqual(saved["id"], duplicate["id"])
        self.assertEqual(len(self.lab.configs()), 2)
        request = {"config_id": saved["id"], "request_id": "1" * 32}
        run = self.lab.start(request)
        self.assertEqual(self.lab.start(request), {"id": run["id"], "duplicate": True})
        with self.assertRaisesRegex(ValueError, "already running"):
            self.lab.start({"config_id": saved["id"], "request_id": "2" * 32})
        self.lab.process.wait(timeout=30)
        state = self.lab.status(run["id"])
        self.assertEqual(state["state"], "COMPLETE")
        self.assertEqual(state["current_arm"], 2)
        self.assertEqual(state["completed"], 3)
        self.assertEqual([arm["qualified"] for arm in state["arms"]], [3, 3])
        self.assertEqual(len({arm["fixture_sha256"] for arm in state["arms"]}), 1)
        for index in (1, 2):
            self.assertEqual(len(self.lab.actions(run["id"], index)["actions"]), 3)
            for name in ("actions.csv", "actions.jsonl", "inference.jsonl", "result.json"):
                self.assertTrue(self.lab.export(run["id"], f"arm-{index}/{name}").is_file())
        for name in ("results.json", "report.md", "status.json", "sha256.json"):
            self.assertTrue(self.lab.export(run["id"], name).is_file())
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.lab.export(run["id"], "../world.sqlite3")
        manifest = json.loads(self.lab.export(run["id"], "sha256.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest)
        self.assertFalse((self.root / "world.sqlite3").exists())

    def test_cancel_keeps_partial_actions_and_releases_worker(self):
        sample = config()
        sample["speed"] = "fast"
        sample["decisions"] = 50
        sample["arms"] = sample["arms"][:1]
        saved = self.lab.save({"config": sample})
        gate = self.root / "fixture-gate"
        with patch.dict(os.environ, {"YGG_TEST_LAB_FIXTURE_GATE": str(gate)}):
            run = self.lab.start({"config_id": saved["id"], "request_id": "c" * 32})
        def stop_worker_if_needed():
            if self.lab.process.poll() is None:
                self.lab.process.terminate()
                self.lab.process.wait(timeout=5)
        self.addCleanup(stop_worker_if_needed)
        deadline = time.monotonic() + 8
        while not gate.with_suffix(".ready").is_file() and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(gate.with_suffix(".ready").is_file())
        self.assertGreaterEqual(self.lab.status(run["id"]).get("completed", 0), 1)
        self.lab.control(run["id"], "pause")
        self.assertEqual(self.lab.status(run["id"])["state"], "running")
        gate.with_suffix(".release").write_text("continue\n", encoding="ascii")
        while self.lab.status(run["id"])["state"] != "paused" and time.monotonic() < deadline:
            time.sleep(.05)
        self.assertEqual(self.lab.status(run["id"])["state"], "paused")
        self.assertEqual(self.lab.status(run["id"])["completed"], 2)
        self.lab.control(run["id"], "cancel")
        self.lab.process.wait(timeout=8)
        self.assertEqual(self.lab.status(run["id"])["state"], "CANCELLED")
        self.assertEqual(len(self.lab.actions(run["id"], 1)["actions"]), 2)
        self.assertTrue(self.lab.export(run["id"], "arm-1/actions.csv").is_file())
        self.assertFalse(self.lab.worker_busy())

    def test_pause_and_resume_release_the_controlled_cycle(self):
        run = self.root / "control-fixture"
        run.mkdir()
        command = run / "control.json"
        command.write_text('{"command":"pause"}', encoding="utf-8")
        control = Control(run, {"state": "running"}, time.time() + 8)
        worker = Thread(target=control.before_cycle, args=(None, "fast"))
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(command.write_text, '{"command":"resume"}', encoding="utf-8")
        deadline = time.monotonic() + 3
        while not (run / "status.json").is_file() and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(json.loads((run / "status.json").read_text(encoding="utf-8"))["state"], "paused")
        command.write_text('{"command":"resume"}', encoding="utf-8")
        worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(control.status["state"], "running")

    def test_emergency_stop_retains_flushed_partial_trace(self):
        sample = config()
        sample["decisions"] = 50
        sample["arms"] = sample["arms"][:1]
        saved = self.lab.save({"config": sample})
        gate = self.root / "emergency-gate"
        with patch.dict(os.environ, {"YGG_TEST_LAB_FIXTURE_GATE": str(gate)}):
            run = self.lab.start({"config_id": saved["id"], "request_id": "f" * 32})
        def stop_worker_if_needed():
            if self.lab.process.poll() is None:
                self.lab.process.terminate()
                self.lab.process.wait(timeout=5)
        self.addCleanup(stop_worker_if_needed)
        deadline = time.monotonic() + 8
        while not gate.with_suffix(".ready").is_file() and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(gate.with_suffix(".ready").is_file())
        self.lab.control(run["id"], "emergency-stop")
        self.lab.process.wait(timeout=5)
        self.assertEqual(self.lab.status(run["id"])["state"], "INTERRUPTED")
        self.assertGreaterEqual(len(self.lab.actions(run["id"], 1)["actions"]), 1)
        self.assertFalse(self.lab.worker_busy())

    def test_completed_run_is_a_verified_saved_disposable_fixture(self):
        first = self.lab.save({"config": config()})
        original = self.lab.start({"config_id": first["id"], "request_id": "d" * 32})["id"]
        self.lab.process.wait(timeout=30)
        source = self.lab.root / "runs" / original / "fixture.sqlite3"
        before = sha256(source.read_bytes()).hexdigest()
        self.assertIn("saved:" + original, self.lab.capabilities()["fixtures"])
        replay = config()
        replay["fixture"] = "saved:" + original
        replay["decisions"] = 1
        replay["arms"] = replay["arms"][:1]
        second = self.lab.save({"config": replay})
        run = self.lab.start({"config_id": second["id"], "request_id": "e" * 32})["id"]
        self.lab.process.wait(timeout=30)
        self.assertEqual(self.lab.status(run)["state"], "COMPLETE")
        self.assertEqual(sha256(source.read_bytes()).hexdigest(), before)

    def test_http_access_requires_local_admin_or_separate_phone_grant(self):
        store = Store(self.root / "production-fixture.sqlite3")
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["paused"] = True
            store.save(db, state)
        sim = Simulation(store, MockProvider(), LocalArchive())
        self.addCleanup(sim.stop)
        access = DeviceAccess(self.root / "devices.sqlite3", store.world_id,
                              "https://private-fixture.example")
        local = LocalServer(0, sim, test_lab=self.lab)
        remote = WatchtowerServer(0, sim, access, test_lab=self.lab)
        for server in (local, remote):
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
            thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(thread.join, 2)
            self.addCleanup(server.shutdown)

        def request(server, path, body=None, headers=None):
            defaults = ({"Origin": f"http://127.0.0.1:{server.server_port}",
                         "Content-Type": "application/json"} if body is not None and server is local else {})
            with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as connection:
                connection.request("GET" if body is None else "POST", path,
                                   None if body is None else json.dumps(body), defaults | (headers or {}))
                with connection.getresponse() as response:
                    data = response.read()
                    return response.status, json.loads(data) if data else {}

        self.assertEqual(request(local, "/api/test-lab/configs")[0], 401)
        self.assertEqual(request(remote, "/api/test-lab/configs",
                                 headers={"Host": "private-fixture.example",
                                          "Origin": "https://private-fixture.example"})[0], 401)
        status, observer = request(local, "/api/session", {"mode": "observer"},
                                   {"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        header = {"Authorization": "Bearer " + observer["token"]}
        self.assertEqual(request(local, "/api/test-lab/configs", headers=header)[0], 403)
        status, admin = request(local, "/api/session", {"mode": "admin"},
                                {"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        header = {"Authorization": "Bearer " + admin["token"]}
        self.assertEqual(request(local, "/api/test-lab/configs", headers=header)[0], 200)
        self.assertEqual(request(local, "/api/test-lab/export/" + "a" * 32 + "/missing.json",
                                 headers=header)[0], 400)


if __name__ == "__main__":
    unittest.main()
