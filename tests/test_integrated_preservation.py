"""Synthetic schema-12 preservation through the integrated cognitive candidate."""

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock
from tools.preserve import application_rows, capture
from yggdrasil import cognitive, migrations, welcome
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def drive(sim, provider, choice, **fields):
    provider.outputs.append({"choice": choice, **fields})
    sim.advance_to_ready()
    sim.controlled_decision()
    with sim.store.lock:
        return sim.store.db.execute(
            "SELECT id FROM events WHERE origin='inhabitant' ORDER BY id DESC LIMIT 1").fetchone()[0]


class IntegratedPreservationTests(unittest.TestCase):
    def test_synthetic_upgrade_rebuild_and_reopen_preserve_cross_feature_evidence(self):
        with TemporaryDirectory() as root:
            root = Path(root)
            source = root / "synthetic-schema-12.sqlite3"
            store = Store(source, terrain_seed=0)
            with store.transaction() as db:
                state = store.state(db)
                state["config"].update(paused=False, interval=2, retries=0)
                store.save(db, state)
                db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
                           (json.dumps(welcome.startup_parameters(False)),))
            provider = MockProvider()
            sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True)
            awakening = drive(sim, provider, "awaken", title="Alder", body="I am beginning here.")
            drive(sim, provider, "profile", category="interest", title="Pond light",
                  body="I chose to examine reflections.", evidence=awakening)
            drive(sim, provider, "reflect", title="Pond notes", body="I saw a different edge at dusk.")
            drive(sim, provider, "read:library-001-ia-woodworkforbegin00grif")
            with store.transaction() as db:
                state = store.state(db)
                actor = store.resident_id
                book_event = store.event(db, state, "world", "catalog", "A synthetic book was shelved.",
                                         witness=actor)
                db.execute("INSERT INTO library_works VALUES (?,?,?,?,?,?,?)",
                           ("synthetic-pond", "Pond experiments", "Science",
                            "A synthetic page about light.", "Synthetic CPU fixture", "CC0", book_event))
                direct = store.event(db, state, "world", "observe", "Saw a rareanchor shell.",
                                     witness=actor)
                long_memory = " ".join(f"word{n:03d}" for n in range(120)) + " rareanchor birchseal"
                store.remember(db, direct, "experience", long_memory)
                db.execute("INSERT INTO actors(id,kind) VALUES('other-resident','resident')")
                hidden = store.event(db, state, "world", "observe", "An unseen shell.",
                                     witness="other-resident")
                store.remember(db, hidden, "experience", "rareanchor private account",
                               actor="other-resident")
                store.save(db, state)
            resident = store.resident_id
            sim.stop()

            # Reverse precisely the additive 13–17 objects on this disposable
            # fully constructed source. Verify the resulting schema-12 ledger
            # and structure before using the real staged upgrade path.
            with closing(sqlite3.connect(source)) as db:
                memory_id = db.execute("SELECT id FROM memories WHERE event_id=?", (direct,)).fetchone()[0]
                self.assertNotIn("rareanchor", json.loads(db.execute(
                    "SELECT terms FROM cognitive_memory_index WHERE memory_id=?",
                    (memory_id,)).fetchone()[0]))
                self.assertIsNotNone(db.execute(
                    "SELECT 1 FROM memory_terms WHERE memory_id=? AND term='rareanchor'",
                    (memory_id,)).fetchone())
                self.assertGreater(db.execute("SELECT count(*) FROM reading_progress").fetchone()[0], 0)
                self.assertGreater(db.execute("SELECT count(*) FROM profile_history "
                                              "WHERE category='interest'").fetchone()[0], 0)
                for table in ("association_retrievals", "association_links", "association_revisions", "associations"):
                    db.execute(f"DROP TABLE {table}")
                db.execute("DROP TABLE prospective_retrievals")
                db.execute("DROP TABLE prospective_revisions")
                db.execute("DROP TABLE prospective_intentions")
                db.execute("DROP TABLE cognitive_exposures")
                db.execute("DROP TABLE intention_steps")
                db.execute("DROP TABLE cognitive_memory_index")
                db.execute("ALTER TABLE world_metadata DROP COLUMN startup_profile")
                db.execute("ALTER TABLE world_metadata DROP COLUMN startup_parameters")
                db.execute("DELETE FROM schema_migrations WHERE version IN (13,14,15,16,17,18,19,20)")
                db.execute("DROP TABLE world_definition")
                db.execute("PRAGMA user_version=12")
                db.commit()
                migrations.verify(db, expected=12, full=True)
                self.assertEqual(db.execute("SELECT group_concat(version) FROM schema_migrations")
                                 .fetchone()[0], ",".join(map(str, range(2, 13))))
            sealed_source = digest(source)
            baseline = capture(source, root / "baseline", resident="Alder")
            upgraded = capture(root / "baseline" / "world.sqlite3", root / "upgraded",
                               resident="Alder", operation="upgrade")
            migrated = root / "upgraded" / "world.sqlite3"
            self.assertEqual((baseline["verified_schema"], upgraded["verified_schema"]),
                             (12, migrations.CURRENT_VERSION))
            self.assertEqual(digest(source), sealed_source)
            self.assertEqual(upgraded["resident"], baseline["resident"])
            self.assertEqual(upgraded["world_id"], baseline["world_id"])
            for table in ("events", "memories", "profile_history", "library_works",
                          "reading_progress", "event_witnesses", "memory_owners"):
                self.assertEqual(upgraded["application_tables"][table],
                                 baseline["application_tables"][table])

            reopened = Store(migrated, create=False, expected_world=upgraded["world_id"])
            try:
                self.assertEqual(reopened.resident_id, resident)
                with reopened.transaction() as db:
                    state = reopened.state(db)
                    self.assertTrue(all(not value for value in cognitive.flags(state["config"]).values()))
                    state["config"]["cognitive"] = {"memory": True, "working": True,
                                                      "intentions": True, "curiosity": True}
                    reopened.save(db, state)
                provider = MockProvider()
                sim = Simulation(reopened, provider, LocalArchive(),
                                 clock=VirtualClock(), controlled=True)
                try:
                    visit = sim.visitor("enter", {})["visit"]
                    with reopened.transaction() as db:
                        state = reopened.state(db)
                        state["visitor"].update(x=255, y=240)
                        reopened.save(db, state)
                    message = sim.visitor("say", {"visit": visit,
                                                  "body": "Do you remember the rareanchor shell?"})["message"]
                    choices = {"idle": "Wait.", "inspect:desk": "Inspect the desk.",
                               f"reply:{message}": "Reply to the visitor."}
                    with reopened.lock:
                        state = reopened.state(reopened.db)
                        before_order = [row["source_event"] for row in cognitive.episodes(
                            reopened.db, resident, "Hearth", state["tick"], "rareanchor")]
                        visible = json.loads(sim.observation(reopened.db, state, choices))
                    self.assertIn(direct, before_order)
                    self.assertNotIn(hidden, before_order)
                    self.assertEqual(set(visible["choices"]), set(choices))
                    self.assertTrue(any(item["id"] == message and item["pending"]
                                        for item in visible["messages"]))
                    self.assertTrue(any(item["source_event"] == direct for item in
                                        visible["cognitive"]["episodic_memory"]))
                    self.assertLessEqual(len(json.dumps(visible["cognitive"], ensure_ascii=False,
                                                         separators=(",", ":")).encode()), cognitive.FRAME_BYTES)
                    self.assertLessEqual(len(json.dumps(visible, ensure_ascii=False,
                                                         separators=(",", ":")).encode()), 7296)
                    intention = drive(sim, provider, "intent_start", title="Inspect the desk",
                                      body="I might inspect it when ready.")
                    drive(sim, provider, f"intent_step_add:{intention}", body="Inspect the desk",
                          link="inspect:desk")
                    inspected = drive(sim, provider, "inspect:desk")
                    with reopened.lock:
                        step = reopened.db.execute("SELECT id FROM intention_steps").fetchone()[0]
                    drive(sim, provider, f"intent_step_update:{step}",
                          step_status="completed", evidence=inspected)
                finally:
                    sim.stop()
            finally:
                reopened.close()

            with closing(Store(migrated, create=False, expected_world=upgraded["world_id"])) as again:
                with again.transaction() as db:
                    state = again.state(db)
                    inspection = db.execute(
                        "SELECT origin,kind,json_extract(details,'$.choice') "
                        "FROM events WHERE id=?", (inspected,)).fetchone()
                    self.assertEqual(tuple(inspection), ("inhabitant", "inspect", "inspect:desk"))
                    self.assertIsNotNone(db.execute(
                        "SELECT 1 FROM event_witnesses WHERE event_id=? AND actor=?",
                        (inspected, resident)).fetchone())
                    linked_memories = db.execute(
                        "SELECT m.id,o.actor,i.source_event,i.actor FROM memories m "
                        "JOIN memory_owners o ON o.memory_id=m.id "
                        "JOIN cognitive_memory_index i ON i.memory_id=m.id "
                        "WHERE m.event_id=?", (inspected,)).fetchall()
                    self.assertTrue(linked_memories)
                    self.assertTrue(all(tuple(row)[1:] == (resident, inspected, resident)
                                        for row in linked_memories))
                    self.assertEqual(tuple(db.execute(
                        "SELECT status,evidence_event FROM intention_steps WHERE id=?", (step,)).fetchone()),
                        ("completed", inspected))
                    self.assertTrue(any(row["id"] == intention for row in db.execute(
                        "SELECT id FROM intentions WHERE actor=?", (resident,))))
                    immutable = {name: application_rows(db, {name})[name] for name in
                                 ("world", "events", "memories", "profile_history", "library_works",
                                  "reading_progress", "intention_steps", "event_witnesses", "memory_owners")}
                    before_rebuild = [row["source_event"] for row in cognitive.episodes(
                        db, resident, "Hearth", state["tick"], "rareanchor")]
                    cognitive.rebuild_memory_index(db)
                    cognitive.rebuild_exposures(db)
                    self.assertEqual({name: application_rows(db, {name})[name] for name in immutable},
                                     immutable)
                    after_order = [row["source_event"] for row in cognitive.episodes(
                        db, resident, "Hearth", state["tick"], "rareanchor")]
                    self.assertEqual(after_order, before_rebuild)
                    self.assertIn(direct, after_order)
                    self.assertNotIn(hidden, after_order)
                self.assertEqual(migrations.upgrade(again.db), migrations.CURRENT_VERSION)
                self.assertEqual(migrations.version(again.db), migrations.CURRENT_VERSION)
                migrations.verify(again.db, expected=migrations.CURRENT_VERSION, full=True)
            self.assertEqual(digest(source), sealed_source)
