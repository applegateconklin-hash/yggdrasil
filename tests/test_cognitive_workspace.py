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
from yggdrasil.memory import known_evidence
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

    def test_older_relevant_memory_and_visibility_survive_rebuild(self):
        with TemporaryDirectory() as root:
            with closing(Store(Path(root) / "memories.sqlite3")) as store:
                actor = store.resident_id
                with store.transaction() as db:
                    db.execute("INSERT INTO actors VALUES ('fixture-b', 'fixture', NULL)")
                    state = store.state(db)
                    state["identity"] = {"id": actor, "name": "Alder"}
                    state["config"]["cognitive"] = {"memory": True}
                    old = store.event(db, state, "world", "observe", "Saw a lantern.", witness=actor)
                    store.remember(db, old, "experience", "A rare nacre lantern lit the river.")
                    visitor = store.event(db, state, "visitor", "say", "A visitor spoke.")
                    store.remember(db, visitor, "conversation", "The visitor discussed a nacre lantern.")
                    learned = store.event(db, state, "inhabitant", "read", "Read about nacre.")
                    store.remember(db, learned, "discovery", "Nacre forms in layered shells.")
                    hidden = store.event(db, state, "visitor", "arrive", "Visitor arrived.")
                    store.remember(db, hidden, "experience", "A nacre lantern was secretly carried.")
                    other = store.event(db, state, "world", "observe", "Another resident saw a light.",
                                        witness="fixture-b")
                    store.remember(db, other, "experience", "Fixture B saw a nacre lantern.",
                                   actor="fixture-b")
                    for n in range(300):
                        state["tick"] += 1
                        event = store.event(db, state, "world", "observe", "Ordinary stone.",
                                            witness=actor)
                        store.remember(db, event, "experience", f"Ordinary stone number {n}.")
                    store.save(db, state)
                    before = [tuple(row) for row in db.execute(
                        "SELECT * FROM cognitive_memory_index ORDER BY memory_id")]
                    start = perf_counter()
                    frame = cognitive.project(db, state, {"idle": "Wait"}, "Hearth",
                                              "Tell me about the nacre lantern.")
                    lookup_ms = (perf_counter() - start) * 1000
                    found = {row["source_event"]: row for row in frame["episodic_memory"]}
                    self.assertIn(old, found)
                    self.assertIn(visitor, found)
                    self.assertNotIn(hidden, found)
                    self.assertNotIn(other, found)
                    self.assertEqual(found[old]["basis"], "experienced")
                    self.assertEqual(found[visitor]["basis"], "communicated")
                    self.assertEqual(frame["semantic_memory"][0]["source_event"], learned)
                    self.assertEqual(frame["semantic_memory"][0]["basis"], "learned")
                    self.assertFalse(known_evidence(db, hidden, actor=actor))
                    self.assertFalse(known_evidence(db, other, actor=actor))
                    self.assertLess(lookup_ms, 500)
                    self.assertEqual(cognitive.rebuild_memory_index(db), len(before))
                    self.assertEqual([tuple(row) for row in db.execute(
                        "SELECT * FROM cognitive_memory_index ORDER BY memory_id")], before)
                    self.assertEqual(cognitive.project(db, state, {"idle": "Wait"}, "Hearth",
                                                       "nacre lantern"), frame)

    def test_direct_conversation_cue_precedes_many_context_terms(self):
        with TemporaryDirectory() as root:
            with closing(Store(Path(root) / "cue.sqlite3")) as store:
                actor = store.resident_id
                with store.transaction() as db:
                    state = store.state(db)
                    state["identity"] = {"id": actor, "name": "Alder"}
                    state["config"]["cognitive"] = {"memory": True}
                    direct = store.event(db, state, "world", "observe", "Saw a nacre shell.", witness=actor)
                    store.remember(db, direct, "experience", "A nacre shell was beside the path.")
                    context = store.event(db, state, "world", "observe", "Saw a trail.", witness=actor)
                    store.remember(db, context, "experience",
                                   "Birch Crossing Foundry Garden Woodland Archive trail signs.")
                    frame = cognitive.project(db, state, {"idle": "Wait"},
                                              "Birch Crossing Foundry Garden Woodland Archive", "nacre")
                    self.assertEqual(frame["episodic_memory"][0]["source_event"], direct)
                    self.assertEqual(frame["episodic_memory"][1]["source_event"], context)

    def test_legacy_index_tail_cue_and_high_cardinality_keep_visibility_and_ties(self):
        with TemporaryDirectory() as root:
            with closing(Store(Path(root) / "tail.sqlite3")) as store:
                actor = store.resident_id
                with store.transaction() as db:
                    db.execute("INSERT INTO actors VALUES ('fixture-other', 'fixture', NULL)")
                    state = store.state(db)
                    state["identity"] = {"id": actor, "name": "Alder"}
                    state["config"]["cognitive"] = {"memory": True}
                    content = " ".join(f"word{n:03d}" for n in range(120)) + " rareanchor"
                    tail = store.event(db, state, "world", "observe", "Saw an old note.", witness=actor)
                    store.remember(db, tail, "experience", content)
                    memory_id = db.execute("SELECT id FROM memories WHERE event_id=?", (tail,)).fetchone()[0]
                    indexed = db.execute("SELECT terms FROM cognitive_memory_index WHERE memory_id=?",
                                         (memory_id,)).fetchone()[0]
                    self.assertNotIn("rareanchor", json.loads(indexed))
                    self.assertIsNotNone(db.execute(
                        "SELECT 1 FROM memory_terms WHERE memory_id=? AND term='rareanchor'",
                        (memory_id,)).fetchone())
                    hidden = store.event(db, state, "world", "observe", "Other resident's note.",
                                         witness="fixture-other")
                    store.remember(db, hidden, "experience", "rareanchor in private note.",
                                   actor="fixture-other")
                    for n in range(310):
                        state["tick"] += 1
                        event = store.event(db, state, "world", "observe", "Ordinary scene.", witness=actor)
                        store.remember(db, event, "experience", f"Ordinary scene number {n}.")
                    tied_a = store.event(db, state, "world", "observe", "Found a clue.", witness=actor)
                    store.remember(db, tied_a, "experience", "Nacre clue by the desk.")
                    tied_b = store.event(db, state, "world", "observe", "Found another clue.", witness=actor)
                    store.remember(db, tied_b, "experience", "Nacre clue by the window.")
                    frame = cognitive.project(db, state, {"idle": "Wait"}, "Hearth", "rareanchor")
                    found = [row["source_event"] for row in frame["episodic_memory"]]
                    self.assertIn(tail, found)
                    self.assertNotIn(hidden, found)
                    tied = cognitive.project(db, state, {"idle": "Wait"}, "Hearth", "nacre")
                    self.assertEqual([row["source_event"] for row in tied["episodic_memory"][:2]],
                                     [tied_b, tied_a])

    def test_recent_tail_cue_survives_per_term_candidate_cap(self):
        with TemporaryDirectory() as root:
            with closing(Store(Path(root) / "many.sqlite3")) as store:
                actor = store.resident_id
                with store.transaction() as db:
                    state = store.state(db)
                    state["identity"] = {"id": actor, "name": "Alder"}
                    state["config"]["cognitive"] = {"memory": True}
                    target = store.event(db, state, "world", "observe", "Noted an uncommon pattern.",
                                         witness=actor)
                    store.remember(db, target, "experience",
                                   " ".join(f"word{n:03d}" for n in range(120))
                                   + " rareanchor secondanchor")
                    for n in range(50):
                        state["tick"] += 1
                        event = store.event(db, state, "world", "observe", "A repeated marker.",
                                            witness=actor)
                        store.remember(db, event, "experience", f"rareanchor marker number {n}.")
                    frame = cognitive.project(db, state, {"idle": "Wait"}, "Hearth",
                                              "rareanchor secondanchor")
                    self.assertEqual(frame["episodic_memory"][0]["source_event"], target)

    def test_secondary_admitted_old_candidate_keeps_direct_tail_hit(self):
        with TemporaryDirectory() as root:
            with closing(Store(Path(root) / "union.sqlite3")) as store:
                actor = store.resident_id
                with store.transaction() as db:
                    db.execute("INSERT INTO actors VALUES ('unseen-actor', 'fixture', NULL)")
                    state = store.state(db)
                    state["identity"] = {"id": actor, "name": "Alder"}
                    state["config"]["cognitive"] = {"memory": True}
                    target = store.event(db, state, "world", "observe", "Old selective clue.",
                                         witness=actor)
                    store.remember(db, target, "experience",
                                   "birchseal " + " ".join(f"word{n:03d}" for n in range(120))
                                   + " rareanchor")
                    target_id = db.execute("SELECT id FROM memories WHERE event_id=?",
                                           (target,)).fetchone()[0]
                    self.assertNotIn("rareanchor", json.loads(db.execute(
                        "SELECT terms FROM cognitive_memory_index WHERE memory_id=?",
                        (target_id,)).fetchone()[0]))
                    self.assertIsNotNone(db.execute(
                        "SELECT 1 FROM memory_terms WHERE memory_id=? AND term='rareanchor'",
                        (target_id,)).fetchone())
                    for n in range(50):
                        state["tick"] += 1
                        event = store.event(db, state, "world", "observe", "Frequent marker.",
                                            witness=actor)
                        store.remember(db, event, "experience", f"rareanchor marker number {n}.")
                    self.assertNotIn(target_id, [row[0] for row in db.execute(
                        "SELECT memory_id FROM memory_terms WHERE term='rareanchor' "
                        "ORDER BY memory_id DESC LIMIT 40")])
                    for n in range(310):
                        state["tick"] += 1
                        event = store.event(db, state, "world", "observe", "Ordinary scene.",
                                            witness=actor)
                        store.remember(db, event, "experience", f"Ordinary scene number {n}.")
                    self.assertNotIn(target_id, [row[0] for row in db.execute(
                        "SELECT memory_id FROM cognitive_memory_index WHERE actor=? "
                        "ORDER BY memory_id DESC LIMIT 128", (actor,))])
                    hidden = store.event(db, state, "world", "observe", "Other resident clue.",
                                         witness="unseen-actor")
                    store.remember(db, hidden, "experience", "birchseal rareanchor private clue.",
                                   actor="unseen-actor")
                    frame = cognitive.project(db, state, {"idle": "Wait"}, "birchseal", "rareanchor")
                    found = [row["source_event"] for row in frame["episodic_memory"]]
                    self.assertEqual(found[0], target)
                    self.assertNotIn(hidden, found)

    def test_candidate_hit_lookup_chunks_large_bounded_union(self):
        with TemporaryDirectory() as root:
            with closing(Store(Path(root) / "chunks.sqlite3")) as store:
                actor = store.resident_id
                with store.transaction() as db:
                    state = store.state(db)
                    state["identity"] = {"id": actor, "name": "Alder"}
                    state["config"]["cognitive"] = {"memory": True}
                    terms = [f"topic{group:03d}" for group in range(7)]
                    latest = []
                    for term in terms:
                        for n in range(40):
                            state["tick"] += 1
                            event = store.event(db, state, "world", "observe", "A bounded cue.",
                                                witness=actor)
                            store.remember(db, event, "experience", f"{term} numbered observation {n}.")
                            latest.append(event)
                    self.assertEqual(db.execute(
                        "SELECT count(DISTINCT memory_id) FROM memory_terms WHERE term IN "
                        "('topic000','topic001','topic002','topic003','topic004','topic005','topic006')"
                    ).fetchone()[0], 280)
                    frame = cognitive.project(db, state, {"idle": "Wait"}, "Hearth", " ".join(terms))
                    self.assertEqual([row["source_event"] for row in frame["episodic_memory"][:2]],
                                     [latest[-1], latest[-2]])

    def test_journal_dedup_and_pending_visitor_cue_are_model_visible(self):
        with TemporaryDirectory() as root:
            sim, provider = self.make(Path(root) / "world.sqlite3")
            self.drive(sim, provider, "awaken", title="Alder", body="I am beginning.")
            with sim.store.transaction() as db:
                state = sim.world(db)
                state["config"]["cognitive"] = {"memory": True}
                state["place"] = "arrival"
                source = sim.store.event(db, state, "world", "observe",
                                         "Saw a nacre lantern.", witness=sim.store.resident_id)
                sim.store.remember(db, source, "experience", "A nacre lantern glowed beside the river.")
                local = sim.store.event(db, state, "world", "observe",
                                        "Looked toward South Gate.", witness=sim.store.resident_id)
                sim.store.remember(db, local, "experience", "South Gate opened toward the trail.")
                journal_a = sim.store.event(db, state, "inhabitant", "reflect", "Wrote a reflection.")
                sim.store.remember(db, journal_a, "interpretation",
                                   "I considered winter river stones and the pale water at dusk.")
                journal_b = sim.store.event(db, state, "inhabitant", "reflect", "Wrote another reflection.")
                sim.store.remember(db, journal_b, "interpretation",
                                   "I considered winter river stones and the pale water at dusk again.")
                sim.store.save(db, state)
                no_cue = cognitive.project(db, state, {"idle": "Wait"}, "South Gate")
                self.assertFalse(any(row["category"] == "journal"
                                     for row in no_cue["episodic_memory"]))
                with_cue = cognitive.project(db, state, {"idle": "Wait"}, "South Gate",
                                             "winter river stones")
                self.assertEqual(sum(row["category"] == "journal"
                                     for row in with_cue["episodic_memory"]), 1)
                self.assertTrue(any(row["basis"] == "authored" for row in
                                    with_cue["episodic_memory"]))
                self.assertEqual(db.execute("SELECT count(*) FROM memories").fetchone()[0], 5)
                preferred = cognitive.project(db, state, {"idle": "Wait"}, "South Gate",
                                              "nacre lantern")
                self.assertEqual(preferred["episodic_memory"][0]["source_event"], source)
            visit = sim.visitor("enter", {})["visit"]
            sim.visitor("say", {"visit": visit, "body": "Tell me about the nacre lantern."})
            self.drive(sim, provider, "idle")
            visible = provider.calls[-1]
            self.assertIn(f"reply:{visible['messages'][-1]['id']}", visible["choices"])
            self.assertTrue(any(row["source_event"] == source for row in
                                visible["cognitive"]["episodic_memory"]))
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
                for table in ("association_retrievals", "association_links", "association_revisions", "associations"):
                    db.execute(f"DROP TABLE {table}")
                db.execute("DROP TABLE prospective_retrievals")
                db.execute("DROP TABLE prospective_revisions")
                db.execute("DROP TABLE prospective_intentions")
                db.execute("DROP TABLE cognitive_exposures")
                db.execute("ALTER TABLE intention_steps DROP COLUMN prerequisite_step")
                db.execute("DROP TABLE intention_steps")
                db.execute("DROP TABLE cognitive_memory_index")
                db.execute("ALTER TABLE world_metadata DROP COLUMN startup_parameters")
                db.execute("ALTER TABLE world_metadata DROP COLUMN startup_profile")
                db.execute("DELETE FROM schema_migrations WHERE version IN (13,14,15,16,17,18,19,20)")
                db.execute("DROP TABLE world_definition")
                db.execute("PRAGMA user_version=12")
                db.commit()
                self.assertEqual(migrations.upgrade(db), 12)
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 20)
                self.assertEqual({name: db.execute(f"SELECT * FROM {name}").fetchall()
                                  for name in names}, before)
                self.assertGreater(db.execute("SELECT count(*) FROM cognitive_memory_index").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
