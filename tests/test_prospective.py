"""Synthetic, voluntary prospective-memory cases; no owner world is opened."""

import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock
from yggdrasil.actions import Rejected, offer
from yggdrasil.knowledge import LocalArchive
from yggdrasil import migrations, prospective
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class ProspectiveTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "world.sqlite3"
        self.store = Store(self.path)
        self.provider = MockProvider()
        self.sim = Simulation(self.store, self.provider, LocalArchive(), clock=VirtualClock(), controlled=True)
        self.addCleanup(self.sim.stop)
        self.drive("awaken", title="Alder", body="I am beginning.")
        with self.store.transaction() as db:
            state = self.store.state(db)
            state["config"].update(prospective_memory=True, retries=0, interval=2)
            self.store.save(db, state)

    def drive(self, choice, **fields):
        self.provider.outputs.append({"choice": choice, **fields})
        self.sim.advance_to_ready()
        self.sim.controlled_decision()
        with self.store.lock:
            return self.store.db.execute("SELECT id,kind FROM events WHERE origin='inhabitant' ORDER BY id DESC LIMIT 1").fetchone()

    def author(self, wording="I want to visit the garden after resting.", trigger="after resting"):
        return self.drive("reflect", title="A note", body=wording,
                          prospective={"operation": "create", "wording": wording, "trigger": trigger})["id"]

    def test_immediate_plain_journal_is_visible_and_reading_remains_voluntary(self):
        body = "I want to close the book, stop reading, and sit quietly to consider making something."
        journal = self.drive("reflect", title="A thought", body=body)["id"]
        with self.store.lock:
            state = self.sim.world(self.store.db)
            choices = offer(state, self.store.db, self.store, self.sim.archive, self.sim.habitat,
                            self.sim.presence, self.sim.research, self.sim.ecology.animals,
                            self.sim.world_definition)
        self.assertIn("idle", choices)
        reading = next(choice for choice in choices if choice.startswith("read:"))
        selected = self.drive(reading)["id"]
        frame = self.provider.calls[-1]
        self.assertEqual(frame["immediate_journal"]["source_event"], journal)
        self.assertEqual(frame["immediate_journal"]["body"], body)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM prospective_intentions").fetchone()[0], 0)
        details = json.loads(self.store.db.execute("SELECT details FROM events WHERE id=?", (selected,)).fetchone()[0])
        self.assertEqual(details["immediate_journal_source_event"], journal)
        self.drive("idle")
        self.assertNotIn("immediate_journal", self.provider.calls[-1])

    def test_immediate_structured_intention_can_be_explicitly_reconsidered(self):
        body = "I want to close the book and sit quietly."
        journal = self.author(body, "after reading")
        self.drive("idle", prospective={"operation": "abandon", "id": journal})
        self.assertEqual(self.provider.calls[-1]["immediate_journal"]["body"], body)
        self.assertEqual(self.store.db.execute("SELECT status FROM intentions WHERE id=?", (journal,)).fetchone()[0],
                         "abandoned")

    def test_reflective_prose_is_not_automatically_an_intention(self):
        journal = self.drive("reflect", title="A possibility",
                             body="Perhaps I might make something someday, or perhaps not.")["id"]
        self.drive("idle")
        self.assertEqual(self.provider.calls[-1]["immediate_journal"]["source_event"], journal)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM prospective_intentions").fetchone()[0], 0)

    def test_invalid_optional_creation_preserves_journal_and_next_turn(self):
        body = "I want to close the book and sit quietly."
        event = self.drive("reflect", title="A pause", body=body,
                           prospective={"operation": "create", "id": 999999,
                                        "wording": body})["id"]
        self.assertEqual(self.store.db.execute(
            "SELECT body FROM artifact_versions WHERE event_id=? AND kind='reflect'",
            (event,)).fetchone()[0], body)
        details = json.loads(self.store.db.execute(
            "SELECT details FROM events WHERE id=?", (event,)).fetchone()[0])
        self.assertEqual(details["optional_memory_rejections"][0]["field"], "prospective")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM prospective_intentions").fetchone()[0], 0)
        self.drive("idle")
        self.assertEqual(self.provider.calls[-1]["immediate_journal"]["body"], body)

    def test_a_e_p_journal_rest_recall_and_voluntary_unrelated_choice(self):
        intention = self.author()
        self.drive("rest")
        self.drive("idle")
        exposed = self.store.db.execute("SELECT intention_id,reason,selected_action FROM prospective_retrievals "
                                        "WHERE included=1 ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(tuple(exposed), (intention, "included", "idle"))
        self.assertEqual(self.provider.calls[-1]["prospective_memory"][0]["intention_id"], intention)

    def test_e_resident_can_continue_reading_after_crafting_recall(self):
        intention = self.author("I want to craft a ceramic pendant after resting.", "after resting")
        self.drive("rest")
        with self.store.lock:
            state = self.sim.world(self.store.db)
            choices = offer(state, self.store.db, self.store, self.sim.archive, self.sim.habitat,
                            self.sim.presence, self.sim.research, self.sim.ecology.animals, self.sim.world_definition)
        reading = next(choice for choice in choices if choice.startswith("read:"))
        self.drive(reading)
        exposed = self.store.db.execute("SELECT intention_id,selected_action FROM prospective_retrievals "
                                        "WHERE included=1 ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(tuple(exposed), (intention, reading))

    def test_b_material_arrives_and_c_unrelated_activity_does_not_cancel(self):
        intention = self.author("I want to make a small wooden box when I have wood.", "wood available")
        self.drive("idle")
        with self.store.lock:
            state = self.store.state(self.store.db)
            state["tick"] += 4000
            selected, audit = prospective.retrieve(self.store.db, state, self.store.resident_id,
                                                   self.store.world_id, "wood available in inventory")
        self.assertEqual(selected[0]["intention_id"], intention)
        self.assertEqual(audit[0]["reason"], "eligible")
        self.assertEqual(self.store.db.execute("SELECT status FROM intentions WHERE id=?", (intention,)).fetchone()[0],
                         "active")

    def test_d_i_restart_and_long_context_turnover(self):
        intention = self.author("I might visit the garden one day.", "garden gate")
        with self.store.transaction() as db:
            state = self.store.state(db)
            for n in range(350):
                state["tick"] += 15
                self.store.event(db, state, "inhabitant", "idle", f"Waited {n}.", choice="idle")
            self.store.save(db, state)
        self.sim.stop()
        with closing(Store(self.path)) as reopened:
            state = reopened.state(reopened.db)
            selected, _ = prospective.retrieve(reopened.db, state, reopened.resident_id,
                                               reopened.world_id, "at the garden gate")
            self.assertEqual(selected[0]["intention_id"], intention)

    def test_f_g_revise_defer_abandon_replace_resume_and_completion_evidence(self):
        original = self.author("I want to make a spoon.", "wood")
        self.drive("idle", prospective={"operation": "revise", "id": original,
                                        "wording": "I want to make a box instead."})
        self.assertEqual(self.store.db.execute("SELECT current_wording FROM prospective_intentions WHERE id=?",
                                               (original,)).fetchone()[0], "I want to make a box instead.")
        self.drive("idle", prospective={"operation": "defer", "id": original, "defer_until": 10000})
        self.assertEqual(self.store.db.execute("SELECT status FROM intentions WHERE id=?", (original,)).fetchone()[0],
                         "paused")
        future = self.store.state(self.store.db)
        future["tick"] = 10001
        due, _ = prospective.retrieve(self.store.db, future, self.store.resident_id,
                                      self.store.world_id, "unrelated scene")
        self.assertEqual(due[0]["intention_id"], original)
        self.drive("idle", prospective={"operation": "resume", "id": original})
        self.drive("idle", prospective={"operation": "abandon", "id": original})
        self.assertEqual(self.store.db.execute("SELECT status FROM intentions WHERE id=?", (original,)).fetchone()[0],
                         "abandoned")
        newer = self.drive("idle", prospective={"operation": "replace", "related_id": original,
                                                 "wording": "I want to make a bowl."})["id"]
        self.assertEqual(self.store.db.execute("SELECT status FROM intentions WHERE id=?", (newer,)).fetchone()[0],
                         "active")
        self.assertGreaterEqual(self.store.db.execute("SELECT count(*) FROM prospective_revisions WHERE intention_id=?",
                                                        (original,)).fetchone()[0], 5)
        self.assertEqual(self.store.db.execute("SELECT original_wording FROM prospective_intentions WHERE id=?",
                                               (original,)).fetchone()[0], "I want to make a spoon.")

    def test_completion_requires_observed_later_event_and_retains_its_id(self):
        intention = self.author("I want to rest after reading.", "after reading")
        rest = self.drive("rest")["id"]
        self.drive(f"intent_update:{intention}", status="completed", evidence=rest)
        revision = self.store.db.execute("SELECT operation,status,evidence_event FROM prospective_revisions "
                                         "WHERE intention_id=? ORDER BY id DESC LIMIT 1", (intention,)).fetchone()
        self.assertEqual(tuple(revision), ("complete", "completed", rest))

    def test_explicit_and_companion_creation_share_active_limit(self):
        self.author()
        with patch.object(prospective, "MAX_ACTIVE", 1):
            self.drive("intent_start", title="Second", body="Visit another garden.")
            self.drive("idle", prospective={"operation": "create", "wording": "Visit another garden."})
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM prospective_intentions").fetchone()[0], 1)

    def test_h_competing_intentions_and_l_cooldown(self):
        first = self.author("I want to rest in the garden.", "garden")
        second = self.author("I want to inspect the garden bench.", "garden")
        state = self.store.state(self.store.db)
        selected, audit = prospective.retrieve(self.store.db, state, self.store.resident_id,
                                               self.store.world_id, "garden bench")
        self.assertEqual({item["intention_id"] for item in selected}, {first, second})
        with self.store.transaction() as db:
            event = self.store.event(db, state, "inhabitant", "idle", "Waited.", choice="idle")
            prospective.record_retrievals(db, self.store, state, "synthetic-decision", event, audit,
                                          {first, second}, "idle")
        selected, audit = prospective.retrieve(self.store.db, state, self.store.resident_id,
                                               self.store.world_id, "garden bench")
        self.assertFalse(selected)
        self.assertTrue(all(item["reason"] == "cooldown" for item in audit))

    def test_j_curiosity_is_not_a_commitment_and_k_imagined_completion_is_rejected(self):
        self.drive("reflect", title="Question", body="I wonder what is beyond the gate.")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM prospective_intentions").fetchone()[0], 0)
        intention = self.author()
        with self.assertRaises(ValueError):
            prospective.validate(self.store.db, self.store.resident_id,
                                 {"operation": "complete", "id": intention, "evidence": intention},
                                 action="idle", body="", tick=100)
        with self.assertRaises(ValueError):
            prospective.validate(self.store.db, self.store.resident_id,
                                 {"operation": "create", "wording": "I will craft a spoon."},
                                 action="reflect", body="I wonder about spoons.", tick=100)
        prior = self.store.db.execute("SELECT count(*) FROM prospective_revisions").fetchone()[0]
        self.drive(f"intent_update:{intention}", status="completed")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM prospective_revisions").fetchone()[0], prior)
        self.assertEqual(self.store.db.execute("SELECT status FROM intentions WHERE id=?", (intention,)).fetchone()[0],
                         "active")

    def test_m_no_active_intentions_and_n_world_isolation(self):
        state = self.store.state(self.store.db)
        self.assertEqual(prospective.retrieve(self.store.db, state, self.store.resident_id,
                                              self.store.world_id, "garden"), ([], []))
        intention = self.author()
        self.assertEqual(prospective.retrieve(self.store.db, state, self.store.resident_id,
                                              "f" * 32, "garden")[0], [])
        self.assertIsNotNone(intention)
        with closing(Store(Path(self.temporary.name) / "other-world.sqlite3")) as other:
            with other.transaction() as db:
                separate = other.state(db)
                separate["identity"] = {"id": other.resident_id, "name": "Birch",
                                        "description": "A synthetic resident.",
                                        **{key: [] for key in ("interest", "preference", "goal", "project", "relationship")}}
                separate["config"]["prospective_memory"] = True
                event = other.event(db, separate, "inhabitant", "reflect", "A note.", choice="reflect")
                data = prospective.validate(db, other.resident_id,
                                            {"operation": "create", "wording": "I want to visit the garden after resting."},
                                            action="idle", body="", tick=separate["tick"])
                prospective.persist(db, other, separate, event, "other-decision", data, action="idle")
                other.save(db, separate)
            self.assertNotEqual(other.world_id, self.store.world_id)
            self.assertNotEqual(other.resident_id, self.store.resident_id)
            self.assertEqual(other.db.execute("SELECT count(*) FROM prospective_intentions").fetchone()[0], 1)
            self.assertEqual(self.store.db.execute("SELECT count(*) FROM prospective_intentions").fetchone()[0], 1)

    def test_o_context_pressure_and_q_transaction_interruption(self):
        intention = self.author()
        before = self.store.db.execute("SELECT count(*) FROM prospective_revisions").fetchone()[0]
        with self.assertRaises(RuntimeError):
            with self.store.transaction() as db:
                state = self.store.state(db)
                event = self.store.event(db, state, "inhabitant", "idle", "Waited.", choice="idle")
                item = prospective.validate(db, self.store.resident_id,
                                            {"operation": "revise", "id": intention, "wording": "Visit later."},
                                            action="idle", body="", tick=state["tick"])
                prospective.persist(db, self.store, state, event, "interrupted", item, action="idle")
                raise RuntimeError("synthetic interruption")
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM prospective_revisions").fetchone()[0], before)
        frame = {"prospective_memory": [{"intention_id": intention, "wording": "garden " * 150}],
                 "cognitive": {}, "recent_events": [], "recent_outcomes": [], "recalled_memory": [],
                 "messages": [], "current_reading_or_document": None, "intentions": [], "choices": {"idle": "Wait"}}
        encoded = Simulation.encode_observation(frame, {"context": 4096, "tokens": 640})
        self.assertLessEqual(len(encoded.encode()), 10000)
        frame["direct"] = {"description": "x" * 5500}
        encoded = Simulation.encode_observation(frame, {"context": 4096, "tokens": 640,
                                                        "prospective_memory": True})
        self.assertEqual(json.loads(encoded)["prospective_memory"], [])

    def test_versioned_migration_has_no_retrospective_commitments(self):
        self.assertEqual(migrations.version(self.store.db), 20)
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM prospective_intentions").fetchone()[0], 0)

    def test_schema18_snapshot_upgrade_and_rollback_preserve_existing_intentions(self):
        self.sim.stop()
        with closing(Store(Path(self.temporary.name) / "synthetic.sqlite3")) as old:
            with old.transaction() as db:
                state = old.state(db)
                event = old.event(db, state, "inhabitant", "intent_start", "Saved a self-selected intention.",
                                  choice="intent_start")
                db.execute("INSERT INTO intentions VALUES (?,?,?,?,?,?,?)",
                           (event, old.resident_id, "Read", "Read someday", "active", "", event))
            old.db.execute("DROP TABLE prospective_retrievals")
            old.db.execute("DROP TABLE prospective_revisions")
            old.db.execute("DROP TABLE prospective_intentions")
            old.db.execute("DROP TABLE association_retrievals")
            old.db.execute("DROP TABLE association_links")
            old.db.execute("DROP TABLE association_revisions")
            old.db.execute("DROP TABLE associations")
            old.db.execute("DELETE FROM schema_migrations WHERE version=20")
            old.db.execute("DELETE FROM schema_migrations WHERE version=19")
            old.db.execute("PRAGMA user_version=18")
            old.db.commit()
            migrations.verify(old.db, expected=18, full=True)
            original = old.path
        from tools.preserve import capture
        baseline = Path(self.temporary.name) / "baseline"
        upgraded = Path(self.temporary.name) / "upgraded"
        rollback = Path(self.temporary.name) / "rollback"
        capture(original, baseline)
        capture(baseline / "world.sqlite3", upgraded, operation="upgrade")
        capture(baseline / "world.sqlite3", rollback, operation="rollback")
        with closing(__import__("sqlite3").connect(upgraded / "world.sqlite3")) as db:
            self.assertEqual(migrations.version(db), 20)
            self.assertEqual(db.execute("SELECT count(*) FROM intentions").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM prospective_intentions").fetchone()[0], 0)
        with closing(__import__("sqlite3").connect(rollback / "world.sqlite3")) as db:
            self.assertEqual(migrations.version(db), 18)


if __name__ == "__main__":
    unittest.main()
