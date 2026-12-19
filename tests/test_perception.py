from contextlib import closing
from pathlib import Path
import tempfile
import unittest
import json

from tests.support import MockProvider, until
from yggdrasil.actions import offer
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class MimirTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "world.sqlite3"
        self.store = Store(self.path)
        self.archive = LocalArchive()
        self.provider = MockProvider()
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"].update(paused=True, retries=0)
            self.store.save(db, state)
        self.sim = Simulation(self.store, self.provider, self.archive)
        self.addCleanup(self.sim.stop)

    def step(self, action):
        self.provider.outputs.append(action)
        position = len(self.provider.calls)
        self.sim.admin("step", {})
        until(lambda: len(self.provider.calls) > position and not self.sim.snapshot()["status"]["busy"])
        return self.sim.snapshot()

    def awaken(self):
        return self.step({"choice": "awaken", "title": "Pine", "body": "I am beginning at the Hearth."})

    def test_local_scene_and_action_evidence_exclude_distant_changes(self):
        self.awaken()
        self.sim.visitor("enter", {})
        with self.store.transaction() as db:
            state = self.sim.world(db)
            distant_id = self.store.event(db, state, "world", "plant", "A bronze oak at West Forest.")
            choices = offer(state, db, self.store, self.archive, self.sim.habitat, self.sim.presence)
            scene = json.loads(self.sim.observation(db, state, choices))
        self.assertEqual(scene["direct"]["terrain"], "indoors")
        self.assertEqual(scene["direct"]["people"], [])
        self.assertEqual(scene["direct"]["wildlife"], [])
        self.assertTrue(any(item["id"] == "terminal" for item in scene["direct"]["objects"]))
        self.assertNotIn("bronze oak", json.dumps(scene))
        self.assertNotIn("move:east-bank", scene["choices"])
        result = self.step({"choice": "remember", "body": "I supposedly saw that oak.", "evidence": distant_id})
        self.assertEqual(result["events"][0]["kind"], "rejected")
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["visitor"].update(x=254, y=240)
            self.store.save(db, state)
            choices = offer(state, db, self.store, self.archive, self.sim.habitat, self.sim.presence)
            observed = json.loads(self.sim.observation(db, state, choices))
        self.assertEqual(observed["direct"]["people"], [{"id": "rigr", "name": "Matthew"}])
        self.assertIn("speak", observed["choices"])

    def test_long_history_keeps_rare_memory_and_provenance_after_restart(self):
        self.awaken()
        with self.store.transaction() as db:
            state = self.store.state(db)
            event = self.store.event(db, state, "visitor", "say", "A story about a lantern.")
            self.store.remember(db, event, "conversation", "Rigr said the boat carried a silver carnelian lantern.")
            for i in range(10050):
                newer = self.store.event(db, state, "inhabitant", "inspect", "Looked around.")
                self.store.remember(db, newer, "experience", f"Ordinary trees along the river. Note {i}.")
        self.sim.stop()
        with closing(Store(self.path, create=False)) as restarted:
            with restarted.lock:
                result = restarted.recall(restarted.db, "trees by river", "Who told me about the carnelian lantern?")
        self.assertLessEqual(len(result), 8)
        self.assertEqual(result[0]["event_id"], event)
        self.assertEqual(result[0]["basis"], "communicated")
        self.assertIn("silver carnelian", result[0]["content"])
        self.assertTrue(result[0]["recorded_at"])

    def test_voluntary_profile_revision_appends_full_versions(self):
        start = self.awaken()
        source = start["identity"]["description_event"]
        updated = self.step({"choice": "profile", "title": "Willow", "category": "name",
                             "body": "I have settled on a name that fits.", "evidence": source})
        self.assertEqual(updated["identity"]["name"], "Willow")
        self.assertEqual(updated["identity"]["id"], start["identity"]["id"])
        self.step({"choice": "profile", "title": "Self-description", "category": "self",
                   "body": "I am learning the reading room.", "evidence": source})
        with self.store.lock:
            versions = list(self.store.db.execute("SELECT category, body FROM profile_history ORDER BY event_id"))
        self.assertEqual([tuple(row) for row in versions], [
            ("self", "I am beginning at the Hearth."), ("name", "I have settled on a name that fits."),
            ("self", "I am learning the reading room."),
        ])
