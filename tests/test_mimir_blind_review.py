"""Offline review packets from actual mock-committed synthetic action traces."""

from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from tests.support import MockProvider
from tests.test_integrated_preservation import drive
from tools.mimir_accelerated import VirtualClock
from tools.mimir_blind_review import ReviewError, digest, prepare
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class BlindJournalReviewTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "sealed"
        self.root.mkdir()

    def create_pair(self, plans=None, *, synthetic=True, prefix_reflection=False):
        if plans is None:
            plans = (
                [("reflect", "First view", "Alder watched the old moss beside the pond."),
                 ("idle", "", ""),
                 ("reflect", "Other words", "The same moss and pond were unchanged today.")],
                [("reflect", "Pond note", "Alder watched the moss by the pond."),
                 ("inspect:bed", "", ""),
                 ("reflect", "Measured change", "I measured new growth by the pond after rain.")],
            )
        fixture = self.root / "fixture.sqlite3"
        store = Store(fixture, terrain_seed=71)
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(paused=False, interval=2, retries=0,
                                   sky_mode="independent", qualification_synthetic=synthetic)
            store.save(db, state)
        provider = MockProvider()
        sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True)
        drive(sim, provider, "awaken", title="Alder", body="I am exploring this synthetic place.")
        if prefix_reflection:
            drive(sim, provider, "reflect", title="First journal", body="This is the original pond note.")
        sim.stop()
        with closing(sqlite3.connect(fixture)) as db:
            high = db.execute("SELECT max(id) FROM events").fetchone()[0]
        manifest = {"format": "yggdrasil-synthetic-review-v1", "synthetic": True,
                    "seed": 27, "fixture": {"database": "fixture.sqlite3", "sha256": digest(fixture)},
                    "arms": []}
        for label, plan in zip(("memory_off", "memory_on"), plans):
            folder = self.root / label
            folder.mkdir()
            world = folder / "world.sqlite3"
            shutil.copy2(fixture, world)
            store = Store(world, create=False)
            provider = MockProvider()
            sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True)
            for choice, title, body in plan:
                if choice == "organize_recent":
                    with closing(sqlite3.connect(world)) as db:
                        artifact = db.execute("SELECT id FROM artifacts WHERE kind='reflect' "
                                              "ORDER BY event_id DESC LIMIT 1").fetchone()[0]
                    choice = f"organize:{artifact}"
                    fields = {"folder": "Filed"}
                else:
                    fields = {"title": title, "body": body} if choice == "reflect" else {}
                drive(sim, provider, choice, **fields)
            sim.stop()
            with closing(sqlite3.connect(world)) as db:
                rows = db.execute("SELECT id,tick,kind,summary,details FROM events "
                                  "WHERE origin='inhabitant' AND id>? ORDER BY id", (high,)).fetchall()
                through = db.execute("SELECT max(id) FROM events").fetchone()[0]
            actions = [{"event_id": row[0], "tick": row[1], "kind": row[2],
                        "summary": row[3], "details": json.loads(row[4])} for row in rows]
            trace = folder / "actions.jsonl"
            trace.write_text("".join(json.dumps(item) + "\n" for item in actions), encoding="utf-8")
            manifest["arms"].append({"side": label, "database": f"{label}/world.sqlite3",
                                     "database_sha256": digest(world),
                                     "actions": f"{label}/actions.jsonl",
                                     "actions_sha256": digest(trace),
                                     "after_event": high, "through_event": through})
        path = self.root / "manifest.json"
        path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        return path

    def refresh_arm_hash(self, manifest_path, index=1):
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        arm = manifest["arms"][index]
        arm["database_sha256"] = digest(self.root / arm["database"])
        arm["actions_sha256"] = digest(self.root / arm["actions"])
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    def test_hardlinked_arm_database_is_refused(self):
        manifest_path = self.create_pair()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        first, second = manifest["arms"]
        db_first, db_second = self.root / first["database"], self.root / second["database"]
        trace_first, trace_second = self.root / first["actions"], self.root / second["actions"]
        shutil.copy2(trace_first, trace_second)
        db_second.unlink()
        try:
            os.link(db_first, db_second)
        except OSError as exc:
            self.skipTest(f"Filesystem does not support disposable hard links: {exc}")
        self.assertTrue(os.path.samefile(db_first, db_second))
        self.refresh_arm_hash(manifest_path)
        before = {path: digest(path) for path in self.root.rglob("*") if path.is_file()}
        with self.assertRaisesRegex(ReviewError, "physical|alias|distinct"):
            prepare(manifest_path, self.root.parent / "alias-db")
        self.assertFalse((self.root.parent / "alias-db").exists())
        self.assertEqual(before, {path: digest(path) for path in self.root.rglob("*") if path.is_file()})

    def test_hardlinked_arm_trace_is_refused(self):
        manifest_path = self.create_pair()
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        first, second = manifest["arms"]
        db_first, db_second = self.root / first["database"], self.root / second["database"]
        trace_first, trace_second = self.root / first["actions"], self.root / second["actions"]
        shutil.copy2(db_first, db_second)
        trace_second.unlink()
        try:
            os.link(trace_first, trace_second)
        except OSError as exc:
            self.skipTest(f"Filesystem does not support disposable hard links: {exc}")
        self.assertTrue(os.path.samefile(trace_first, trace_second))
        self.refresh_arm_hash(manifest_path)
        before = {path: digest(path) for path in self.root.rglob("*") if path.is_file()}
        with self.assertRaisesRegex(ReviewError, "physical|alias|distinct"):
            prepare(manifest_path, self.root.parent / "alias-trace")
        self.assertFalse((self.root.parent / "alias-trace").exists())
        self.assertEqual(before, {path: digest(path) for path in self.root.rglob("*") if path.is_file()})

    def test_changed_pre_arm_event_decision_and_journal_version_are_refused(self):
        base = self.root
        changes = {
            "event": "UPDATE events SET summary='Changed sealed history' WHERE id=(SELECT min(id) FROM events)",
            "decision": "UPDATE decisions SET model='changed-model' WHERE event_id=(SELECT min(event_id) FROM decisions)",
            "journal_version": "UPDATE artifact_versions SET body='Changed historical journal' "
                               "WHERE event_id=(SELECT min(event_id) FROM artifact_versions)",
        }
        for case, statement in changes.items():
            with self.subTest(case=case):
                self.root = base / case
                self.root.mkdir()
                manifest_path = self.create_pair(prefix_reflection=True)
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                arm_db = self.root / manifest["arms"][1]["database"]
                with closing(sqlite3.connect(arm_db)) as db:
                    db.execute(statement)
                    db.commit()
                self.refresh_arm_hash(manifest_path)
                before = {path: digest(path) for path in self.root.rglob("*") if path.is_file()}
                with self.assertRaisesRegex(ReviewError, "historical|prefix|fixture"):
                    prepare(manifest_path, self.root.parent / f"changed-{case}")
                self.assertFalse((self.root.parent / f"changed-{case}").exists())
                self.assertEqual(before, {path: digest(path) for path in self.root.rglob("*") if path.is_file()})

    def test_original_journal_version_survives_later_artifact_edit(self):
        manifest_path = self.create_pair(plans=(
            [("reflect", "Original", "The original pond observation."), ("organize_recent", "", "")],
            [("idle", "", "")]))
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        arm_db = self.root / manifest["arms"][0]["database"]
        with closing(sqlite3.connect(arm_db)) as db:
            row = db.execute("SELECT id,event_id,updated_event FROM artifacts WHERE kind='reflect'").fetchone()
            self.assertGreater(row[2], row[1])  # Real controlled organize action made a later version.
            # Synthetic current-state text drift tests historical extraction; this is not a resident action.
            db.execute("UPDATE artifacts SET title='Current title',body='Current body' WHERE id=?", (row[0],))
            db.commit()
        self.refresh_arm_hash(manifest_path, index=0)
        prepare(manifest_path, self.root.parent / "version-review")
        reviewer = json.loads((self.root.parent / "version-review" / "reviewer.json").read_text(encoding="utf-8"))
        entries = [entry for arm in reviewer["arms"] for entry in arm["journals"]]
        self.assertEqual([entry["title"] for entry in entries], ["Original"])
        self.assertEqual([entry["body"] for entry in entries], ["The original pond observation."])

    def test_missing_original_version_and_decision_link_are_refused(self):
        base = self.root
        statements = {
            "version": "DELETE FROM artifact_versions WHERE event_id=(SELECT max(event_id) FROM artifact_versions)",
            "decision": "DELETE FROM decisions WHERE event_id=(SELECT max(event_id) FROM decisions)",
        }
        for case, statement in statements.items():
            with self.subTest(case=case):
                self.root = base / case
                self.root.mkdir()
                manifest_path = self.create_pair(plans=(
                    [("reflect", "First", "An actual reflection")], [("idle", "", "")]))
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                arm_db = self.root / manifest["arms"][0]["database"]
                with closing(sqlite3.connect(arm_db)) as db:
                    db.execute(statement)
                    db.commit()
                self.refresh_arm_hash(manifest_path, index=0)
                with self.assertRaises(ReviewError):
                    prepare(manifest_path, self.root.parent / f"missing-{case}")
                self.assertFalse((self.root.parent / f"missing-{case}").exists())

    def test_blinded_packet_keeps_every_original_journal_and_private_provenance(self):
        manifest = self.create_pair()
        before = {path: digest(path) for path in self.root.rglob("*") if path.is_file()}
        result = prepare(manifest, self.root.parent / "review-one")
        reviewer_bytes = (self.root.parent / "review-one" / "reviewer.json").read_bytes()
        mapping_bytes = (self.root.parent / "review-one" / "private-map.json").read_bytes()
        reviewer = json.loads(reviewer_bytes)
        mapping = json.loads(mapping_bytes)
        self.assertEqual(result["journals"], 4)
        self.assertEqual([len(arm["journals"]) for arm in reviewer["arms"]], [2, 2])
        self.assertEqual({arm["side"] for arm in mapping["arms"]}, {"memory_on", "memory_off"})
        self.assertEqual([entry["sequence"] for arm in reviewer["arms"]
                          for entry in arm["journals"]], [1, 2, 1, 2])
        self.assertIn("Other words", reviewer_bytes.decode())
        self.assertIn("Measured change", reviewer_bytes.decode())
        for forbidden in ("memory_on", "memory_off", "world.sqlite3", "actions.jsonl",
                          "sha256", "model", "Alder", "lexical_score"):
            self.assertNotIn(forbidden, reviewer_bytes.decode())
        self.assertIn("[resident]", reviewer_bytes.decode())
        self.assertEqual(sum(len(arm["entries"]) for arm in mapping["arms"]), 4)
        self.assertEqual(before, {path: digest(path) for path in self.root.rglob("*") if path.is_file()})
        prepare(manifest, self.root.parent / "review-two")
        self.assertEqual(reviewer_bytes, (self.root.parent / "review-two" / "reviewer.json").read_bytes())
        self.assertEqual(mapping_bytes, (self.root.parent / "review-two" / "private-map.json").read_bytes())

    def test_empty_and_ambiguous_review_is_unscored(self):
        manifest = self.create_pair(plans=([("idle", "", "")],
                                           [("reflect", "Unsure", "The room seemed different.")]))
        prepare(manifest, self.root.parent / "review")
        packet = json.loads((self.root.parent / "review" / "reviewer.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(len(arm["journals"]) for arm in packet["arms"]), [0, 1])
        self.assertIn("ambiguous", packet["rubric"])
        entry = next(arm["journals"][0] for arm in packet["arms"] if arm["journals"])
        self.assertIsNone(entry["assessment"])
        self.assertIsNone(entry["uncertainty"])

    def test_missing_duplicate_foreign_reordered_and_hash_drift_are_refused(self):
        manifest_path = self.create_pair()
        original_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        trace = self.root / original_manifest["arms"][0]["actions"]
        original = trace.read_text(encoding="utf-8")
        lines = original.splitlines()
        cases = {
            "missing": lines[1:],
            "duplicate": [*lines, lines[-1]],
            "reordered": list(reversed(lines)),
            "foreign": [json.dumps({**json.loads(lines[0]), "event_id": 999999}), *lines[1:]],
        }
        for index, (case, altered) in enumerate(cases.items()):
            with self.subTest(case=case):
                trace.write_text("\n".join(altered) + "\n", encoding="utf-8")
                changed = json.loads(json.dumps(original_manifest))
                changed["arms"][0]["actions_sha256"] = digest(trace)
                manifest_path.write_text(json.dumps(changed), encoding="utf-8")
                with self.assertRaises(ReviewError):
                    prepare(manifest_path, self.root.parent / f"bad-{index}")
                self.assertFalse((self.root.parent / f"bad-{index}").exists())
        trace.write_text(original + " ", encoding="utf-8")
        manifest_path.write_text(json.dumps(original_manifest), encoding="utf-8")
        with self.assertRaisesRegex(ReviewError, "SHA-256"):
            prepare(manifest_path, self.root.parent / "bad-hash")

    def test_synthetic_marker_and_output_isolation_are_required(self):
        manifest = self.create_pair(synthetic=False)
        with self.assertRaisesRegex(ReviewError, "synthetic"):
            prepare(manifest, self.root.parent / "bad-marker")
        self.assertFalse((self.root.parent / "bad-marker").exists())

    def test_review_output_cannot_modify_sealed_input_root(self):
        manifest = self.create_pair()
        with self.assertRaisesRegex(ReviewError, "sealed evidence root"):
            prepare(manifest, self.root / "review")
        self.assertFalse((self.root / "review").exists())

    def test_existing_wal_sidecar_is_refused_without_removal(self):
        manifest = self.create_pair()
        sidecar = self.root / "fixture.sqlite3-wal"
        sidecar.write_bytes(b"uncheckpointed")
        with self.assertRaisesRegex(ReviewError, "WAL, SHM"):
            prepare(manifest, self.root.parent / "review")
        self.assertEqual(sidecar.read_bytes(), b"uncheckpointed")

    def test_existing_shm_sidecar_is_refused_without_removal(self):
        manifest = self.create_pair()
        sidecar = self.root / "fixture.sqlite3-shm"
        sidecar.write_bytes(b"live-state")
        with self.assertRaisesRegex(ReviewError, "WAL, SHM"):
            prepare(manifest, self.root.parent / "review")
        self.assertEqual(sidecar.read_bytes(), b"live-state")

    def test_existing_rollback_journal_is_refused_without_removal(self):
        manifest = self.create_pair()
        sidecar = self.root / "fixture.sqlite3-journal"
        sidecar.write_bytes(b"active-transaction")
        with self.assertRaisesRegex(ReviewError, "rollback journal"):
            prepare(manifest, self.root.parent / "review")
        self.assertEqual(sidecar.read_bytes(), b"active-transaction")


if __name__ == "__main__":
    unittest.main()
