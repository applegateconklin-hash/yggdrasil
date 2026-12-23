from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from yggdrasil.management_projection import Catalog
from yggdrasil.notification_center import NotificationCenter, event_category
from yggdrasil.store import Store
from yggdrasil.world_manager import WorldManager


class NotificationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.base = root / "world.sqlite3"
        with closing(Store(self.base)) as store, store.transaction() as db:
            self.world, self.resident = store.world_id, store.resident_id
            state = store.state(db)
            state["identity"] = {"id": self.resident, "name": "Mock Rowan"}
            store.save(db, state)
            store.event(db, state, "inhabitant", "mail_send", "I found a note.",
                        recipient="matthew", body="private text", mail_kind="note")
            store.event(db, state, "inhabitant", "mail_send", "Could you bring a book?",
                        recipient="matthew", body="private request text", mail_kind="request")
            store.event(db, state, "inhabitant", "write", "A document title")
        with closing(WorldManager(self.base)):
            pass
        self.catalog = Catalog(self.base)
        self.center = NotificationCenter(root / "notifications.sqlite3",
            clock=lambda: datetime(2026, 12, 20, 12, tzinfo=timezone.utc).isoformat())

    def test_ingestion_is_deduplicated_and_private_content_is_opt_in(self):
        self.assertEqual(self.center.ingest(self.catalog, [self.world], lambda _: {"state": "running"}), 3)
        self.assertEqual(self.center.ingest(self.catalog, [self.world], lambda _: {"state": "running"}), 0)
        rows = self.center.list()
        self.assertEqual(len(rows), 3)
        self.assertTrue(all("private text" not in row["summary"] and
                            "private request text" not in row["summary"] for row in rows))
        mail = next(row for row in rows if row["category"] == "resident_message")
        request = next(row for row in rows if row["category"] == "assistance_request")
        self.assertEqual(request["source_event"], 2)
        pref = {"world": self.world, "resident": self.resident, "category": "resident_message",
                "enabled": True, "quiet_start": "22:00", "quiet_end": "07:00",
                "priority": "high", "private_content": True}
        self.center.configure(pref)
        self.assertEqual(self.center.preferences([self.world])[-1]["world"], self.world)
        self.assertEqual(mail["source_event"], 1)

    def test_disabled_category_and_unread_state(self):
        pref = {"world": self.world, "resident": None, "category": "new_creation",
                "enabled": False, "quiet_start": None, "quiet_end": None,
                "priority": "normal", "private_content": False}
        self.center.configure(pref)
        self.center.ingest(self.catalog, [self.world])
        rows = self.center.list()
        self.assertFalse(any(row["category"] == "new_creation" for row in rows))
        result = self.center.acknowledge([row["id"] for row in rows])
        self.assertEqual(result["marked_read"], 2)
        self.assertFalse(any(row["unread"] for row in self.center.list(unread_only=True)))

    def test_quiet_time_and_priority_validation(self):
        value = {"world": self.world, "resident": None, "category": "resident_message",
                 "enabled": True, "quiet_start": "22:00", "quiet_end": "07:00",
                 "priority": "high", "private_content": False}
        self.assertEqual(self.center.configure(value), value)
        with self.assertRaises(ValueError):
            self.center.configure({**value, "quiet_start": "26:00"})

    def test_preferences_keep_world_default_alongside_resident_override(self):
        override = {"world": self.world, "resident": self.resident, "category": "resident_message",
                    "enabled": False, "quiet_start": None, "quiet_end": None,
                    "priority": "high", "private_content": False}
        self.center.configure(override)
        values = [item for item in self.center.preferences([self.world])
                  if item["world"] == self.world and item["category"] == "resident_message"]
        self.assertEqual({item["resident"] for item in values}, {None, self.resident})
        self.assertTrue(next(item for item in values if item["resident"] is None)["enabled"])
        self.assertFalse(next(item for item in values if item["resident"] == self.resident)["enabled"])

    def test_event_classification_uses_saved_completion_and_project_fields(self):
        def event(kind, details, origin="inhabitant"):
            return {"kind": kind, "details": json.dumps(details), "origin": origin}
        self.assertEqual(event_category(event("intent_update", {"intent_status": "complete"})),
                         "project_milestone")
        self.assertEqual(event_category(event("read", {"completed_book": True})), "book_completion")
        self.assertEqual(event_category(event("write", {})), "new_creation")
        self.assertEqual(event_category(event("mail_send", {"mail_kind": "request"})), "assistance_request")
        self.assertEqual(event_category(event("mail_send", {"mail_kind": "question"})), "resident_message")
        self.assertIsNone(event_category(event("mail_send", {"mail_kind": "request"}, origin="owner")))

    def test_observation_overflow_alert_is_actionable_and_private(self):
        with closing(Store(self.base, expected_world=self.world)) as store, store.transaction() as db:
            state = store.state(db)
            store.event(db, state, "system", "observation_overflow",
                        "Private prompt exceeded 7296 bytes.")
        self.assertEqual(self.center.ingest(self.catalog, [self.world]), 4)
        alert = next(row for row in self.center.list() if row["category"] == "owner_intervention")
        self.assertIn("observation overflow", alert["title"])
        self.assertIn("verified update", alert["summary"])
        self.assertNotIn("Private prompt", alert["summary"])
        self.assertEqual(self.center.ingest(self.catalog, [self.world]), 0)

    def test_unexpected_world_stop_transition_is_deduplicated(self):
        center = NotificationCenter(self.center.path.with_name("runtime-notifications.sqlite3"),
            clock=lambda: datetime(2026, 12, 20, 12, tzinfo=timezone.utc).isoformat())
        center.ingest(self.catalog, [self.world], lambda _: {"state": "running"})
        created = center.ingest(self.catalog, [self.world], lambda _: {"state": "stopped"})
        self.assertEqual(created, 1)
        stops = [item for item in center.list() if item["category"] == "world_stopped"]
        self.assertEqual(len(stops), 1)
        self.assertIn("unexpectedly", stops[0]["title"])
        self.assertEqual(center.ingest(self.catalog, [self.world], lambda _: {"state": "stopped"}), 0)

    def test_runtime_stall_requires_busy_timeout_window_and_persists_deduplication(self):
        with closing(Store(self.base, expected_world=self.world)) as store, store.transaction() as db:
            state = store.state(db)
            state["config"].update(timeout=5, retries=0)
            store.save(db, state)
        now = [datetime(2026, 12, 20, 12, tzinfo=timezone.utc).timestamp()]
        center = NotificationCenter(self.center.path,
            clock=lambda: datetime.fromtimestamp(now[0], timezone.utc).isoformat())
        sample = {"state": "inference_in_progress", "instance": "runtime-one",
                  "status": {"busy": True, "paused": False, "worker_alive": True}}
        runtime = lambda _: sample
        center.ingest(self.catalog, [self.world], runtime)
        now[0] += 34
        center.ingest(self.catalog, [self.world], runtime)
        self.assertFalse(any(item["category"] == "runtime_stalled" for item in center.list()))
        now[0] += 1
        center.ingest(self.catalog, [self.world], runtime)
        alerts = [item for item in center.list() if item["category"] == "runtime_stalled"]
        self.assertEqual(len(alerts), 1)
        self.assertIn("timeout and retry window", alerts[0]["summary"])
        reopened = NotificationCenter(self.center.path,
            clock=lambda: datetime.fromtimestamp(now[0], timezone.utc).isoformat())
        reopened.ingest(self.catalog, [self.world], runtime)
        self.assertEqual(len([item for item in reopened.list() if item["category"] == "runtime_stalled"]), 1)
        sample["status"]["busy"] = False
        reopened.ingest(self.catalog, [self.world], runtime)
        now[0] += 1
        sample["status"]["busy"] = True
        reopened.ingest(self.catalog, [self.world], runtime)
        self.assertEqual(len([item for item in reopened.list() if item["category"] == "runtime_stalled"]), 1)
        sample["status"]["paused"] = True
        now[0] += 40
        reopened.ingest(self.catalog, [self.world], runtime)
        self.assertEqual(len([item for item in reopened.list() if item["category"] == "runtime_stalled"]), 1)
        sample["status"]["paused"] = False
        reopened.ingest(self.catalog, [self.world], runtime)
        now[0] += 35
        reopened.ingest(self.catalog, [self.world], runtime)
        self.assertEqual(len([item for item in reopened.list() if item["category"] == "runtime_stalled"]), 2)


if __name__ == "__main__":
    unittest.main()
