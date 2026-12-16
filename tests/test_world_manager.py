from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from tests.support import MockProvider, until
from tools.local_api import local_request
from yggdrasil.actions import Rejected, offer
from yggdrasil import making
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.watchtower import DeviceAccess
from yggdrasil.world_manager import WorldManager, checked_path, selected_world
from yggdrasil.welcome_trail import NOTES


class ManagedWorldsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name) / "owner-fixture.sqlite3"
        with closing(Store(self.base)) as store, store.transaction() as db:
            original = store.state(db)
            original["config"].update(paused=True, retries=0)
            store.save(db, original)
            self.base_id = store.world_id
        self.manager = WorldManager(self.base, self.base_id)
        self.addCleanup(self.manager.close)
        self.injected_failure = None
        self.providers = {}
        self.active = self.manager.start(self.make_world)
        self.active.release_hold()
        self.step({"choice": "awaken", "title": "Alder", "body": "I live near the crossing."})
        self.step({"choice": "write", "title": "Before", "body": "Historical writing."})

    def make_world(self, store):
        if self.injected_failure == store.world_id:
            raise RuntimeError("Synthetic startup interruption.")
        provider = MockProvider()
        self.providers[store.world_id] = provider
        return Simulation(store, provider, LocalArchive(), held=True)

    def attach(self, simulation, access):
        self.active = simulation

    def execute(self, action, **fields):
        identity = {"world": self.active.store.world_id, "revision": self.active.runtime_id}
        return self.manager.execute(action, identity | fields, self.make_world, lambda world: None, self.attach)

    def step(self, proposal):
        provider = self.providers[self.active.store.world_id]
        provider.outputs.append(proposal)
        before = len(provider.calls)
        self.active.admin("step", {})
        until(lambda: len(provider.calls) > before and not self.active.snapshot()["status"]["busy"])

    def historical(self, simulation=None):
        sim = simulation or self.active
        with sim.store.lock:
            return {table: [tuple(row) for row in sim.store.db.execute(f"SELECT * FROM {table} ORDER BY 1")]
                    for table in ("artifacts", "memories", "decisions", "messages")}

    def test_optional_owner_welcome_trail_is_local_readable_and_persistent(self):
        before = self.historical()
        with self.active.store.lock:
            self.assertEqual(self.active.store.db.execute("SELECT count(*) FROM world_items").fetchone()[0], 0)
        with self.assertRaises(Rejected):
            self.execute("create", name="Invalid trail", welcome_trail="yes")
        created = self.execute("create", name="New world with notes", welcome_trail=True)["created"]
        with closing(Store(checked_path(self.base, self.manager.find(created)), create=False)) as saved:
            self.assertIsNone(saved.state(saved.db)["identity"])
            self.assertEqual(saved.state(saved.db)["config"]["welcome_trail"], True)
            self.assertEqual(saved.db.execute("SELECT count(*) FROM world_items").fetchone()[0], 0)
        self.assertEqual(before, self.historical())
        self.execute("switch", target=created)
        self.active.admin("pause", {})
        until(lambda: not self.active.snapshot()["status"]["busy"])
        self.step({"choice": "awaken", "title": "New resident", "body": "I am beginning here."})
        self.assertEqual({item["id"] for item in self.active.snapshot()["world_items"]
                          if item["kind"] == "note"}, {"welcome-trail-home"})
        with self.active.store.lock:
            db = self.active.store.db
            store = self.active.store
            self.assertEqual([(row["id"], row["text"]) for row in db.execute(
                "SELECT id,text FROM world_items ORDER BY rowid")],
                [(f"welcome-trail-{place}", body) for place, _, body in NOTES])
            state = store.state(db)
            state["visitor"].update(x=895, y=228, active=True)
            self.assertEqual({item["id"] for item in making.visible_items(db, state, "visitor")
                              if item["kind"] == "note"}, {"welcome-trail-library"})
            for place, _, _ in NOTES:
                state["place"] = place
                choices = offer(state, db, store, self.active.archive, self.active.habitat,
                                self.active.presence, self.active.research)
                visible = {key for key in choices if key.startswith("read_note:welcome-trail-")}
                self.assertEqual(visible, {f"read_note:welcome-trail-{place}"})
        self.step({"choice": "read_note:welcome-trail-home"})
        self.assertEqual(self.active.store.db.execute(
            "SELECT count(*) FROM events WHERE kind='read_note'").fetchone()[0], 1)
        self.execute("restart")
        with self.active.store.lock:
            self.assertEqual(self.active.store.db.execute(
                "SELECT count(*) FROM world_items WHERE id LIKE 'welcome-trail-%'").fetchone()[0], len(NOTES))
            self.assertEqual(self.active.store.db.execute(
                "SELECT count(*) FROM events WHERE kind='read_note'").fetchone()[0], 1)
        with closing(Store(self.base, create=False, expected_world=self.base_id)) as original:
            self.assertEqual([tuple(row) for row in original.db.execute("SELECT * FROM world_items")], [])
            for table, rows in before.items():
                self.assertEqual([tuple(row) for row in original.db.execute(f"SELECT * FROM {table} ORDER BY 1")], rows)

    def test_fresh_without_opt_in_has_no_trail(self):
        self.execute("fresh", name="No welcome notes", terrain="reuse", confirm=True)
        with self.active.store.lock:
            self.assertNotIn("welcome_trail", self.active.store.state(self.active.store.db)["config"])
            self.assertEqual(self.active.store.db.execute("SELECT count(*) FROM world_items").fetchone()[0], 0)

    def test_fresh_with_trail_keeps_original_world_and_awaits_awakening(self):
        before = self.historical()
        self.execute("fresh", name="A new trail world", terrain="reuse", confirm=True, welcome_trail=True)
        self.assertNotEqual(self.active.store.world_id, self.base_id)
        with self.active.store.lock:
            self.assertIsNone(self.active.store.state(self.active.store.db)["identity"])
            self.assertEqual(self.active.store.db.execute("SELECT count(*) FROM world_items").fetchone()[0], 0)
        self.active.admin("pause", {})
        until(lambda: not self.active.snapshot()["status"]["busy"])
        self.step({"choice": "awaken", "title": "Trail resident", "body": "I begin at the Hearth."})
        with self.active.store.lock:
            self.assertEqual(self.active.store.db.execute(
                "SELECT count(*) FROM world_items WHERE id LIKE 'welcome-trail-%'").fetchone()[0], len(NOTES))
        with closing(Store(self.base, create=False, expected_world=self.base_id)) as original:
            for table, rows in before.items():
                self.assertEqual([tuple(row) for row in original.db.execute(f"SELECT * FROM {table} ORDER BY 1")], rows)

    def test_fresh_awakening_carries_imported_library_and_inference_settings(self):
        work = self.active.steward("library", {"title": "An Imported Reader", "subject": "Literature",
            "body": "The owner provided this fixture.", "provenance": "Synthetic fixture", "license": "Original"})["id"]
        original = self.active.store
        self.step({"choice": "search", "body": "An Imported Reader"})
        self.step({"choice": f"read:{work}"})
        self.step({"choice": f"bookmark:{work}"})
        with original.transaction() as db:
            state = original.state(db)
            state["config"].update(local_imports_only=True, context=8192, tokens=1600, archive_only=False)
            original.save(db, state)
        baseline = self.historical()
        self.execute("fresh", name="New imported library world", terrain="reuse", confirm=True)
        self.assertNotEqual(self.active.store.world_id, self.base_id)
        with self.active.store.lock:
            state = self.active.store.state(self.active.store.db)
            self.assertEqual((state["config"]["context"], state["config"]["tokens"]), (8192, 1600))
            self.assertIsNone(state["identity"])
            self.assertFalse(state["recent_readings"])
            self.assertEqual(self.active.store.db.execute("SELECT count(*) FROM reading_progress").fetchone()[0], 0)
        self.assertEqual([book["id"] for book in self.active.archive.browse()], [work])
        self.assertIsNone(self.active.archive.read("book-moth"))
        with closing(Store(self.base, create=False, expected_world=self.base_id)) as preserved:
            for table, rows in baseline.items():
                self.assertEqual([tuple(row) for row in preserved.db.execute(f"SELECT * FROM {table} ORDER BY 1")], rows)

    def test_restart_checkpoints_and_lineage_rejection(self):
        original = self.active
        saved_history = self.historical()
        saved = self.execute("checkpoint", name="First observations")
        checkpoint = saved["checkpoint"]
        meta = saved["checkpoints"][0]
        self.assertEqual(meta["resident"], "Alder")
        self.assertEqual(meta["name"], "First observations")
        self.assertTrue(meta["created"])
        result = self.execute("restart")
        self.assertEqual(result["cutover"], "restart")
        self.assertTrue(original.closed)
        self.assertFalse(original.worker.is_alive())
        self.assertIsNot(original, self.active)
        self.assertEqual(self.historical(), saved_history)
        self.step({"choice": "write", "title": "After", "body": "Preserve in the safety checkpoint."})
        with self.assertRaisesRegex(Rejected, "explicitly"):
            self.execute("restore", checkpoint=checkpoint)
        path = self.active.store.backups / (checkpoint + ".sqlite3")
        other = self.execute("create", name="Unrelated")["created"]
        other_path = checked_path(self.base, self.manager.find(other))
        original_bytes = path.read_bytes()
        with closing(sqlite3.connect(other_path)) as unsafe, closing(sqlite3.connect(path)) as out:
            unsafe.backup(out)
        with self.assertRaisesRegex(Rejected, "verification"):
            self.execute("restore", checkpoint=checkpoint, confirm=True)
        path.write_bytes(original_bytes)
        result = self.execute("restore", checkpoint=checkpoint, confirm=True)
        self.assertEqual(result["cutover"], "restore")
        self.assertEqual(self.historical(), saved_history)
        saved_before = self.active.store.backups / (result["pre_restore"] + ".sqlite3")
        with closing(sqlite3.connect(saved_before)) as verifier:
            self.assertEqual(verifier.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertIsNotNone(verifier.execute("SELECT 1 FROM artifacts WHERE title='After'").fetchone())
        with self.assertRaisesRegex(Rejected, "name already exists"):
            self.execute("rename", name="Unrelated")

    def test_independent_creation_fresh_archive_and_persistent_selection(self):
        original_history = self.historical()
        seed = self.manager.describe()["terrain_seed"]
        world = self.execute("create", name="Second world", terrain="custom", seed=1742)["created"]
        self.assertEqual(self.manager.selection().id, self.base_id)
        self.assertEqual(self.historical(), original_history)
        alternate = self.manager.find(world)
        with closing(sqlite3.connect(checked_path(self.base, alternate))) as db:
            self.assertEqual(db.execute("SELECT seed FROM region").fetchone()[0], 1742)
            self.assertIsNone(db.execute("SELECT json_extract(state,'$.identity') FROM world").fetchone()[0])
        with self.assertRaisesRegex(Rejected, "explicitly"):
            self.execute("fresh", name="Fresh beginning", terrain="reuse")
        fresh = self.execute("fresh", name="Fresh beginning", terrain="reuse", confirm=True)
        self.assertEqual(fresh["cutover"], "fresh")
        self.assertEqual(fresh["terrain_seed"], seed)
        self.assertIsNotNone(next(row for row in fresh["worlds"] if row["id"] == self.base_id)["archived"])
        selected = fresh["current"]
        self.assertNotEqual(selected, self.base_id)
        self.assertIsNone(self.active.snapshot()["identity"])
        self.assertEqual(self.historical(), {key: [] for key in original_history})
        self.active.admin("pause", {})
        until(lambda: not self.active.snapshot()["status"]["busy"])
        self.step({"choice": "awaken", "title": "Willow", "body": "I just arrived."})
        self.execute("switch", target=self.base_id)
        self.assertEqual(self.active.snapshot()["identity"]["name"], "Alder")
        self.assertEqual(self.historical(), original_history)
        self.execute("switch", target=selected)
        self.assertEqual(self.active.snapshot()["identity"]["name"], "Willow")
        expected_path = checked_path(self.base, self.manager.find(selected))
        self.assertEqual(selected_world(self.base, self.base_id), (expected_path, selected))
        self.manager.close()
        reopened = WorldManager(self.base, self.base_id)
        try:
            reopened.start(self.make_world)
            self.assertEqual(reopened.active.store.world_id, selected)
            self.assertEqual(reopened.active.snapshot()["identity"]["name"], "Willow")
        finally:
            reopened.close()

    def test_failed_cutover_preserves_previous_recoverable_world(self):
        prior = self.active
        history = self.historical()
        candidate = self.execute("create", name="Failing test target")["created"]
        self.injected_failure = candidate
        with self.assertRaisesRegex(Rejected, "previous world was restored"):
            self.execute("switch", target=candidate)
        self.assertFalse(prior.worker.is_alive())
        self.assertTrue(self.active.worker.is_alive())
        self.assertEqual(self.manager.selection().id, self.base_id)
        self.assertEqual(self.active.snapshot()["identity"]["name"], "Alder")
        self.assertEqual(self.historical(), history)
        self.assertEqual(selected_world(self.base, self.base_id), (self.base, self.base_id))
        folder = self.active.store.path.parent
        with self.assertRaises(OSError):
            WorldManager(self.base, self.base_id)
        wrong = folder / "no-owner.sqlite3"
        with self.assertRaisesRegex(RuntimeError, "missing"):
            WorldManager(wrong)
        self.assertFalse(wrong.is_file())

    def test_checkpoint_restore_requires_watchtower_to_pair_again(self):
        access = DeviceAccess(self.base.parent / "devices.sqlite3", self.base_id, "https://fixture.example")
        challenge = access.challenge(["foundry"])
        pending, _ = access.submit(challenge["code"], "Disposable paired device")
        device = access.list_devices()["pending"][0]["id"]
        access.approve(device)
        token, _, _ = access.activate(pending)
        token = access.switch(token, "foundry")

        server = LocalServer(0, self.active)
        self.addCleanup(server.server_close)
        server.watchtower = access
        server.manager = self.manager
        server.make_world = self.make_world
        server.prepare_world = lambda world: access

        def attach(simulation, device_access):
            self.attach(simulation, device_access)
            server.sim, server.watchtower = simulation, device_access

        server.attach_world = attach
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.shutdown)

        def operate(command, **fields):
            context = local_request(server.origin, "/api/world-manager")
            target = {"world": context["current"], "revision": context["revision"]}
            return local_request(server.origin, "/api/admin/world-manager/" + command, target | fields)

        checkpoint = operate("checkpoint", name="Before changes")["checkpoint"]
        operate("restart")
        self.assertIsNotNone(access.identify(token))
        with self.assertRaises(HTTPError) as issue:
            operate("restore", checkpoint=checkpoint)
        self.assertEqual(issue.exception.code, 400)
        issue.exception.close()
        self.assertIsNotNone(access.identify(token))

        previous_simulation = self.active
        with patch.object(access, "invalidate", side_effect=sqlite3.OperationalError("Device store busy.")):
            with self.assertLogs("yggdrasil", level="ERROR"), self.assertRaises(HTTPError) as issue:
                operate("restore", checkpoint=checkpoint, confirm=True)
        self.assertEqual(issue.exception.code, 500)
        issue.exception.close()
        self.assertIs(self.active, previous_simulation)
        self.assertIsNotNone(access.identify(token))

        restored = operate("restore", checkpoint=checkpoint, confirm=True)
        self.assertEqual(restored["cutover"], "restore")
        self.assertIsNone(access.identify(token))
        self.assertEqual([row["id"] for row in access.list_devices()["devices"]], [device])

    def test_requires_administrator_session_and_current_revision(self):
        server = LocalServer(0, self.active)
        server.manager = self.manager
        server.make_world = self.make_world
        server.attach_world = self.attach
        server.prepare_world = lambda world: None
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertRaises(HTTPError) as denied:
                local_request(server.origin, "/api/world-manager", mode="visitor")
            self.assertEqual(denied.exception.code, 403)
            with self.assertRaises(HTTPError) as denied:
                local_request(server.origin, "/api/admin/world-manager/fresh", {}, mode="visitor")
            self.assertEqual(denied.exception.code, 403)
            view = local_request(server.origin, "/api/world-manager", mode="admin")
            self.assertTrue(view["available"])
            with self.assertRaises(HTTPError) as stale:
                local_request(server.origin, "/api/admin/world-manager/restart",
                              {"world": view["current"], "revision": "stale"}, mode="admin")
            self.assertEqual(stale.exception.code, 400)
            self.step({"choice": "world-manager/fresh"})
            self.assertEqual(self.manager.selection().id, self.base_id)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
