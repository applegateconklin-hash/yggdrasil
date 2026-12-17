import json
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import perf_counter
import unittest

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock
from yggdrasil import cognitive, migrations
from yggdrasil.actions import Rejected, offer
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class CognitiveWorkspaceTests(unittest.TestCase):
    def test_each_subsystem_switch_is_independent(self):
        expected = {"memory": {"episodic_memory", "semantic_memory"},
                    "working": {"working"}, "procedural": {"procedural"},
                    "curiosity": {"curiosity"}, "interests": {"observed_engagement"},
                    "intentions": {"intention_steps"}, "learning": {"learning"}}
        with TemporaryDirectory() as root:
            sim, provider = self.make(Path(root) / "world.sqlite3")
            self.drive(sim, provider, "awaken", title="Alder", body="I am beginning.")
            with sim.store.lock:
                state = sim.world(sim.store.db)
                for switch, sections in expected.items():
                    state["config"]["cognitive"] = {switch: True}
                    self.assertEqual(set(cognitive.project(sim.store.db, state, {"idle": "Wait"}, "Hearth")),
                                     sections)
            with self.assertRaises(Rejected):
                Simulation.configuration(state["config"], {"cognitive": {"unknown": True}})
            sim.stop()

    def test_frame_assembly_is_bounded_at_ten_thousand_events(self):
        with TemporaryDirectory() as root:
            with closing(Store(Path(root) / "large.sqlite3")) as store:
                with store.transaction() as db:
                    state = store.state(db)
                    state["identity"] = {"id": store.resident_id, "name": "Alder"}
                    state["config"]["cognitive"] = {key: True for key in cognitive.SWITCHES}
                    for n in range(10_000):
                        state["tick"] = n * 2
                        store.event(db, state, "inhabitant", "idle", "Waited.", choice="idle")
                    store.save(db, state)
                start = perf_counter()
                frame = cognitive.project(store.db, state,
                                          {"idle": "Wait", "move:garden": "Garden"}, "Hearth")
                self.assertLess((perf_counter() - start) * 1000, 100)
                self.assertLessEqual(len(json.dumps(frame).encode()), 2400)
                self.assertEqual(frame["curiosity"]["repeated_outcomes"][0]["long_count"], 10_000)

    def make(self, path):
        store = Store(path)
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(paused=False, interval=2, retries=0)
            store.save(db, state)
        provider = MockProvider()
        simulation = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True)
        return simulation, provider

    @staticmethod
    def drive(simulation, provider, choice, **fields):
        provider.outputs.append({"choice": choice, **fields})
        simulation.advance_to_ready()
        simulation.controlled_decision()
        with simulation.store.lock:
            return simulation.store.db.execute(
                "SELECT id,kind FROM events WHERE origin='inhabitant' ORDER BY id DESC LIMIT 1").fetchone()

    def test_disabled_defaults_and_validated_resident_project_steps(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "world.sqlite3"
            sim, provider = self.make(path)
            self.drive(sim, provider, "awaken", title="Alder", body="I am beginning.")
            intent = self.drive(sim, provider, "intent_start", title="Read and make", body="Begin with a note.")
            with sim.store.lock:
                state = sim.world(sim.store.db)
                offered = offer(state, sim.store.db, sim.store, sim.archive, sim.habitat,
                                sim.presence, sim.research, sim.ecology.animals)
                self.assertNotIn(f"intent_step_add:{intent['id']}", offered)
            with sim.store.transaction() as db:
                state = sim.store.state(db)
                state["config"]["cognitive"] = {"intentions": True}
                sim.store.save(db, state)
            with sim.store.lock:
                state = sim.world(sim.store.db)
                offered = offer(state, sim.store.db, sim.store, sim.archive, sim.habitat,
                                sim.presence, sim.research, sim.ecology.animals)
                self.assertIn(f"intent_step_add:{intent['id']}", offered)
            self.drive(sim, provider, f"intent_step_add:{intent['id']}", body="Inspect the desk")
            with sim.store.lock:
                step = sim.store.db.execute("SELECT id,status FROM intention_steps").fetchone()
            self.assertEqual(step["status"], "open")
            inspection = self.drive(sim, provider, "inspect:desk")
            self.drive(sim, provider, f"intent_step_update:{step['id']}",
                       step_status="completed", evidence=inspection["id"])
            with sim.store.lock:
                row = sim.store.db.execute("SELECT status,evidence_event FROM intention_steps").fetchone()
                self.assertEqual(tuple(row), ("completed", inspection["id"]))
            self.drive(sim, provider, f"intent_step_add:{intent['id']}",
                       body="Inspect the desk again", link="inspect:desk",
                       prerequisite=step["id"])
            with sim.store.lock:
                linked = sim.store.db.execute("SELECT max(id) FROM intention_steps").fetchone()[0]
                projected = cognitive.steps(sim.store.db, sim.store.resident_id)
                self.assertEqual(projected[0]["prerequisite_status"], "completed")
                count = sim.store.db.execute("SELECT count(*) FROM events").fetchone()[0]
            with self.assertRaises(Rejected), sim.store.transaction() as db:
                sim.actions.execute(db, sim.world(db),
                                    {"choice": f"intent_step_update:{linked}",
                                     "step_status": "completed", "evidence": intent["id"]},
                                    "invalid-step-proof", {})
            with sim.store.lock:
                self.assertEqual(sim.store.db.execute("SELECT count(*) FROM events").fetchone()[0], count)
            sim.stop()
            with closing(Store(path, create=False)) as reopened:
                row = reopened.db.execute("SELECT status,evidence_event FROM intention_steps").fetchone()
                self.assertEqual(tuple(row), ("completed", inspection["id"]))

    def test_project_step_provenance_and_voluntary_lifecycle(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "world.sqlite3"
            sim, provider = self.make(path)
            self.drive(sim, provider, "awaken", title="Alder", body="I am beginning.")
            old_inspection = self.drive(sim, provider, "inspect:desk")
            intention = self.drive(sim, provider, "intent_start", title="Inspect something",
                                   body="I may look at the desk.")
            with sim.store.transaction() as db:
                state = sim.store.state(db)
                state["config"]["cognitive"] = {"intentions": True, "learning": True}
                sim.store.save(db, state)
            self.drive(sim, provider, f"intent_step_add:{intention['id']}",
                       body="Inspect the desk", link="inspect:desk")
            with sim.store.lock:
                step_id = sim.store.db.execute("SELECT id FROM intention_steps").fetchone()[0]

            def reject(evidence):
                with self.assertRaises(Rejected), sim.store.transaction() as db:
                    sim.actions.execute(db, sim.world(db),
                                        {"choice": f"intent_step_update:{step_id}",
                                         "step_status": "completed", "evidence": evidence},
                                        f"bad-proof-{evidence}", {})

            # Earlier activity, another actor's activity, and an unrelated resident
            # event cannot be relabeled as completion of the linked step.
            reject(old_inspection["id"])
            with sim.store.transaction() as db:
                db.execute("INSERT INTO actors(id,kind) VALUES('other-resident','resident')")
                foreign = sim.store.event(db, sim.store.state(db), "inhabitant", "inspect",
                                          "Another resident inspected the desk.",
                                          witness="other-resident", choice="inspect:desk")
            reject(foreign)
            unrelated = self.drive(sim, provider, "idle")
            reject(unrelated["id"])
            with sim.store.lock:
                row = sim.store.db.execute("SELECT status,evidence_event FROM intention_steps WHERE id=?",
                                           (step_id,)).fetchone()
                self.assertEqual(tuple(row), ("open", None))

            # A currently unavailable link cannot be authored as a step.
            with self.assertRaises(Rejected), sim.store.transaction() as db:
                sim.actions.execute(db, sim.world(db),
                                    {"choice": f"intent_step_add:{intention['id']}",
                                     "body": "Go elsewhere", "link": "move:unreachable"},
                                    "stale-link", {})
            self.drive(sim, provider, f"intent_update:{intention['id']}", status="paused")
            with sim.store.lock:
                self.assertEqual(cognitive.steps(sim.store.db, sim.store.resident_id)[0]["status"], "open")
            inspection = self.drive(sim, provider, "inspect:desk")
            self.drive(sim, provider, f"intent_step_update:{step_id}",
                       step_status="completed", evidence=inspection["id"])
            self.drive(sim, provider, f"intent_step_add:{intention['id']}",
                       body="Maybe inspect again", link="inspect:desk", prerequisite=step_id)
            with sim.store.lock:
                dependent = cognitive.steps(sim.store.db, sim.store.resident_id)[0]
                self.assertEqual(dependent["prerequisite_status"], "completed")
                dependent_id = dependent["id"]
            self.drive(sim, provider, f"intent_update:{intention['id']}", status="abandoned")
            with sim.store.lock:
                self.assertEqual(cognitive.steps(sim.store.db, sim.store.resident_id), [])
                self.assertEqual(sim.store.db.execute("SELECT count(*) FROM intention_steps").fetchone()[0], 2)
            self.drive(sim, provider, f"intent_update:{intention['id']}", status="active")
            with sim.store.lock:
                self.assertEqual(len(cognitive.steps(sim.store.db, sim.store.resident_id)), 2)
            sim.stop()
            with closing(Store(path, create=False)) as reopened:
                reopened_steps = cognitive.steps(reopened.db, reopened.resident_id)
                self.assertEqual(len(reopened_steps), 2)
                self.assertEqual(reopened_steps[0]["prerequisite_status"], "completed")
                self.assertEqual(reopened_steps[0]["expected_choice"], "inspect:desk")
                self.assertEqual(reopened.db.execute("SELECT evidence_event FROM intention_steps WHERE id=?",
                                                     (step_id,)).fetchone()[0], inspection["id"])
                resumed_provider = MockProvider()
                resumed = Simulation(reopened, resumed_provider, LocalArchive(),
                                     clock=VirtualClock(), controlled=True)
                def snapshot():
                    return (reopened.db.execute("SELECT state FROM world WHERE id=1").fetchone()[0],
                            reopened.db.execute("SELECT count(*) FROM events").fetchone()[0],
                            tuple(reopened.db.execute(
                                "SELECT status,evidence_event,updated_event FROM intention_steps WHERE id=?",
                                (dependent_id,)).fetchone()))

                unchanged = snapshot()
                with self.assertRaises(Rejected), reopened.transaction() as db:
                    resumed.actions.execute(db, resumed.world(db),
                                            {"choice": f"intent_step_update:{dependent_id}",
                                             "step_status": "completed", "evidence": inspection["id"]},
                                            "post-restart-stale-proof", {})
                self.assertEqual(snapshot(), unchanged)
                wrong_action = self.drive(resumed, resumed_provider, "idle")
                unchanged = snapshot()
                with self.assertRaises(Rejected), reopened.transaction() as db:
                    resumed.actions.execute(db, resumed.world(db),
                                            {"choice": f"intent_step_update:{dependent_id}",
                                             "step_status": "completed", "evidence": wrong_action["id"]},
                                            "post-restart-wrong-action", {})
                self.assertEqual(snapshot(), unchanged)
                new_inspection = self.drive(resumed, resumed_provider, "inspect:desk")
                self.drive(resumed, resumed_provider, f"intent_step_update:{dependent_id}",
                           step_status="completed", evidence=new_inspection["id"])
                self.assertEqual(reopened.db.execute(
                    "SELECT evidence_event FROM intention_steps WHERE id=?",
                    (dependent_id,)).fetchone()[0], new_inspection["id"])

    def test_index_rebuild_and_bounded_independent_projections(self):
        with TemporaryDirectory() as root:
            sim, provider = self.make(Path(root) / "world.sqlite3")
            self.drive(sim, provider, "awaken", title="Alder", body="I am beginning.")
            self.drive(sim, provider, "reflect", title="Wood", body="I considered wood and grain.")
            self.drive(sim, provider, "reflect", title="Timber", body="I considered wood and grain again.")
            with sim.store.transaction() as db:
                state = sim.store.state(db)
                state["config"]["cognitive"] = {key: True for key in cognitive.SWITCHES}
                sim.store.save(db, state)
                indexed = db.execute("SELECT count(*) FROM cognitive_memory_index").fetchone()[0]
                self.assertGreater(indexed, 0)
                self.assertEqual(cognitive.rebuild_memory_index(db), indexed)
                self.assertEqual(cognitive.rebuild_exposures(db), db.execute(
                    "SELECT count(*) FROM cognitive_exposures").fetchone()[0])
                journals = db.execute(
                    "SELECT source_event,category,basis FROM cognitive_memory_index "
                    "WHERE category='journal' ORDER BY source_event").fetchall()
                self.assertEqual(len(journals), 2)
                self.assertTrue(all(row["basis"] == "authored" for row in journals))
            self.drive(sim, provider, "idle")
            seen = provider.calls[-1]
            self.assertLessEqual(len(json.dumps(seen["cognitive"]).encode()), 2400)
            self.assertIn("reflect", seen["choices"])
            self.assertLessEqual(sum(item["category"] == "journal"
                                     for item in seen["cognitive"]["episodic_memory"]), 1)
            self.assertIn("curiosity", seen["cognitive"])
            self.assertGreaterEqual(seen["cognitive"]["curiosity"]["journal_topic_overlap_in_sample"], 1)
            self.assertIn("observed_engagement", seen["cognitive"])
            self.assertEqual(seen["recalled_memory"], [])
            sim.stop()

    def test_additive_staged_migration_retains_original_records(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "staged.sqlite3"
            sim, provider = self.make(path)
            self.drive(sim, provider, "awaken", title="Alder", body="I am beginning.")
            self.drive(sim, provider, "reflect", title="Journal", body="A first observation.")
            sim.stop()
            with closing(sqlite3.connect(path)) as db:
                names = ("world", "events", "memories", "artifacts", "library_works",
                         "reading_progress", "profile_history", "intentions")
                before = {name: db.execute(f"SELECT * FROM {name}").fetchall() for name in names}
                db.execute("DROP TABLE cognitive_exposures")
                db.execute("ALTER TABLE intention_steps DROP COLUMN prerequisite_step")
                db.execute("DROP TABLE intention_steps")
                db.execute("DROP TABLE cognitive_memory_index")
                db.execute("DELETE FROM schema_migrations WHERE version IN (13,14,15)")
                db.execute("PRAGMA user_version=12")
                db.commit()
                self.assertEqual(migrations.upgrade(db), 12)
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 15)
                self.assertEqual({name: db.execute(f"SELECT * FROM {name}").fetchall()
                                  for name in names}, before)
                self.assertGreater(db.execute("SELECT count(*) FROM cognitive_memory_index").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
