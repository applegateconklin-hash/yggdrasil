"""Disposable, structurally verified schema-11 to current-schema preservation rehearsal."""

import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.support import MockProvider
from tests.test_integrated_preservation import drive
from tools.mimir_accelerated import VirtualClock
from tools.preserve import capture, connect_readonly
from yggdrasil import cognitive, migrations, welcome
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Schema11PreservationTests(unittest.TestCase):
    def test_synthetic_schema11_upgrade_rollback_and_new_reading_receipt(self):
        with TemporaryDirectory() as root:
            root = Path(root)
            source = root / "synthetic-schema11.sqlite3"
            store = Store(source, terrain_seed=17)
            with store.transaction() as db:
                state = store.state(db)
                state["config"].update(paused=False, interval=2, retries=0)
                store.save(db, state)
                db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
                           (json.dumps(welcome.startup_parameters(False)),))
            provider = MockProvider()
            sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True)
            awakening = drive(sim, provider, "awaken", title="Rowan", body="I am learning this place.")
            drive(sim, provider, "profile", category="interest", title="Pond studies",
                  body="I chose to look closely at water.", evidence=awakening)
            drive(sim, provider, "profile", category="preference", title="Writing",
                  body="I prefer to keep a notebook.", evidence=awakening)
            drive(sim, provider, "reflect", title="First pond note", body="The light changed beside the bank.")
            drive(sim, provider, "write", title="Field notebook", body="A factual drawing description.")
            with store.transaction() as db:
                state = store.state(db)
                resident = store.resident_id
                book_event = store.event(db, state, "world", "catalog", "A synthetic book was shelved.",
                                         witness=resident)
                db.execute("INSERT INTO library_works VALUES (?,?,?,?,?,?,?)",
                           ("synthetic-prism", "Cedar prism experiments", "Science",
                            "First section about light.\n\nSecond section about a prism.",
                            "Original synthetic fixture", "CC0", book_event))
                direct = store.event(db, state, "world", "observe", "Saw a cedar prism.",
                                     witness=resident)
                store.remember(db, direct, "experience", "A cedar prism lay beside the pond.")
                db.execute("INSERT INTO actors(id,kind) VALUES('other-resident','resident')")
                hidden = store.event(db, state, "world", "observe", "An unseen prism.",
                                     witness="other-resident")
                store.remember(db, hidden, "experience", "A private cedar prism account.",
                               actor="other-resident")
                store.save(db, state)
            drive(sim, provider, "search", body="cedar prism")
            first_read = drive(sim, provider, "read:synthetic-prism")
            delivery = sim.foundry_delivery({"world": store.world_id, "material": "fasteners",
                                            "quantity": 4, "request_id": "synthetic-delivery-one",
                                            "note": "A small fixture delivery."})["receipt"]
            with store.lock:
                self.assertEqual(store.db.execute("SELECT count(*) FROM mail").fetchone()[0], 1)
                self.assertEqual(store.db.execute("SELECT count(*) FROM foundry_deliveries").fetchone()[0], 1)
                self.assertEqual(tuple(store.db.execute(
                    "SELECT page,updated_event FROM reading_progress WHERE resource='synthetic-prism'"
                ).fetchone()), (0, first_read))
            sim.stop()

            # Reconstruct the additive schema 12–17 objects on a world
            # populated by actual fixture actions, not by forged action rows.
            with closing(sqlite3.connect(source)) as db:
                for table in ("association_retrievals", "association_links", "association_revisions", "associations"):
                    db.execute(f"DROP TABLE {table}")
                db.execute("DROP TABLE cognitive_exposures")
                db.execute("DROP TABLE intention_steps")
                db.execute("DROP TABLE cognitive_memory_index")
                db.execute("DROP TABLE local_passages")
                db.execute("DROP TABLE intentions")
                db.execute("DROP INDEX ia_history_by_passage")
                db.execute("ALTER TABLE world_metadata DROP COLUMN startup_profile")
                db.execute("ALTER TABLE world_metadata DROP COLUMN startup_parameters")
                db.execute("DROP TABLE prospective_retrievals")
                db.execute("DROP TABLE prospective_revisions")
                db.execute("DROP TABLE prospective_intentions")
                db.execute("DELETE FROM schema_migrations WHERE version IN (12,13,14,15,16,17,18,19,20)")
                db.execute("DROP TABLE world_definition")
                db.execute("PRAGMA user_version=11")
                db.commit()
                migrations.verify(db, expected=11, full=True)
                self.assertEqual([row[0] for row in db.execute(
                    "SELECT version FROM schema_migrations ORDER BY version")], list(range(2, 12)))
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 11)
                absent = {"local_passages", "intentions", "cognitive_memory_index",
                          "intention_steps", "cognitive_exposures", "ia_history_by_passage"}
                present = {row[0] for row in db.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table','index')")}
                self.assertFalse(absent & present)
                reference = json.loads((Path(__file__).parent / "fixtures" /
                                        "schema11-historical-f4119be.json").read_text(encoding="utf-8"))
                self.assertEqual(reference["schema_version"], 11)
                actual_objects = [dict(zip(("type", "name", "table", "sql"), row))
                                  for row in db.execute(
                                      "SELECT type,name,tbl_name,sql FROM sqlite_master "
                                      "WHERE name NOT GLOB 'sqlite_*' ORDER BY type,name")]
                expected = {item["name"]: item for item in reference["objects"]}
                actual = {item["name"]: item for item in actual_objects}
                self.assertEqual(set(actual), set(expected), "Reconstructed schema-11 objects differ from historical source")
                for name in sorted(expected):
                    self.assertEqual(actual[name], expected[name], f"Historical schema-11 definition: {name}")
            original_sha = digest(source)
            baseline = capture(source, root / "baseline", resident="Rowan")
            upgraded = capture(root / "baseline" / "world.sqlite3", root / "upgraded",
                               resident="Rowan", operation="upgrade")
            rollback = capture(root / "baseline" / "world.sqlite3", root / "rollback",
                               resident="Rowan", operation="rollback")
            staged_sha = digest(root / "upgraded" / "world.sqlite3")
            repeated = capture(root / "upgraded" / "world.sqlite3", root / "repeat-upgrade",
                               resident="Rowan", operation="upgrade")
            self.assertEqual((baseline["verified_schema"], upgraded["verified_schema"],
                              rollback["verified_schema"], repeated["verified_schema"]),
                             (11, migrations.CURRENT_VERSION, 11, migrations.CURRENT_VERSION))
            self.assertEqual(repeated["application_tables"], upgraded["application_tables"])
            self.assertEqual(digest(root / "upgraded" / "world.sqlite3"), staged_sha)
            self.assertEqual(digest(source), original_sha)
            self.assertEqual(baseline["world_id"], upgraded["world_id"])
            self.assertEqual(baseline["world_id"], rollback["world_id"])
            for table in ("world", "events", "memories", "artifacts", "profile_history",
                          "library_works", "reading_progress", "event_witnesses", "memory_owners",
                          "mail", "foundry_deliveries", "inventory"):
                self.assertEqual(upgraded["application_tables"][table],
                                 baseline["application_tables"][table])
                self.assertEqual(rollback["application_tables"][table],
                                 baseline["application_tables"][table])
            with closing(connect_readonly(root / "rollback" / "world.sqlite3")) as db:
                migrations.verify(db, expected=11, full=True)
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 11)

            migrated = root / "upgraded" / "world.sqlite3"
            with closing(Store(migrated, create=False, expected_world=upgraded["world_id"])) as reopened:
                with reopened.lock:
                    db = reopened.db
                    state = reopened.state(db)
                    self.assertEqual(reopened.resident_id, resident)
                    self.assertTrue(all(not value for value in cognitive.flags(state["config"]).values()))
                    self.assertEqual(db.execute("SELECT count(*) FROM local_passages").fetchone()[0], 0)
                    self.assertEqual(db.execute("SELECT count(*) FROM intentions").fetchone()[0], 0)
                    self.assertGreater(db.execute("SELECT count(*) FROM cognitive_memory_index").fetchone()[0], 0)
                    self.assertIsNotNone(db.execute("SELECT prerequisite_step FROM intention_steps LIMIT 0").description)
                    self.assertEqual(tuple(db.execute(
                        "SELECT page,updated_event FROM reading_progress WHERE resource='synthetic-prism'"
                    ).fetchone()), (0, first_read))
                    self.assertEqual(db.execute(
                        "SELECT count(*) FROM foundry_deliveries WHERE event_id=?",
                        (delivery["id"],)).fetchone()[0], 1)
                    remembered = cognitive.episodes(db, resident, "pond", state["tick"], "cedar prism")
                    self.assertIn(direct, [item["source_event"] for item in remembered])
                    self.assertNotIn(hidden, [item["source_event"] for item in remembered])
                provider = MockProvider()
                sim = Simulation(reopened, provider, LocalArchive(),
                                 clock=VirtualClock(), controlled=True)
                try:
                    drive(sim, provider, "read:synthetic-prism")
                    advanced = drive(sim, provider, "next_page:synthetic-prism")
                    with reopened.lock:
                        self.assertEqual(tuple(reopened.db.execute(
                            "SELECT page,updated_event FROM reading_progress WHERE resource='synthetic-prism'"
                        ).fetchone()), (1, advanced))
                        self.assertEqual(reopened.db.execute(
                            "SELECT first_event FROM local_passages WHERE resource='synthetic-prism' AND page=1"
                        ).fetchone()[0], advanced)
                        self.assertEqual(tuple(reopened.db.execute(
                            "SELECT origin,kind,json_extract(details,'$.choice') FROM events WHERE id=?",
                            (advanced,)).fetchone()),
                            ("inhabitant", "next_page", "next_page:synthetic-prism"))
                finally:
                    sim.stop()
            self.assertEqual(digest(source), original_sha)
