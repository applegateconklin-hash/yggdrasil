import json
import sqlite3
from contextlib import closing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.preserve import capture, connect_readonly, legacy_rows
from yggdrasil.migrations import CURRENT_VERSION, STEPS, upgrade, version
from yggdrasil.research import initialize as initialize_research
from yggdrasil.store import SCHEMA, Store, seed


class PreservationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root / "legacy.sqlite3"

    def legacy_connection(self):
        db = sqlite3.connect(self.source)
        db.executescript(SCHEMA)
        db.execute("PRAGMA user_version=1")
        state = seed()
        state.update(tick=53.2, place="library", identity={"id": "resident-fixture", "name": "Rowan"},
                     activity={"kind": "moving", "start": 52, "until": 61, "origin": "home",
                               "path": [[255, 240], [255, 399], [895, 399], [895, 228]]})
        db.execute("INSERT INTO world VALUES (1,?)", (json.dumps(state),))
        db.execute("INSERT INTO events VALUES (9,53,'2026-01-01T00:00:00Z','inhabitant','write','Wrote','{}')")
        db.execute("INSERT INTO memories VALUES(11,9,'interpretation','A pine seed experiment.')")
        db.execute("INSERT INTO artifacts VALUES('creation-9',9,9,'write','Pine notes','First draft','Trials',0)")
        db.execute("INSERT INTO messages VALUES(7,9,'visitor','How are the saplings?',1,NULL)")
        db.execute("INSERT INTO decisions VALUES('unique-id',9,'mock:model')")
        db.commit()
        return db

    def test_online_snapshot_preserves_committed_wal_and_rolls_back_on_copy(self):
        baseline = self.root / "baseline"
        with closing(self.legacy_connection()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("UPDATE artifacts SET body='Committed second draft'")
            db.commit()
            expected = legacy_rows(db)
            db.execute("UPDATE artifacts SET body='Uncommitted edit'")
            a = capture(self.source, baseline)
            self.assertTrue(db.in_transaction)
        b = capture(baseline / "world.sqlite3", self.root / "upgrade", operation="upgrade")
        c = capture(baseline / "world.sqlite3", self.root / "rollback", operation="rollback")
        self.assertEqual([a["verified_schema"], b["verified_schema"], c["verified_schema"]], [1, CURRENT_VERSION, 1])
        for manifest in (a, b, c):
            self.assertEqual(manifest["legacy_tables"], expected)
            self.assertEqual(manifest["resident"]["id"], "resident-fixture")
            self.assertEqual(manifest["event_high_water"], 9)
        for directory in (baseline, self.root / "upgrade", self.root / "rollback"):
            self.assertEqual({path.name for path in directory.iterdir()}, {"manifest.json", "world.sqlite3"})
        with closing(connect_readonly(self.root / "rollback" / "world.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT body FROM artifacts").fetchone()[0], "Committed second draft")
        recovered = Store(self.root / "upgrade" / "world.sqlite3", create=False, expected_world=b["world_id"])
        self.assertEqual(recovered.resident_id, "resident-fixture")
        recovered.close()
        with self.assertRaisesRegex(RuntimeError, "Unsupported world schema"):
            Store(self.source, create=False)

    def test_migration_failure_reverts_schema_and_repeat_is_noop(self):
        def interruption(db):
            db.execute("CREATE TABLE interrupted_step (id INTEGER)")
            raise RuntimeError("Interrupted.")

        with closing(self.legacy_connection()) as db:
            original = legacy_rows(db)
            with patch.dict(STEPS, {2: interruption}), self.assertRaisesRegex(RuntimeError, "Interrupted"):
                upgrade(db)
            self.assertEqual(version(db), 1)
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='interrupted_step'").fetchone())
            self.assertEqual(upgrade(db), 1)
            lineage = db.execute("SELECT * FROM world_metadata").fetchone()
            ledger = list(db.execute("SELECT * FROM schema_migrations"))
            self.assertEqual(upgrade(db), CURRENT_VERSION)
            self.assertEqual(db.execute("SELECT * FROM world_metadata").fetchone(), lineage)
            self.assertEqual(list(db.execute("SELECT * FROM schema_migrations")), ledger)
            self.assertEqual(legacy_rows(db), original)

    def test_extant_archive_rows_must_survive_staging(self):
        with closing(self.legacy_connection()) as source, source:
            initialize_research(source)
            source.execute("INSERT INTO ia_books(id,info,updated) VALUES ('fixture','{}',0)")
            source.execute("INSERT INTO ia_notes(event,book,page,title,body) "
                           "VALUES (9,'fixture',0,'Original','Archive-born note')")
        baseline = self.root / "baseline"
        original = capture(self.source, baseline)
        self.assertEqual(original["application_tables"]["ia_notes"]["count"], 1)
        migrated = capture(baseline / "world.sqlite3", self.root / "upgraded", operation="upgrade")
        self.assertEqual(migrated["application_tables"]["ia_notes"], original["application_tables"]["ia_notes"])

        def drop_note(db):
            initialize_research(db)
            db.execute("DELETE FROM ia_notes")

        with patch.dict(STEPS, {10: drop_note}), self.assertRaisesRegex(RuntimeError, "all existing application records"):
            capture(baseline / "world.sqlite3", self.root / "invalid", operation="upgrade")
        self.assertFalse((self.root / "invalid" / "manifest.json").exists())
        with closing(connect_readonly(baseline / "world.sqlite3")) as source:
            self.assertEqual(source.execute("SELECT body FROM ia_notes").fetchone()[0], "Archive-born note")

    def test_supported_intermediate_version_can_be_copied_and_upgraded(self):
        with closing(self.legacy_connection()) as db, db:
            STEPS[2](db)
            from yggdrasil.migrations import record_step
            record_step(db, 2)
        baseline = self.root / "intermediate"
        a = capture(self.source, baseline)
        b = capture(baseline / "world.sqlite3", self.root / "updated", operation="upgrade")
        self.assertEqual((a["verified_schema"], b["verified_schema"]), (2, CURRENT_VERSION))
        self.assertEqual(a["world_id"], b["world_id"])
        self.assertEqual(a["legacy_tables"], b["legacy_tables"])

    def test_modified_backup_and_missing_source_are_refused(self):
        with closing(self.legacy_connection()):
            pass
        baseline = self.root / "baseline"
        capture(self.source, baseline)
        snapshot = baseline / "world.sqlite3"
        with closing(sqlite3.connect(snapshot)) as db, db:
            db.execute("UPDATE artifacts SET body='Tampered'")
        with self.assertRaisesRegex(RuntimeError, "verified manifest"):
            capture(snapshot, self.root / "rollback", operation="rollback")
        self.assertFalse((self.root / "rollback").exists())
        with self.assertRaises(FileNotFoundError):
            capture(self.root / "missing.sqlite3", self.root / "bad")

    def test_world_pin_and_snapshot_lineage(self):
        from shutil import copyfile

        missing = self.root / "absent.sqlite3"
        with self.assertRaisesRegex(RuntimeError, "world is missing"):
            Store(missing, create=False)
        self.assertFalse(missing.exists())
        first = Store(self.root / "first.sqlite3")
        self.addCleanup(first.close)
        second = Store(self.root / "second.sqlite3")
        self.addCleanup(second.close)
        saved = first.backup()
        self.assertEqual(second.backup_ids(), [])
        second.backups.mkdir(exist_ok=True)
        copyfile(first.backups / f"{saved}.sqlite3", second.backups / f"{saved}.sqlite3")
        with self.assertRaisesRegex(ValueError, "different world"):
            second.restore(saved)
        second.close()
        with self.assertRaisesRegex(RuntimeError, "does not match"):
            Store(self.root / "second.sqlite3", expected_world=first.world_id)
