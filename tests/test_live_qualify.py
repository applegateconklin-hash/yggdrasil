from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
import unittest

from tests.support import MockProvider
from tools.live_qualify import LiveQualification
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class LiveDriverTests(unittest.TestCase):
    def test_driver_uses_v1_routes_catalog_and_a_live_visitor_turn(self):
        with ExitStack() as cleanup:
            path = Path(cleanup.enter_context(TemporaryDirectory()))
            store = Store(path / "disposable.sqlite3", terrain_seed=82)
            with store.transaction() as db:
                state = store.state(db)
                state["config"]["paused"] = True
                store.save(db, state)
            model = MockProvider([{"choice": "awaken", "title": "Ilex", "body": "Fixture resident."}])
            sim = Simulation(store, model, LocalArchive())
            cleanup.callback(sim.stop)
            server = cleanup.enter_context(LocalServer(0, sim))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            cleanup.callback(worker.join, 2)
            cleanup.callback(server.shutdown)
            driver = LiveQualification(server.server_port, path, False)
            self.assertEqual(driver.step()["kind"], "awaken")
            driver.library()
            self.assertTrue(driver.report["checks"]["visitor_browsed_archive_and_read_real_text"])
            driver.navigate("home")
            self.assertTrue(driver.get(mode="visitor")["can_talk"])

            def reply(_system, observation, _schema, _config):
                turn = next(key for key in json.loads(observation)["choices"] if key.startswith("reply:"))
                return {"choice": turn, "body": "I can see you by the hearth."}, {}

            driver.last_presence = time.monotonic() - 10
            driver.renew_presence()
            self.assertLess(time.monotonic() - driver.last_presence, 1)
            model.outputs.append(reply)
            self.assertEqual(driver.reply("Can you see me near the hearth?"), "I can see you by the hearth.")
            self.assertTrue(driver.get(mode="visitor")["controls_visit"])
            last = driver.get("conversation", mode="visitor")["items"][-1]
            self.assertEqual(last["visit"], driver.visit)
            self.assertIsNotNone(last["reply_to"])

    def test_slow_model_inventory_leaves_live_controls_responsive(self):
        with ExitStack() as cleanup:
            path = Path(cleanup.enter_context(TemporaryDirectory()))
            store = Store(path / "disposable.sqlite3")
            model = MockProvider()
            entered, release = Event(), Event()

            def slow_inventory():
                entered.set()
                if not release.wait(6):
                    raise RuntimeError("The test did not release the model inventory request.")
                return {"reachable": True, "models": ["mock:primary"]}

            model.status = slow_inventory
            sim = Simulation(store, model, LocalArchive(), held=True)
            cleanup.callback(sim.stop)
            server = cleanup.enter_context(LocalServer(0, sim))
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            cleanup.callback(worker.join, 2)
            cleanup.callback(server.shutdown)
            driver = LiveQualification(server.server_port, path, False)
            with ThreadPoolExecutor(max_workers=2) as readers:
                blocked = readers.submit(driver.get, "models")
                try:
                    self.assertTrue(entered.wait(3))
                    state = readers.submit(driver.get, mode="observer")
                    self.assertEqual(state.result(timeout=2)["world_runtime"], sim.runtime_id)
                    self.assertFalse(blocked.done())
                finally:
                    release.set()
                self.assertTrue(blocked.result(timeout=2)["reachable"])
