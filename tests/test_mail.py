from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from tests.support import MockProvider, until
from yggdrasil import mail
from yggdrasil.actions import Rejected
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class MailTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "mail.sqlite3"
        store = Store(self.path)
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(paused=True, retries=0)
            store.save(db, state)
        self.provider = MockProvider()
        self.sim = Simulation(store, self.provider, LocalArchive())
        self.addCleanup(self.sim.stop)
        self.step({"choice": "awaken", "title": "Cedar", "body": "This is my home."})

    def step(self, proposal):
        before = len(self.provider.calls)
        self.provider.outputs.append(proposal)
        self.sim.admin("step", {})
        until(lambda: len(self.provider.calls) > before and not self.sim.snapshot()["status"]["busy"])

    def test_terminal_correspondence_deduplicates_and_survives_restart(self):
        owner = {"body": "What grows at Birch Crossing?", "kind": "question", "request_id": "question-1"}
        first = self.sim.mail_command("send", owner)
        retry = self.sim.mail_command("send", owner)
        self.assertEqual(retry["id"], first["id"])
        self.assertTrue(retry["duplicate"])
        with self.assertRaises(Rejected):
            self.sim.mail_command("send", {**owner, "body": "This would be a different letter."})
        self.assertFalse(self.sim.snapshot()["visitor"]["active"])
        self.step({"choice": f"mail_read:{first['id']}"})
        self.step({"choice": f"mail_reply:{first['id']}", "mail_kind": "note", "body": "Birches, mostly."})
        self.assertEqual(self.provider.calls[-1]["current_reading_or_document"]["body"], owner["body"])
        self.step({"choice": "mail_send", "mail_kind": "invitation", "body": "Would you visit the library?"})
        with closing(sqlite3.connect(self.path)) as db:
            details = json.loads(db.execute(
                "SELECT details FROM events WHERE kind='mail_send' ORDER BY id DESC LIMIT 1").fetchone()[0])
        self.assertEqual(details["mail_kind"], "invitation")
        box = self.sim.correspondence()
        self.assertEqual(box["unread"], 2)
        first, answer, invitation = box["items"]
        self.assertEqual(first["thread"], answer["thread"])
        self.assertEqual(answer["reply_to"], first["id"])
        self.assertIsNotNone(first["received"])
        self.assertIsNone(invitation["received"])
        self.sim.mail_command("read", {"id": answer["id"]})
        self.assertEqual(self.sim.correspondence()["unread"], 1)
        self.sim.stop()
        recovered = Simulation(Store(self.path, create=False), MockProvider(), LocalArchive())
        try:
            self.assertEqual(recovered.mail_command("send", owner)["id"], first["id"])
            self.assertEqual(recovered.correspondence()["unread"], 1)
            self.assertFalse(recovered.snapshot()["visitor"]["active"])
        finally:
            recovered.stop()

    def test_authorized_shared_attachment_and_rate_limits(self):
        self.step({"choice": "write", "title": "Tree notes", "body": "Some trees grow by the river.", "shared": True})
        artifact = self.sim.snapshot()["creations"][0]["id"]
        self.step({"choice": "mail_send", "mail_kind": "share", "body": "You can read my notes.", "attachment": artifact})
        self.assertEqual(self.sim.correspondence()["items"][-1]["artifact"], artifact)
        self.step({"choice": f"organize:{artifact}", "shared": False})
        self.assertIsNone(self.sim.correspondence()["items"][-1]["artifact"])
        self.step({"choice": "mail_send", "mail_kind": "share", "body": "Cannot share a private work.",
                   "attachment": artifact})
        self.assertEqual(len(self.sim.correspondence()["items"]), 1)
        for index in range(mail.SEND_LIMIT):
            self.sim.mail_command("send", {"body": "A letter for you.", "request_id": f"fixture-{index}"})
        with self.assertRaisesRegex(Rejected, "hourly mail limit"):
            self.sim.mail_command("send", {"body": "An extra letter.", "request_id": "fixture-over-limit"})

    def test_notice_across_midnight_is_claimed_once_without_reading(self):
        self.step({"choice": "mail_send", "mail_kind": "note", "body": "The sun is coming up."})
        self.sim.mail_command("preferences", {"notices": True, "quiet_start": 1320, "quiet_end": 420})
        with self.sim.store.transaction() as db:
            self.assertIsNone(mail.claim_notice(db, "rigr", now=datetime(2026, 12, 14, 23, tzinfo=timezone.utc)))
            self.assertIsNone(mail.claim_notice(db, "rigr", now=datetime(2026, 12, 15, 2, tzinfo=timezone.utc)))
            day = datetime(2026, 12, 15, 11, tzinfo=timezone.utc)
            self.assertEqual(mail.claim_notice(db, "rigr", now=day)["unread"], 1)
            self.assertIsNone(mail.claim_notice(db, "rigr", now=day))
        self.assertEqual(self.sim.correspondence()["unread"], 1)
