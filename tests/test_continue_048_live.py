"""Offline checks for sealed candidate .2 continuation."""

import hashlib
import json
from contextlib import closing, redirect_stdout
from datetime import datetime
import io
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools.continue_048_live import archive_members, execute, verify_world


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def world(self, path, accepted):
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""CREATE TABLE world_metadata(world_id TEXT,resident_id TEXT);
                INSERT INTO world_metadata VALUES ('synthetic-world','synthetic-resident');
                CREATE TABLE events(id INTEGER PRIMARY KEY,origin TEXT,details TEXT);
                INSERT INTO events VALUES (1,'inhabitant','{}');""")
            if accepted:
                db.execute("INSERT INTO events VALUES (2,'inhabitant','{}')")
            db.execute("PRAGMA user_version=20")
            db.commit()

    def test_complete_and_partial_are_distinct_and_trace_must_match(self):
        seed = self.root / "unscripted-0-seed.sqlite3"
        world = self.root / "unscripted-0-B_candidate_disabled.sqlite3"
        self.world(seed, False)
        self.world(world, True)
        trace = self.root / "unscripted-0-B_candidate_disabled.jsonl"
        wire = self.root / "unscripted-0-B_candidate_disabled-wire.jsonl"
        trace.write_text(json.dumps({"id": 2}) + "\n", encoding="utf-8")
        wire.write_text("{}\n", encoding="utf-8")
        args = (self.root, "unscripted", 0, "B_candidate_disabled")
        self.assertEqual(verify_world(*args, target=1, complete=True,
                                      seed_hash=digest(seed))["accepted_decisions"], 1)
        self.assertEqual(verify_world(*args, target=2, complete=False,
                                      seed_hash=digest(seed))["accepted_decisions"], 1)
        with self.assertRaisesRegex(RuntimeError, "already reached its target"):
            verify_world(*args, target=1, complete=False, seed_hash=digest(seed))
        trace.write_text(json.dumps({"id": 99}) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(RuntimeError, "does not match"):
            verify_world(*args, target=1, complete=True, seed_hash=digest(seed))

    def test_seal_hash_and_member_hash_are_both_required(self):
        package = self.root / "sealed.zip"
        with ZipFile(package, "x") as archive:
            archive.writestr("status.json", "{}")
            archive.writestr("MANIFEST.json", json.dumps({"status.json": {
                "bytes": 2, "sha256": hashlib.sha256(b"{}").hexdigest()}}))
        self.assertEqual(archive_members(package, digest(package))["status.json"], b"{}")
        with self.assertRaisesRegex(RuntimeError, "package SHA-256"):
            archive_members(package, "0" * 64)
        bad = self.root / "bad.zip"
        with ZipFile(bad, "x") as archive:
            archive.writestr("status.json", "changed")
            archive.writestr("MANIFEST.json", json.dumps({"status.json": {
                "bytes": 2, "sha256": hashlib.sha256(b"{}").hexdigest()}}))
        with self.assertRaisesRegex(RuntimeError, "member differs"):
            archive_members(bad, digest(bad))

    def test_execution_refuses_unhealthy_gpu_before_creating_worlds(self):
        output = self.root / "continuation"
        args = SimpleNamespace(reservation_id="synthetic-reservation", output=output)
        with patch("tools.continue_048_live.subprocess.run") as run:
            run.return_value = SimpleNamespace(returncode=1, stderr="GPU is lost", stdout="")
            with self.assertRaisesRegex(RuntimeError, "GPU health check failed"):
                execute(args, {})
        self.assertFalse(output.exists())

    def test_new_window_stages_verified_arms_without_marking_partial_complete(self):
        archive = self.root / "checkpoint.zip"
        status = {"results": [{"scenario": "unscripted", "trial": 0,
                               "arm": "B_candidate_disabled", "complete": True,
                               "trace": "old", "wire": "old", "database": "old"}],
                  "status": "running", "began_utc": "2026-12-23T17:30:00+00:00",
                  "cutoff_utc": "2026-12-23T23:15:00+00:00"}
        payload = json.dumps(status).encode()
        with ZipFile(archive, "x") as bundle:
            bundle.writestr("status.json", payload)
            bundle.writestr("MANIFEST.json", json.dumps({"status.json": {
                "bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}}))
        output = self.root / "new-window"
        args = SimpleNamespace(reservation_id="synthetic-reservation", output=output,
                               archive=archive, archive_sha256=digest(archive), hours=1,
                               source_checkout=self.root)
        plan = {"original_began_utc": status["began_utc"], "original_cutoff_utc": status["cutoff_utc"],
                "completed_arms": 1, "remaining_arms": 1, "partial_arms": [
                    {"scenario": "unscripted", "trial": 0, "arm": "H_combined",
                     "accepted_decisions": 21}],
                "trials": 1, "scenario_decisions": 5, "unscripted_decisions": 100}
        with patch("tools.continue_048_live.subprocess.run") as run, patch(
                "tools.continue_048_live.subprocess.call", return_value=0) as call:
            run.return_value = SimpleNamespace(returncode=0, stderr="", stdout="GPU-UUID, 24564 MiB")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(execute(args, plan), 0)
        staged = json.loads((output / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(staged["continued_from"]["verified_completed_arms"], 1)
        self.assertEqual(staged["continued_from"]["partial_arms"][0]["accepted_decisions"], 21)
        self.assertEqual(len(staged["results"]), 1)
        self.assertEqual(staged["results"][0]["database"], str(output / "unscripted-0-B_candidate_disabled.sqlite3"))
        self.assertEqual((datetime.fromisoformat(staged["cutoff_utc"]) -
                          datetime.fromisoformat(staged["began_utc"])).total_seconds(), 3600)
        self.assertIn("--resume", call.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
