"""046-01 adapters exercised against the integrated backend, not donor mocks alone."""

from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from uuid import uuid4

from tests.support import MockProvider, until
from tools.local_api import local_request
from yggdrasil.actions import Rejected
from yggdrasil.desktop import Settings, StartupError, load_settings
from yggdrasil.host_control import Lifecycle, ReceiptBook
from yggdrasil.knowledge import BUILTIN, LocalArchive, load_seed_books
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.watchtower import DeviceAccess, PairingRejected
from yggdrasil.world_manager import WorldManager, checked_path


class ConvergenceTests(unittest.TestCase):
    def test_selected_device_role_namespace_never_expands_ordinary_pairing(self):
        with TemporaryDirectory() as folder:
            ordinary = DeviceAccess(Path(folder) / "ordinary.db", "1" * 32, "https://fixture.example")
            control = DeviceAccess(Path(folder) / "controller.db", "1" * 32, "https://fixture.example",
                                   pairing_modes={"world_control"})
            for role in ("world_control", "admin", "owner"):
                with self.assertRaises(PairingRejected):
                    ordinary.challenge([role])
            for role in ("observer", "admin", "lab"):
                with self.assertRaises(PairingRejected):
                    control.challenge([role])
            self.assertIn("code", control.challenge(["world_control"]))

    def test_opt_in_desktop_control_configuration_preserves_defaults(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text('{}', encoding="utf-8")
            self.assertIsNone(load_settings(path).watchtower_control_port)
            values = {"world_id": "1" * 32, "watchtower_origin": "https://fixture.example",
                      "watchtower_control_port": 8878}
            path.write_text(json.dumps(values), encoding="utf-8")
            self.assertEqual(load_settings(path).watchtower_control_port, 8878)
            for occupied in (8765, 8777, 11434):
                path.write_text(json.dumps(values | {"watchtower_control_port": occupied}), encoding="utf-8")
                with self.assertRaises(StartupError):
                    load_settings(path)

    def test_verified_library_preserved(self):
        books = load_seed_books()
        self.assertEqual(len(books), 100)
        self.assertEqual(set(books), set(BUILTIN))
        retired = {"Light at the Pond", "The Long Arm", "Reading an Old Ledger", "A Question That Changes",
                   "Drawing with Edges", "The Space Between Notes", "After a Leaf Falls", "The Lamplighter's Visitor"}
        self.assertFalse(retired & {book.title for book in books.values()})
        self.assertTrue(all(len(book.body) > 1000 for book in books.values()))

    def test_controller_fresh_receipt_uses_integrated_manager_and_preserves_original(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            base = root / "synthetic.sqlite3"
            with closing(Store(base)) as store, store.transaction() as db:
                state = store.state(db)
                state["config"].update(paused=True, correspondence="portable")
                store.save(db, state)
            with closing(WorldManager(base)) as manager:
                def factory(store):
                    return Simulation(store, MockProvider(), LocalArchive(), held=True)
                sim = manager.start(factory)
                sim.release_hold()
                sim.provider.outputs.append({"choice": "awaken", "title": "Synthetic Original",
                                             "body": "Integration fixture identity."})
                sim.admin("step", {})
                until(lambda: sim.snapshot()["identity"] and not sim.snapshot()["status"]["busy"])
                original_id = sim.store.world_id
                original_identity = sim.snapshot()["identity"]
                with sim.store.lock:
                    records = [tuple(row) for row in sim.store.db.execute("SELECT * FROM artifacts ORDER BY id")]
                with LocalServer(0, sim, ollama_port=1) as server:
                    server.manager = manager
                    server.make_world = factory
                    server.prepare_world = lambda item: None
                    server.attach_world = lambda active, access: setattr(server, "sim", active)
                    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
                    thread.start()
                    try:
                        settings = Settings(port=server.server_port, ollama_port=1, world=base, world_id=original_id)
                        receipts = ReceiptBook(root / "receipts.sqlite3")
                        lifecycle = Lifecycle(settings, receipts)
                        before = lifecycle.state()
                        self.assertEqual(before["instance"], sim.runtime_id)
                        with self.assertRaises(HTTPError) as denied:
                            local_request(server.origin, "/api/admin/shutdown",
                                          {"world": original_id, "revision": "stale"}, mode="admin")
                        self.assertEqual(denied.exception.code, 409)
                        self.assertFalse(server.closing)
                        with self.assertRaises(Rejected):
                            lifecycle.perform("unknown", {}, "device")
                        self.assertFalse(receipts.path.exists())
                        request = {"world": original_id, "instance": before["instance"],
                                   "request_id": str(uuid4()), "confirm": True, "name": "Separate synthetic world"}
                        result = lifecycle.perform("fresh", request, "device")
                        self.assertNotEqual(result["world"], original_id)
                        # Legacy fresh means activate a separate world, not create-only.
                        self.assertFalse(manager.active.paused)
                        self.assertIsNone(manager.active.snapshot()["identity"])
                        self.assertEqual(len(LocalArchive(manager.active.store).browse()), 100)
                        reopened = Lifecycle(settings, ReceiptBook(receipts.path))
                        self.assertTrue(reopened.perform("fresh", request, "device")["replayed"])
                        self.assertEqual(len(manager.describe()["worlds"]), 2)
                        with closing(Store(checked_path(base, manager.find(original_id)), create=False)) as source:
                            state = source.state(source.db)
                            self.assertEqual(state["identity"], original_identity)
                            self.assertEqual(state["config"]["correspondence"], "portable")
                            self.assertEqual([tuple(row) for row in source.db.execute("SELECT * FROM artifacts ORDER BY id")], records)
                    finally:
                        server.shutdown()
                        thread.join(3)


if __name__ == "__main__":
    unittest.main()
