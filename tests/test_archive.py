from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from urllib.error import HTTPError

from tests.support import MockProvider, until
from tools.local_api import local_request
from yggdrasil.archive import archive_connection, browse
from yggdrasil.knowledge import LocalArchive
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        store = Store(Path(self.temp.name) / "world.sqlite3")
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(paused=True, retries=0)
            store.save(db, state)
        self.provider = MockProvider()
        self.sim = Simulation(store, self.provider, LocalArchive())
        self.addCleanup(self.sim.stop)
        self.server = LocalServer(0, self.sim)
        self.addCleanup(self.server.server_close)
        self.worker = threading.Thread(target=self.server.serve_forever)
        self.worker.start()
        self.addCleanup(self.worker.join)
        self.addCleanup(self.server.shutdown)

    def step(self, action):
        decided = len(self.provider.calls)
        self.provider.outputs.append(action)
        self.sim.admin("step", {})
        until(lambda: len(self.provider.calls) > decided and not self.sim.snapshot()["status"]["busy"])

    def role(self, mode, previous=None):
        headers = {"Authorization": previous} if previous else {}
        result = local_request(self.server.origin, "/api/session", {"mode": mode}, headers)
        return "Bearer " + result["token"]

    def api(self, auth, path, payload=None):
        return local_request(self.server.origin, path, payload, {"Authorization": auth})

    def denied(self, auth, path, code, payload=None):
        with self.assertRaises(HTTPError) as exc:
            self.api(auth, path, payload)
        self.assertEqual(exc.exception.code, code)

    def logical_data(self):
        db = self.sim.store.db
        with self.sim.store.lock:
            return "\n".join(db.iterdump()), db.total_changes

    def create_records(self):
        self.step({"choice": "awaken", "title": "Pine", "body": "I am trying to find a welcoming spot."})
        self.step({"choice": "reflect", "title": "Private story leaf", "body": "First line.\nA faraway Meadowlark."})
        self.step({"choice": "write", "title": "Public rain notes", "body": "Wind in the branches.", "shared": True})

    def test_silent_search_and_read_return_full_text_with_no_persistent_effect(self):
        self.create_records()
        observer = self.role("observer")
        baseline = self.logical_data()
        self.assertEqual(len(self.api(observer, "/api/archive/profile")["items"]), 1)
        match = self.api(observer, "/api/archive/writings?q=MEADOWLARK&category=reflect")["items"][0]
        for _ in range(3):
            page = self.api(observer, "/api/archive/writings/" + match["id"])
            self.assertEqual(page["body"], "First line.\nA faraway Meadowlark.")
        self.denied(observer, "/api/archive/writings", 404, {"body": "replacement"})
        self.denied(observer, "/api/admin/pause", 403, {})
        self.denied(observer, "/api/visitor/enter", 403, {})
        self.assertEqual(self.logical_data(), baseline)
        with closing(archive_connection(self.sim.store)) as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM artifacts")

    def test_visitor_mode_redacts_private_content_and_superseded_token(self):
        self.create_records()
        observer = self.role("observer")
        private = self.api(observer, "/api/archive/writings?category=reflect")["items"][0]
        visitor = self.role("visitor", previous=observer)
        self.denied(observer, "/api/state", 401)
        snapshot = self.api(visitor, "/api/state")
        self.assertEqual(snapshot["identity"], {"name": "Pine"})
        self.assertNotIn("config", snapshot)
        self.assertNotIn("relationship", snapshot)
        self.assertNotIn(private["title"], str(snapshot))
        items = self.api(visitor, "/api/creations?view=observer")
        self.assertEqual([row["title"] for row in items], ["Public rain notes"])
        self.denied(visitor, "/api/creations/" + private["id"] + "?view=observer", 404)
        self.denied(visitor, "/api/archive/writings", 403)
        self.denied(visitor, "/api/events", 403)
        self.denied(visitor, "/api/models", 403)
        self.denied("", "/api/state", 401)
        self.api(visitor, "/api/visitor/enter", {})
        self.assertTrue(self.sim.snapshot()["visitor"]["active"])

    def test_archive_paging_is_stable_and_filtered(self):
        with self.sim.store.transaction() as db:
            state = self.sim.world(db)
            for index in range(53):
                event = self.sim.store.event(db, state, "inhabitant", "write", f"Entry {index}")
                db.execute("UPDATE events SET utc=? WHERE id=?", ("2026-02-03T14:00:00Z", event))
                db.execute("INSERT INTO artifacts VALUES (?, ?, ?, 'write', ?, ?, 'Notes', 0)",
                           (f"creation-{event}", event, event, f"Entry {index}", "Arbor research"))
        all_ids = []
        cursor = None
        while True:
            page = browse(self.sim.store, "writings", query="arbor", after_utc="2026-02-01",
                          before_utc="2026-02-03", before=cursor)
            all_ids += [item["id"] for item in page["items"]]
            cursor = page["next"]
            if not cursor:
                break
        self.assertEqual(len(set(all_ids)), 53)
        self.assertFalse(browse(self.sim.store, "writings", before_utc="2026-02-02")["items"])
