from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.support import MockProvider, until
from yggdrasil import companion, making
from yggdrasil.actions import Rejected, finish
from yggdrasil.knowledge import LocalArchive
from yggdrasil.memory import known_evidence
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class CompanionTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "companion.sqlite3"
        store = Store(self.path, terrain_seed=1138)
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(paused=True, retries=0)
            store.save(db, state)
        self.provider = MockProvider()
        self.sim = Simulation(store, self.provider, LocalArchive())
        self.addCleanup(self.sim.stop)
        self.step({"choice": "awaken", "title": "Rowan", "body": "I live in Birch Crossing."})

    def step(self, proposal):
        calls = len(self.provider.calls)
        self.provider.outputs.append(proposal)
        self.sim.admin("step", {})
        until(lambda: len(self.provider.calls) > calls and not self.sim.snapshot()["status"]["busy"])
        return self.sim.snapshot()

    def relocate_fixture(self, place):
        with self.sim.condition, self.sim.store.transaction() as db:
            state = self.sim.world(db)
            state["place"] = place
            finish(state, "idle", "Fixture relocation")
            self.sim.store.save(db, state)

    def test_adoption_is_optional_and_a_pet_survives_restart(self):
        away = self.step({"choice": "adopt", "title": "Too early"})
        self.assertIsNone(away["companion"])
        self.assertEqual(away["events"][0]["kind"], "rejected")
        self.relocate_fixture("garden")
        declined = self.step({"choice": "idle"})
        self.assertIsNone(declined["companion"])
        self.assertTrue(self.provider.calls[-1]["cat_nearby_for_adoption"])
        adopted = self.step({"choice": "adopt"})
        self.assertEqual(adopted["companion"]["name"], "")
        self.step({"choice": "name_companion", "title": "Sorrel"})
        self.step({"choice": "meet_companion:play"})
        self.step({"choice": "meet_companion:rest"})
        stored = self.sim.snapshot()["companion"]
        self.assertEqual(stored["familiarity"], 2)
        self.assertEqual(stored["name"], "Sorrel")
        self.assertEqual(stored["state"], "rest")
        with self.sim.store.lock:
            groups = dict(self.sim.store.db.execute("SELECT kind,count(*) FROM actors GROUP BY kind"))
        self.assertEqual(groups, {"resident": 1, "visitor": 1, "companion": 1})
        self.sim.stop()
        recovered = Simulation(Store(self.path, create=False), MockProvider(), LocalArchive())
        try:
            self.assertEqual(recovered.snapshot()["companion"], stored)
            self.assertEqual(recovered.snapshot()["identity"]["name"], "Rowan")
        finally:
            recovered.stop()

    def test_companion_follows_valid_motion_without_a_second_model(self):
        self.relocate_fixture("garden")
        self.step({"choice": "adopt", "title": "Sorrel"})
        self.step({"choice": "meet_companion:follow"})
        with self.sim.condition:
            before = self.sim.pet["x"], self.sim.pet["y"]
            start = self.sim.snapshot()["tick"] + 1
            companion.tick(self.sim.pet, start, (578, 399), self.sim.habitat.clear, {"wet": False})
            self.assertEqual(self.sim.pet["state"], "following")
            path = self.sim.pet["path"]
            self.assertTrue(all(self.sim.habitat.clear(a, b) for a, b in zip(path, path[1:])))
            companion.tick(self.sim.pet, start + .3, (578, 399), self.sim.habitat.clear, {"wet": False})
            self.assertNotEqual((self.sim.pet["x"], self.sim.pet["y"]), before)
        self.assertEqual(len(self.provider.calls), 3)

    def test_owner_and_resident_cannot_cover_the_cat_with_a_bench(self):
        placement = {"parcel": "garden", "kind": "bench", "x": 198, "y": 626}
        with self.assertRaisesRegex(Rejected, "cat's space"):
            self.sim.steward("place", placement)
        self.relocate_fixture("garden")
        self.step({"choice": "adopt", "title": "Sorrel"})
        with self.assertRaisesRegex(Rejected, "cat's space"):
            self.sim.steward("place", placement)
        with self.sim.store.transaction() as db:
            state = self.sim.store.state(db)
            event = self.sim.store.event(db, state, "fixture", "make", "Made an unplaced fixture bench.")
            bench = making.make_item(db, event, self.sim.store.resident_id, "bench", "bench", "Bench", radius=21)
        result = self.step({"choice": f"place_piece:{bench}", "x": placement["x"], "y": placement["y"]})
        self.assertEqual(result["events"][0]["kind"], "rejected")
        self.assertIn("cat's space", result["events"][0]["summary"])
        self.assertFalse(result["world_items"])
        self.assertEqual((result["companion"]["x"], result["companion"]["y"]), companion.OPPORTUNITY)

    def test_legacy_cat_overlap_can_exit_without_crossing_the_bench(self):
        self.relocate_fixture("garden")
        self.step({"choice": "adopt", "title": "Sorrel"})
        self.step({"choice": "meet_companion:follow"})
        with self.sim.condition, self.sim.store.transaction() as db:
            state = self.sim.store.state(db)
            event = self.sim.store.event(db, state, "fixture", "place", "An older world placed this bench.")
            making.make_item(db, event, self.sim.store.resident_id, "bench", "bench", "Bench",
                             spot=(198, 626), radius=21)
            pet = self.sim.pet
            start = (pet["x"], pet["y"])

            def clearance(a, b):
                return self.sim.habitat.clear(a, b) and not making.blocked(db, a, b, allow_exit=True)

            self.assertFalse(clearance(start, start))
            self.assertFalse(clearance(start, (178, 639)))
            companion.tick(pet, state["tick"] + 1, (178, 639), clearance, {"wet": False})
            self.assertEqual((pet["x"], pet["y"]), start)
            self.assertEqual(pet["state"], "following")
            companion.tick(pet, pet["end"], (178, 639), clearance, {"wet": False})
            moved = (pet["x"], pet["y"])
            self.assertTrue(clearance(moved, moved))
            self.assertFalse(clearance(moved, start))
            self.assertTrue(pet["following"])
            self.assertEqual(pet["name"], "Sorrel")
            self.assertEqual(db.execute("SELECT COUNT(*) FROM world_items").fetchone()[0], 1)

    def test_synthetic_actor_cannot_read_resident_memory_or_control_companion(self):
        self.relocate_fixture("garden")
        self.step({"choice": "adopt", "title": "Sorrel"})
        with self.sim.store.transaction() as db:
            state = self.sim.world(db)
            db.execute("INSERT INTO actors VALUES ('fixture-b', 'fixture', NULL)")
            source = self.sim.store.event(db, state, "inhabitant", "inspect", "A fixture memory", witness="fixture-b")
            self.sim.store.remember(db, source, "experience", "Rare nacre lantern", actor="fixture-b")
            self.assertFalse(known_evidence(db, source, actor=self.sim.store.resident_id))
            self.assertTrue(known_evidence(db, source, actor="fixture-b"))
            self.assertFalse(any(item["event_id"] == source for item in self.sim.store.recall(db, "nacre")))
            self.assertEqual(self.sim.store.recall(db, "nacre", actor="fixture-b")[0]["event_id"], source)
            pet = companion.read(db, self.sim.store.resident_id)
            self.assertIsNone(companion.read(db, "fixture-b"))
            with self.assertRaises(companion.CompanionRejected):
                companion.interaction(db, pet, "fixture-b", source, "take")
