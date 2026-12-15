from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest

from tests.support import MockProvider, until
from yggdrasil.actions import Rejected, offer
from yggdrasil.conversation import LEASE_SECONDS, TYPING_SECONDS
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class ManualClock:
    def __init__(self):
        self.now = 10_000

    def __call__(self):
        return self.now


class ConversationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "conversation.sqlite3"
        self.clock = ManualClock()
        self.provider = MockProvider()
        store = Store(self.path)
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(paused=True, retries=0)
            store.save(db, state)
        self.archive = LocalArchive()
        self.sim = Simulation(store, self.provider, self.archive, clock=self.clock)
        self.addCleanup(self.sim.stop)
        self.step({"choice": "awaken", "title": "Cedar", "body": "I live in Midgard."})
        self.visit = self.sim.visitor("enter", {})["visit"]
        with store.transaction() as db:
            state = store.state(db)
            state["visitor"].update(x=255, y=240)
            store.save(db, state)

    def step(self, action):
        revision = len(self.provider.calls)
        self.provider.outputs.append(action)
        self.sim.admin("step", {})
        return until(lambda: len(self.provider.calls) > revision and not self.sim.snapshot()["status"]["busy"])

    def actions(self):
        with self.sim.condition, self.sim.store.lock:
            db = self.sim.store.db
            state = self.sim.world(db)
            return offer(state, db, self.sim.store, self.archive, presence=self.sim.presence)

    def advance(self, seconds):
        with self.sim.condition:
            self.clock.now += seconds
            self.sim.condition.notify_all()

    def test_grace_typing_and_new_reply(self):
        self.step({"choice": "speak", "body": "Would you like to meet at the library?", "await_reply": True})
        self.assertNotIn("speak", self.actions())
        self.advance(25)
        self.sim.visitor("presence", {"visit": self.visit})
        self.advance(25)
        self.sim.visitor("presence", {"visit": self.visit})
        self.advance(25)
        wait_until = self.sim.presence.grace
        self.assertNotIn("speak", self.actions())
        self.sim.visitor("presence", {"visit": self.visit})
        self.advance(20)
        self.sim.visitor("typing", {"visit": self.visit, "active": True})
        self.assertGreater(self.clock(), wait_until)
        self.assertNotIn("speak", self.actions())
        self.advance(TYPING_SECONDS + 1)
        self.assertIn("speak", self.actions())
        self.sim.visitor("typing", {"visit": self.visit, "active": True})
        result = self.sim.visitor("say", {"visit": self.visit, "body": "Yes.\nAfter lunch.", "request_id": "one-question"})
        self.assertIn(f"reply:{result['message']}", self.actions())
        self.assertTrue(self.sim.visitor("say", {"visit": self.visit, "body": "Yes.\nAfter lunch.",
                                                 "request_id": "one-question"})["duplicate"])
        self.step({"choice": f"reply:{result['message']}", "body": "See you later."})
        transcript = self.sim.conversation()["items"]
        self.assertEqual(sum(row["body"] == "Yes.\nAfter lunch." for row in transcript), 1)
        self.assertEqual(transcript[-1]["reply_to"], result["message"])
        self.assertTrue(transcript[-1]["utc"])
        with self.assertRaises(Rejected):
            self.sim.visitor("typing", {"visit": self.visit, "active": True, "body": "Draft"})

    @contextmanager
    def stalled(self):
        entered, release = Event(), Event()
        def decide(*_):
            entered.set()
            release.wait(5)
            return {"choice": "speak", "body": "This stale turn must not be delivered."}, {}
        self.provider.outputs.append(decide)
        self.sim.admin("step", {})
        self.assertTrue(entered.wait(2))
        try:
            yield
        finally:
            release.set()
            until(lambda: not self.sim.snapshot()["status"]["busy"])

    def test_farewell_race_records_one_event_without_stale_followup(self):
        before = self.sim.snapshot()["relationship"]
        with self.stalled():
            with ThreadPoolExecutor(2) as pool:
                replies = list(pool.map(lambda _: self.sim.visitor("farewell",
                    {"visit": self.visit, "note": "Heading to work"}), range(2)))
            self.assertEqual(replies[0]["departed"], replies[1]["departed"])
            self.assertFalse(self.sim.snapshot()["visitor"]["active"])
            self.assertTrue(self.sim.snapshot()["status"]["busy"])
            self.assertIsNone(self.sim.presence.visit)
        self.assertEqual(self.sim.snapshot()["relationship"], before)
        departures = [event for event in self.sim.snapshot()["events"] if event["kind"] == "leave"]
        self.assertEqual(len(departures), 1)
        self.assertEqual(departures[0]["details"]["note"], "Heading to work")
        self.assertEqual(self.sim.conversation()["items"], [])
        self.step({"choice": f"farewell:{self.visit}", "body": "See you another time."})
        self.assertEqual(self.provider.calls[-1]["departure"]["availability"], "temporarily unavailable")
        self.assertEqual(self.sim.conversation()["items"][-1]["body"], "See you another time.")
        self.assertNotIn(f"farewell:{self.visit}", self.actions())
        self.assertNotEqual(self.sim.visitor("enter", {})["visit"], self.visit)

    def test_disconnect_has_no_farewell_and_no_observer_heartbeat(self):
        self.sim.visitor("typing", {"visit": self.visit, "active": True})
        with self.sim.condition:
            initial = self.sim.presence.lease
        self.sim.snapshot(mode="observer")
        self.assertEqual(self.sim.presence.lease, initial)
        self.advance(LEASE_SECONDS + 1)
        until(lambda: not self.sim.snapshot()["visitor"]["active"])
        self.assertNotIn("leave", {event["kind"] for event in self.sim.snapshot()["events"]})
        self.assertIsNone(self.sim.presence.departure)
        self.assertFalse(self.sim.conversation()["items"])

    def test_idle_farewell_without_note_survives_restart(self):
        self.sim.visitor("say", {"visit": self.visit, "body": "Good morning.", "request_id": "one-visit"})
        self.sim.visitor("farewell", {"visit": self.visit})
        event = next(event for event in self.sim.snapshot()["events"] if event["kind"] == "leave")
        self.assertNotIn("note", event["details"])
        self.sim.stop()
        recovered = Simulation(Store(self.path, create=False), MockProvider(), self.archive, clock=self.clock)
        try:
            self.assertFalse(recovered.snapshot()["visitor"]["active"])
            self.assertEqual(recovered.conversation()["items"][0]["body"], "Good morning.")
            self.assertEqual(recovered.snapshot()["identity"]["name"], "Cedar")
        finally:
            recovered.stop()
