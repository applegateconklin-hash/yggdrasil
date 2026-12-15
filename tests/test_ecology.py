from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
from threading import Event
import unittest

from tests.support import MockProvider, until
from yggdrasil.actions import Rejected
from yggdrasil.ecology import DEFAULT_POPULATIONS, GROUPS, Ecology, Habitat, initial_wildlife, protected
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.terrain import terrain
from yggdrasil.world import PLACES, route


class EcologyTests(unittest.TestCase):
    def test_seeded_instances_are_stable_and_protect_paths(self):
        habitat = Habitat(143)
        self.assertEqual(habitat.instances, Habitat(143).instances)
        self.assertNotEqual(habitat.instances, Habitat(144).instances)
        self.assertEqual(len({item["id"] for item in habitat.instances}), len(habitat.instances))
        counts = Counter(item["id"].rsplit("-", 1)[0] for item in habitat.instances)
        for group, expected, _ in GROUPS:
            self.assertEqual(counts[group], expected)
        for item in habitat.instances:
            self.assertFalse(protected(item["x"], item["y"], item["radius"]))
            self.assertEqual(item["ground"], terrain(item["x"], item["y"]))
        for site in ("north-wood", "west-wood", "wildflowers", "lookout", "east-bank", "west-clearing"):
            points = route("arrival", site, habitat.clear)
            self.assertTrue(points, site)
            self.assertTrue(all(habitat.clear(a, b) for a, b in zip(points, points[1:])))
            self.assertTrue(habitat.clear(points[-1], (PLACES[site]["x"], PLACES[site]["y"])))

    def test_wildlife_species_move_and_respond_to_light_and_wet_weather(self):
        habitat = Habitat(317)
        animals = initial_wildlife(habitat)
        origins = {animal["id"]: (animal["x"], animal["y"]) for animal in animals}
        received = defaultdict(set)
        ecology = Ecology(habitat, animals)
        self.assertEqual(Counter(animal["species"] for animal in animals), DEFAULT_POPULATIONS)
        for t in range(101):
            ecology.tick(t, sky={"daylight": True, "dusk": True, "wet": False})
            for animal in animals:
                received[animal["species"]].add(animal["state"])
        for name, behavior in [("squirrel", "forage"), ("songbird", "fly"), ("mouse", "walk"),
                               ("butterfly", "fly"), ("frog", "hop")]:
            self.assertIn(behavior, received[name])
            self.assertTrue(any((a["x"], a["y"]) != origins[a["id"]] for a in animals if a["species"] == name), name)
        for t in range(101, 180):
            ecology.tick(t, sky={"daylight": False, "dusk": True, "wet": True})
        self.assertTrue(all(a["state"] != "fly" for a in animals if a["species"] in {"songbird", "butterfly"}))
        frogs = [a for a in animals if a["species"] == "frog"]
        self.assertTrue(all(terrain(a["x"], a["y"]) == "bank" for a in frogs))
        light_rain = {"daylight": True, "dusk": False, "wet": True}
        for t in range(180, 205):
            ecology.tick(t, sky=light_rain)
        self.assertTrue(all(a["state"] == "rest" for a in animals if a["species"] == "butterfly"))
        self.assertTrue(any(a["cache"] for a in animals if a["species"] == "squirrel"))

    def test_environment_advances_during_inference_and_recovers(self):
        class HeldProvider(MockProvider):
            def complete(self, *_args):
                entered.set()
                release.wait(4)
                return {"choice": "awaken", "title": "Rowan", "body": "I live amid tall trees."}, {}

        entered, release = Event(), Event()
        self.addCleanup(release.set)
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / "world.sqlite3"
            sim = Simulation(Store(file), HeldProvider(), LocalArchive())
            try:
                self.assertTrue(entered.wait(2))
                before = sim.snapshot()
                until(lambda: sim.snapshot()["ecology"]["transitions"] > before["ecology"]["transitions"], timeout=3)
                after = sim.snapshot()
                self.assertTrue(after["status"]["busy"])
                self.assertIsNone(after["identity"])
                sim.admin("pause", {})
                with self.assertRaises(Rejected):
                    sim.admin("ecology", {"songbird": 999})
                sim.admin("ecology", {"songbird": 2})
                sim.admin("configure", {"quiet": True})
                expected = sim.snapshot()
            finally:
                release.set()
                sim.stop()
            reopened = Simulation(Store(file, create=False), MockProvider(), LocalArchive())
            try:
                state = reopened.snapshot()
                self.assertEqual(state["wildlife"], expected["wildlife"])
                self.assertEqual(state["ecology"]["populations"]["songbird"], 2)
                self.assertTrue(state["config"]["quiet"])
                self.assertTrue(state["status"]["paused"])
                self.assertEqual(reopened.static_world()["region"]["seed"], sim.region_seed)
            finally:
                reopened.stop()
            with closing(sqlite3.connect(file)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
