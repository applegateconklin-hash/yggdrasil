"""Correspondence policy uses the existing mailbox and action boundaries."""

import json
import csv
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.support import MockProvider, until
from tools.mimir_accelerated import VirtualClock
from yggdrasil.actions import Actions, Rejected, offer
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil import welcome
from yggdrasil.test_lab import TestLab, validate_config


class PortableMailTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "world.sqlite3"
        self.store = Store(self.path)
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"].update(paused=True, retries=0)
            self.store.save(db, state)
        self.provider = MockProvider()
        self.sim = Simulation(self.store, self.provider, LocalArchive())
        self.addCleanup(self.sim.stop)
        self.step({"choice": "awaken", "title": "Alder", "body": "I am here."})

    def step(self, proposal):
        before = len(self.provider.calls)
        self.provider.outputs.append(proposal)
        self.sim.admin("step", {})
        until(lambda: len(self.provider.calls) > before and not self.sim.snapshot()["status"]["busy"])
        return self.sim.snapshot()["events"][0]

    def set_mode_place(self, mode, place):
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"]["correspondence"] = mode
            state["place"] = place
            self.store.save(db, state)

    def choices(self):
        with self.store.lock:
            state = self.store.state(self.store.db)
            return offer(state, self.store.db, self.store, self.sim.archive)

    def test_home_disabled_portable_send_read_restart_and_isolation(self):
        self.set_mode_place("home_terminal", "garden")
        self.assertNotIn("mail_send", self.choices())
        self.set_mode_place("disabled", "home")
        self.assertNotIn("mail_send", self.choices())
        with self.assertRaisesRegex(Rejected, "disabled"):
            self.sim.mail_command("send", {"body": "A reply.", "request_id": "disabled-owner-045"})
        with self.store.transaction() as db:
            state = self.store.state(db)
            with self.assertRaises(Rejected):
                Actions(self.store, self.sim.archive).execute(db, state,
                    {"choice": "mail_send", "mail_kind": "note", "body": "A note."}, "disabled-mail-001", {})
        self.set_mode_place("portable", "garden")
        self.assertIn("mail_send", self.choices())
        sent = self.step({"choice": "mail_send", "mail_kind": "note", "body": "A garden note."})
        self.assertEqual(sent["details"]["place"], "garden")
        self.assertEqual(self.sim.correspondence()["items"][-1]["recipient"], "rigr")
        separate = Store(Path(self.temp.name) / "other.sqlite3")
        try:
            self.assertEqual(separate.db.execute("SELECT count(*) FROM mail").fetchone()[0], 0)
        finally:
            separate.close()
        message_id = self.sim.correspondence()["items"][-1]["id"]
        reply = self.sim.mail_command("send", {"body": "A reply.", "request_id": "owner-reply-045",
                                               "reply_to": message_id, "kind": "note"})
        self.assertIn(f"mail_read:{reply['id']}", self.choices())
        self.set_mode_place("portable", "library")
        self.assertIn(f"mail_read:{reply['id']}", self.choices())
        read = self.step({"choice": f"mail_read:{reply['id']}"})
        self.assertEqual(read["details"]["place"], "library")
        self.sim.stop()
        self.store.close()
        with closing(Store(self.path, create=False)) as reopened:
            state = reopened.state(reopened.db)
            self.assertEqual(state["config"]["correspondence"], "portable")
            self.assertEqual(reopened.db.execute("SELECT count(*) FROM mail").fetchone()[0], 2)

    def test_versioned_letter_describes_selected_mode_without_rewriting_legacy(self):
        self.assertEqual(welcome.verify(self.store.db)["version"], "1")
        for mode, expected in (("portable", "wherever you are"),
                               ("disabled", "unavailable in this world"),
                               ("home_terminal", "terminal in your home")):
            with TemporaryDirectory() as folder, closing(Store(Path(folder) / "fresh.sqlite3")) as store:
                with store.transaction() as db:
                    db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
                               (json.dumps(welcome.startup_parameters(True, mode)),))
                    state = store.state(db)
                    state["config"]["correspondence"] = mode
                    store.save(db, state)
                provider = MockProvider()
                sim = Simulation(store, provider, LocalArchive(), controlled=True, clock=VirtualClock())
                try:
                    provider.outputs.append({"choice": "awaken", "title": "New", "body": "Awake."})
                    sim.controlled_decision()
                    letter = welcome.verify(store.db)
                    self.assertEqual(letter["version"], "2")
                    self.assertIn(expected, letter["body"])
                    self.assertEqual(store.db.execute("SELECT count(*) FROM artifacts WHERE kind='welcome_letter'").fetchone()[0], 1)
                finally:
                    sim.stop()

    def test_matched_fresh_test_lab_arms_keep_mailboxes_isolated(self):
        sample = {"name": "Correspondence comparison", "model": "mock:fixture", "device": "mock",
                  "cpu_threads": 8, "context": 4096, "tokens": 640, "temperature": .65,
                  "thinking": False, "decisions": 3, "fixture": "fresh", "speed": "fast",
                  "arms": [{"name": mode, "opportunities": True, "habituation": False,
                            "journal_limit": None, "correspondence": mode,
                            "cognitive": dict.fromkeys(("memory", "working", "procedural", "curiosity",
                                                         "interests", "intentions", "learning"), True)}
                           for mode in ("home_terminal", "portable")]}
        with TemporaryDirectory() as folder:
            lab = TestLab(Path(folder) / "lab", mock_enabled=True)
            saved = lab.save({"config": validate_config(sample, mock_enabled=True)})
            run = lab.start({"config_id": saved["id"], "request_id": "c" * 32})["id"]
            lab.process.wait(timeout=30)
            status = lab.status(run)
            self.assertEqual(status["state"], "COMPLETE", status.get("error"))
            self.assertEqual(len({arm["fixture_sha256"] for arm in status["arms"]}), 1)
            for index, mode in enumerate(("home_terminal", "portable"), 1):
                with closing(Store(lab.root / "runs" / run / f"arm-{index}" / "world.sqlite3", create=False)) as store:
                    self.assertEqual(store.state(store.db)["config"]["correspondence"], mode)
                    self.assertEqual(store.db.execute("SELECT count(*) FROM mail").fetchone()[0], 0)
                    self.assertIn("wherever you are" if mode == "portable" else "terminal in your home",
                                  welcome.verify(store.db)["body"])
                self.assertEqual(status["arms"][index-1]["correspondence"]["messages_sent"], 0)
                with (lab.root / "runs" / run / f"arm-{index}" / "actions.csv").open(
                        encoding="utf-8-sig", newline="") as file:
                    rows = list(csv.DictReader(file))
                self.assertTrue(any(row["correspondence_mode"] == mode for row in rows[1:]))


if __name__ == "__main__":
    unittest.main()
