from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from threading import Thread

from tests.support import MockProvider, until
from tools.local_api import local_request
from yggdrasil.actions import offer
from yggdrasil.knowledge import LocalArchive
from yggdrasil.migrations import upgrade
from yggdrasil.server import LocalServer
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil import welcome


class WelcomeLetterTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "welcome.sqlite3"
        self.store = Store(self.path)
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"].update(paused=True, retries=0)
            self.store.save(db, state)
        self.provider = MockProvider()
        self.sim = Simulation(self.store, self.provider, LocalArchive())
        self.addCleanup(self.sim.stop)

    def step(self, proposal):
        before = len(self.provider.calls)
        self.provider.outputs.append(proposal)
        self.sim.admin("step", {})
        until(lambda: len(self.provider.calls) > before and not self.sim.snapshot()["status"]["busy"])

    def artifact(self):
        with self.store.lock:
            return self.store.db.execute("SELECT id,event_id,kind,title,body,folder,shared FROM artifacts "
                                         "WHERE id=?", (welcome.LETTER_ID,)).fetchone()

    def test_letter_is_atomic_readable_revisitable_and_mail_channel_is_two_way(self):
        self.step({"choice": "awaken", "title": "Alder", "body": "I am newly arrived."})
        row = self.artifact()
        self.assertIsNotNone(row)
        self.assertEqual(tuple(row)[2:], ("welcome_letter", welcome.TITLE, welcome.BODY, "The Hearth", 0))
        with self.store.lock:
            delivery = json.loads(self.store.db.execute(
                "SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0])["welcome_letter"]
            versions = self.store.db.execute("SELECT author,kind,title,body FROM artifact_versions WHERE artifact=?",
                                              (welcome.LETTER_ID,)).fetchall()
        self.assertEqual(delivery["delivery_event"], row[1])
        self.assertTrue(delivery["delivered"])
        self.assertEqual(len(versions), 1)
        self.assertEqual(tuple(versions[0]), ("Matthew", "welcome_letter", welcome.TITLE, welcome.BODY))
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM artifacts WHERE kind='welcome_letter'").fetchone()[0], 1)
        with self.store.transaction() as db:
            with self.assertRaisesRegex(RuntimeError, "only be delivered by the resident's awakening"):
                welcome.deliver(db, row[1], "another-resident")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM artifacts WHERE kind='welcome_letter'").fetchone()[0], 1)

        # The following decision is accepted through the real offered-action contract.
        self.step({"choice": "read_welcome_letter"})
        self.assertIn("read_welcome_letter", self.provider.calls[-1]["choices"])
        self.assertNotIn("organize:" + welcome.LETTER_ID, self.provider.calls[-1]["choices"])
        self.step({"choice": "idle"})
        document = self.provider.calls[-1]["current_reading_or_document"]
        self.assertEqual((document["title"], document["body"]), (welcome.TITLE, welcome.BODY))

        server = LocalServer(0, self.sim, ollama_port=1)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            self.step({"choice": "mail_send", "mail_kind": "question", "body": "I have arrived."})
            sent = local_request(server.origin, "/api/mail", mode="mail")
            self.assertEqual(sent["items"][-1]["body"], "I have arrived.")
            self.assertEqual(sent["items"][-1]["sender"], self.store.resident_id)
            self.assertEqual(sent["items"][-1]["recipient"], "rigr")
            resident_message_id = sent["items"][-1]["id"]

            # Owner replies using the existing mailbox session/authorization endpoint.
            reply = local_request(server.origin, "/api/mail/send",
                                  {"body": "Welcome, Alder.", "kind": "note", "request_id": "owner-reply-001",
                                   "reply_to": resident_message_id},
                                  mode="mail")
            self.assertEqual(reply["delivery"], "delivered")
            owner_inbox = local_request(server.origin, "/api/mail", mode="mail")["items"]
            owner_reply = next(item for item in owner_inbox if item["id"] == reply["id"])
            self.assertEqual(owner_reply["reply_to"], resident_message_id)
            with self.store.lock:
                state = self.sim.world(self.store.db)
                state["place"] = "garden"
                away_choices = offer(state, self.store.db, self.store, LocalArchive())
                state["place"] = "home"
                home_choices = offer(state, self.store.db, self.store, LocalArchive())
            self.assertNotIn(f"mail_read:{reply['id']}", away_choices)
            self.assertIn(f"mail_read:{reply['id']}", home_choices)
            self.step({"choice": f"mail_read:{reply['id']}"})
            self.assertIn(f"mail_read:{reply['id']}", self.provider.calls[-1]["choices"])
            self.step({"choice": "idle"})
            self.assertEqual(self.provider.calls[-1]["current_reading_or_document"]["body"], "Welcome, Alder.")
        finally:
            server.shutdown()
            thread.join(3)
            server.server_close()

        # A restart preserves the same artifact, content and delivery receipt.
        self.sim.stop()
        self.store = Store(self.path, create=False)
        recovered = Simulation(self.store, MockProvider(), LocalArchive())
        try:
            self.assertEqual(self.store.db.execute("SELECT count(*) FROM artifacts WHERE kind='welcome_letter'").fetchone()[0], 1)
            with self.store.lock:
                choices = offer(self.store.state(self.store.db), self.store.db, self.store, LocalArchive())
            self.assertIn("read_welcome_letter", choices)
            self.assertEqual(self.artifact()[3:5], (welcome.TITLE, welcome.BODY))
        finally:
            recovered.stop()

    def test_disabled_startup_setting_creates_no_letter_or_read_action(self):
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"]["welcome_letter"] = False
            self.store.save(db, state)
            db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
                       (json.dumps(welcome.startup_parameters(False)),))
        self.step({"choice": "awaken", "title": "Willow", "body": "I am beginning."})
        self.assertIsNone(self.artifact())
        with self.store.lock:
            choices = offer(self.store.state(self.store.db), self.store.db, self.store, LocalArchive())
        self.assertNotIn("read_welcome_letter", choices)

    def test_legacy_world_upgrade_does_not_deliver_or_rewrite_existing_history(self):
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"]["welcome_letter"] = False
            self.store.save(db, state)
            db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
                       (json.dumps(welcome.startup_parameters(False)),))
        self.step({"choice": "awaken", "title": "Cedar", "body": "I was already here."})
        with closing(sqlite3.connect(self.path)) as db:
            before = db.execute("SELECT state FROM world WHERE id=1").fetchone()[0]
            # Build a schema-16 fixture from this isolated database, then exercise steps 17 and 18.
            db.execute("ALTER TABLE world_metadata DROP COLUMN startup_parameters")
            db.execute("DROP TABLE world_definition")
            for table in ("association_retrievals", "association_links", "association_revisions", "associations"):
                db.execute(f"DROP TABLE {table}")
            db.execute("DROP TABLE prospective_retrievals")
            db.execute("DROP TABLE prospective_revisions")
            db.execute("DROP TABLE prospective_intentions")
            db.execute("DELETE FROM schema_migrations WHERE version IN (17,18,19,20)")
            db.execute("PRAGMA user_version=16")
            db.commit()
            upgrade(db)
            after = db.execute("SELECT state FROM world WHERE id=1").fetchone()[0]
            params = db.execute("SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0]
        self.assertEqual(before, after)
        self.assertEqual(params, "{}")
        definition = json.loads(self.store.db.execute(
            "SELECT configuration FROM world_definition WHERE id=1").fetchone()[0])
        self.assertEqual(definition["world_type"], "MIDGARD")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM artifacts WHERE kind='welcome_letter'").fetchone()[0], 0)

    def test_legacy_owner_display_name_changes_without_rewriting_world_record(self):
        with self.store.transaction() as db:
            state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
            state["visitor"]["name"] = "Rigr"
            db.execute("UPDATE world SET state=? WHERE id=1", (json.dumps(state),))
        self.assertEqual(self.store.state(self.store.db)["visitor"],
                         {"id": "rigr", "name": "Matthew", "active": False, "x": 578, "y": 704})
        stored = json.loads(self.store.db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
        self.assertEqual(stored["visitor"]["name"], "Rigr")

    def test_synthetic_mimir_and_test_lab_fixtures_do_not_receive_owner_letter(self):
        from tools.mimir_qualify import setup_fixture
        from tools.test_lab_worker import prepare

        with TemporaryDirectory() as temp:
            comparison = Path(temp) / "comparison.sqlite3"
            setup_fixture(comparison, "journals")
            with closing(Store(comparison, create=False)) as comparison_store:
                self.assertEqual(comparison_store.db.execute(
                    "SELECT count(*) FROM artifacts WHERE kind='welcome_letter'").fetchone()[0], 0)
                self.assertFalse(comparison_store.state(comparison_store.db)["config"]["welcome_letter"])

            run_root = Path(temp) / "test-lab" / "runs" / "fixture-run"
            run_root.mkdir(parents=True)
            fixture, _ = prepare(run_root, {"fixture": "fresh", "model": "qwen3.8:27b",
                                             "context": 4096, "tokens": 640})
            with closing(Store(fixture, create=False)) as lab_store:
                self.assertEqual(lab_store.db.execute(
                    "SELECT count(*) FROM artifacts WHERE kind='welcome_letter'").fetchone()[0], 0)
                self.assertTrue(lab_store.state(lab_store.db)["config"]["welcome_letter"])
