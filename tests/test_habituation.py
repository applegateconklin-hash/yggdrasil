from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.support import MockProvider
from yggdrasil import habituation
from yggdrasil.actions import offer
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class HabituationTests(unittest.TestCase):
    def setUp(self):
        self.state = {"place": "home", "tick": 0, "activity": {}}
        self.actor = "resident-a"
        self.event = 0

    def log(self, choice, *, scene="scene-1", actor=None, seconds=11, details=None, **kwargs):
        self.event += 1
        self.state["tick"] += seconds
        habituation.record(self.state, actor or self.actor, tick=self.state["tick"], event=self.event,
                           choice=choice, details=details or {}, place=self.state["place"], scene=scene, **kwargs)

    @property
    def history(self):
        return self.state[habituation.STATE][self.actor]

    def signals(self, choices=(), scene="scene-1", subjects=None, plans=()):
        return habituation.projection(self.state, self.actor, choices, scene, {"home"}, {"old"},
                                      subjects or {}, plans)

    def test_repeated_journal_theme_without_reusing_title_and_distinct_discovery(self):
        journals = [
            "I thought about the river bank, moving water, stones, and patient observation of currents.",
            "Patient observation of the river currents revealed moving water, rough stones, and a steep bank.",
            "The river bank holds stones. Patient observation follows the moving water and its currents.",
        ]
        for journal in journals:
            self.log("reflect", journal=journal)
        self.assertEqual(len(self.history["themes"]), 1)
        self.assertIn("reflect_same_theme", self.signals()["repetition_recent_medium_long"])
        self.log("reflect", journal="Experimented with a balanced wooden lever to measure torque and mechanical advantage.")
        self.assertEqual(len(self.history["themes"]), 2)
        self.assertNotIn("reflect_same_theme", self.signals()["repetition_recent_medium_long"])
        self.assertNotIn("river bank", json.dumps(self.history))

    def test_same_book_reopened_differs_from_new_sections_and_productive_projects(self):
        for _ in range(4):
            self.log("read:old", details={"new_passage": False}, subject="Nature")
        first = self.signals()
        self.assertIn("book:old", first["repetition_recent_medium_long"])
        self.assertEqual(first["repeated_voluntary_engagement"], [])
        for choice in ("next_page:old", "read_unread:old", "next_page:old"):
            self.log(choice, details={"new_passage": True}, subject="Nature")
        self.assertNotIn("book:old", self.signals()["repetition_recent_medium_long"])
        self.assertIn("Nature", self.signals()["repeated_voluntary_engagement"])
        self.log("revise:creation-1", changed_writing=True)
        self.log("revise:creation-1", changed_writing=True)
        self.log("idle")
        self.assertIn("revise:creation-1", self.signals(("revise:creation-1", "idle"))["ways_to_continue"])
        self.assertIn("writing", self.signals()["repeated_voluntary_engagement"])

    def test_idle_observation_recovery_and_voluntary_alternatives(self):
        options = ("move:library", "read:old", "read:new", "make:bench", "inspect:bed", "rest", "idle")
        for _ in range(5):
            self.log("idle")
        idle = self.history["exposures"]["idle"]
        short, medium, long = habituation.pressure(idle, self.state["tick"])
        self.assertGreater(long, medium)
        self.assertGreater(medium, short)
        alternatives = self.signals(options, subjects={"new": "Botany"})
        self.assertEqual(alternatives["possible_discoveries"],
                         {"unvisited": "move:library", "unfamiliar_subject": "read:new",
                          "untried_practical": "make:bench"})
        self.log("idle", purposeful_wait=True)
        self.assertLess(self.history["exposures"]["idle"]["p"][0], short)
        for _ in range(4):
            self.log("rest")
            self.log("inspect:bed")
        self.assertIn("inspect:bed", self.signals()["repetition_recent_medium_long"])
        self.assertEqual(self.history["exposures"]["rest"]["p"], [0, 0, 0])
        self.assertEqual(self.signals(scene="scene-2")["local_scene"], "changed")
        self.log("inspect:bed", scene="scene-2")
        self.assertLess(self.history["exposures"]["inspect:bed"]["p"][0], 1.6)
        self.assertEqual(self.signals(scene="scene-2")["local_scene"], "familiar conditions")
        self.state["tick"] += habituation.HALF_LIVES[-1] * 6
        self.assertEqual(self.signals(options, scene="scene-2")["repetition_recent_medium_long"], {})

    def test_engagement_is_independent_and_bounded(self):
        self.log("make:bench")
        self.log("make:bench")
        self.log("make:bench")
        self.assertIn("making objects", self.signals()["repeated_voluntary_engagement"])
        self.log("plant:seeds", actor="resident-b")
        other = habituation.projection(self.state, "resident-b", (), "scene-1", (), (), {}, ())
        self.assertEqual(other["repeated_voluntary_engagement"], [])
        self.log("plant:seeds")
        self.log("tend:seedbed")
        self.log("tend:seedbed")
        self.assertIn("plant care", self.signals()["repeated_voluntary_engagement"])
        for index in range(120):
            self.log(f"inspect:fixture-{index}")
        self.assertLessEqual(len(self.history["exposures"]), habituation.EXPOSURE_LIMIT)
        self.state["tick"] += habituation.HALF_LIVES[-1] * 6
        self.assertEqual(self.signals()["repeated_voluntary_engagement"], [])

    def test_scene_tracks_real_conditions_without_continuous_noise(self):
        direct = {"terrain": "indoors", "objects": [{"id": "desk", "x": 2}],
                  "plants_and_landscape": [], "wildlife": [], "people": []}
        clear = {"label": "Clear", "daylight": True, "clock_epoch": 1}
        rain = {"label": "Rain", "daylight": True, "clock_epoch": 2}
        inside = habituation.scene_stamp(direct, clear, {}, [])
        self.assertEqual(inside, habituation.scene_stamp(direct, rain, {}, []))
        self.assertNotEqual(inside, habituation.scene_stamp(direct, rain, {"wood": 2}, []))
        direct["terrain"] = "grass"
        outdoors = habituation.scene_stamp(direct, clear, {}, [])
        self.assertNotEqual(outdoors, habituation.scene_stamp(direct, rain, {}, []))
        direct["objects"][0]["x"] = 5
        self.assertEqual(outdoors, habituation.scene_stamp(direct, clear, {}, []))

    def test_ordinary_actions_remain_legal_and_state_survives_restart(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "world.sqlite3"
            store = Store(path, terrain_seed=333)
            sim = Simulation(store, MockProvider(), LocalArchive(), held=True)
            try:
                with store.transaction() as db:
                    state = store.state(db)
                    sim.actions.execute(db, state, {"choice": "awaken", "title": "Alder", "body": "I am here."},
                                        "awaken", {})
                    choices_before = offer(state, db, store, sim.archive, sim.habitat, sim.presence, sim.research)
                    self.assertNotIn("habituation", json.loads(sim.observation(db, state, choices_before)))
                    state["config"] = sim.configuration(state["config"], {"habituation": True})
                    self.assertEqual(choices_before,
                                     offer(state, db, store, sim.archive, sim.habitat, sim.presence, sim.research))
                    for index in range(5):
                        sim.actions.execute(db, state, {"choice": "idle"}, f"idle-{index}", {})
                    before = json.loads(json.dumps(state[habituation.STATE]))
                    observed = json.loads(sim.observation(db, state, choices_before))
                    self.assertIn("idle", observed["habituation"]["repetition_recent_medium_long"])
                    self.assertEqual(before, state[habituation.STATE])
                    sim.actions.execute(db, state, {"choice": "idle"}, "idle-4", {})
                    self.assertEqual(before, state[habituation.STATE])
                    state["config"] = sim.configuration(state["config"], {"model": "gpt-oss:20b"})
                    store.save(db, state)
            finally:
                sim.stop()
            with closing(Store(path, create=False)) as reopened:
                retained = reopened.state(reopened.db)
                self.assertEqual(retained[habituation.STATE], before)
                self.assertEqual(retained["config"]["model"], "gpt-oss:20b")


if __name__ == "__main__":
    unittest.main()
