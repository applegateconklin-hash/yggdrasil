"""Focused independent computing regression. All worlds and residents are synthetic."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from resident_compute import AdapterError, ExecutionAdapterV1, Identity, Limits, Principal, ProjectStateV1, ResidentComputeBridgeV1, WasiRuntime


ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "resident_compute" / ".runtime"
RUNTIME = WasiRuntime(ASSETS / "wasmtime/wasmtime-v51.0.2-x86_64-windows/wasmtime.exe",
                      ASSETS / "python-wasi/python.wasm", ASSETS / "python-wasi/lib")
GAME = (ROOT / "resident_compute/examples/lantern_gate.py").read_text(encoding="utf-8")
ACTIVE = {"starting", "running", "waiting_for_input", "suspended"}


def wait_for(adapter, execution_id, wanted=None, seconds=8):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        state = adapter.inspect_execution(adapter.context(), execution_id)["state"]
        if wanted == state or (wanted is None and state not in ACTIVE):
            return state
        if state not in ACTIVE:
            raise AssertionError(f"Execution ended early: {state}")
        time.sleep(.02)
    raise AssertionError("Execution did not reach the expected state")


def output(adapter, execution_id):
    cursor = 0
    chunks = []
    while True:
        result = adapter.read_output(adapter.context(), execution_id, after=cursor)
        chunks.extend(result["events"])
        if not result["more"]:
            return chunks
        if result["next"] == cursor:
            raise AssertionError("Output cursor made no progress")
        cursor = result["next"]


class AdapterFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ygg-compute-test-")
        self.root = Path(self.temp.name)
        self.adapter = ExecutionAdapterV1.create_environment(self.root, "install-A", "world-A", "resident-A",
                                                              RUNTIME if RUNTIME.available() else None)
        self.project = self.adapter.create_project(self.adapter.context(), "project")["project_id"]

    def tearDown(self):
        if not self.adapter.closed:
            self.adapter.destroy_disposable_environment()
        self.temp.cleanup()

    def write(self, source, path="main.py"):
        return self.adapter.write_file(self.adapter.context(), self.project, path, source)

    def run_program(self, source):
        self.write(source)
        eid = self.adapter.execute(self.adapter.context(), self.project, "main.py")["execution_id"]
        state = wait_for(self.adapter, eid)
        return state, output(self.adapter, eid)

    def test_snapshot_publication_disk_full_preserves_previous_project(self):
        original = self.write("print('previous valid project')\n")

        class CompletedWorker:
            events = []
            def poll(self): return "completed"
            def drain(self): pass
            def files(self): return {"main.py": b"print('unpublished replacement')\\n"}
            def close(self): pass
            def usage(self): return {"active_seconds": 0.1}

        execution = "synthetic-snapshot-publication-failure"
        with self.adapter.db:
            self.adapter.db.execute("INSERT INTO executions VALUES (?,?,?,?,?,?,?,?)",
                (execution, self.project, "main.py", "2026-01-01T00:00:00Z", None, "running", "[]", "{}"))
            self.adapter.db.execute("CREATE TRIGGER injected_disk_full BEFORE INSERT ON files "
                                    "BEGIN SELECT RAISE(ABORT,'synthetic disk full'); END")
        self.adapter.active[execution] = CompletedWorker()
        state = self.adapter.inspect_execution(self.adapter.context("snapshot-failure-status"), execution)
        self.assertEqual(state["state"], "snapshot_failure")
        self.assertIn("synthetic disk full", state["usage"]["snapshot_failure"])
        current = self.adapter.read_file(self.adapter.context(), self.project, "main.py")
        self.assertEqual(current["sha256"], original["sha256"])
        self.assertIn("previous valid project", current["text"])
        self.adapter.db.execute("DROP TRIGGER injected_disk_full")
        self.assertEqual(self.adapter.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_project_file_revision_and_receipts(self):
        first = self.write("print('one')\n")
        replay = self.adapter.write_file(self.adapter.context(first["request_id"]), self.project, "main.py",
                                         "print('one')\n")
        self.assertTrue(replay["replayed"])
        with self.assertRaises(AdapterError) as error:
            self.adapter.write_file(self.adapter.context(first["request_id"]), self.project, "main.py", "different")
        self.assertEqual(error.exception.code, "request_conflict")
        with self.assertRaises(AdapterError) as error:
            self.adapter.edit_file(self.adapter.context(), self.project, "main.py", "wrong", 1, 1, "x")
        self.assertEqual(error.exception.code, "revision_mismatch")
        r1 = self.adapter.save_revision(self.adapter.context(), self.project, "working")["revision_id"]
        edited = self.adapter.edit_file(self.adapter.context(), self.project, "main.py", first["sha256"],
                                        1, 1, "print('two')\n")
        r2 = self.adapter.save_revision(self.adapter.context(), self.project, "changed")["revision_id"]
        diff = self.adapter.compare_revisions(self.adapter.context(), self.project, r1, r2, path="main.py")
        self.assertIn("+print('two')", diff["diff"])
        restored = self.adapter.restore_revision(self.adapter.context(), self.project, r1,
                                                 expected_current_sha256=self.adapter.project_hash(self.project))
        self.assertTrue(restored["restored"])
        self.assertIn("one", self.adapter.read_file(self.adapter.context(), self.project, "main.py")["text"])
        self.assertNotEqual(edited["sha256"], first["sha256"])

    def test_hierarchy_import_export_and_recovery(self):
        self.adapter.create_directory(self.adapter.context(), self.project, "src/puzzles")
        self.adapter.write_file(self.adapter.context(), self.project, "src/puzzles/main.py", "print(4)\n")
        listing = self.adapter.list_files(self.adapter.context(), self.project)
        self.assertEqual(listing["directories"], ["src", "src/puzzles"])
        exported = self.adapter.export_file(self.adapter.context(), self.project, "src/puzzles/main.py")
        self.adapter.import_file(self.adapter.context(), self.project, "copy.py", exported["base64"])
        self.assertEqual(self.adapter.read_file(self.adapter.context(), self.project, "copy.py")["text"], "print(4)\n")
        eid = self.adapter.meta["environment_id"]
        self.adapter.close_environment()
        self.adapter = ExecutionAdapterV1.open_environment(self.root, eid, "install-A", "world-A", "resident-A",
                                                            RUNTIME if RUNTIME.available() else None)
        self.assertEqual(len(self.adapter.list_files(self.adapter.context(), self.project)["files"]), 2)

    def test_isolation_identity_and_corrupt_revision(self):
        wrong = Identity("install-A", "world-B", "resident-A", self.adapter.meta["environment_id"], "request-x")
        with self.assertRaises(AdapterError) as error:
            self.adapter.list_projects(wrong)
        self.assertEqual(error.exception.code, "identity_mismatch")
        second = ExecutionAdapterV1.create_environment(self.root, "install-A", "world-B", "resident-B",
                                                        RUNTIME if RUNTIME.available() else None)
        try:
            other = second.create_project(second.context(), "project")["project_id"]
            second.write_file(second.context(), other, "main.py", "private B")
            self.write("private A")
            with self.assertRaises(AdapterError):
                second.read_file(second.context(), self.project, "main.py")
            self.assertEqual(second.read_file(second.context(), other, "main.py")["text"], "private B")
            r = self.adapter.save_revision(self.adapter.context(), self.project)["revision_id"]
            with self.adapter.db:
                self.adapter.db.execute("UPDATE revisions SET snapshot='corrupted' WHERE id=?", (r,))
            with self.assertRaises(AdapterError) as error:
                self.adapter.restore_revision(self.adapter.context(), self.project, r,
                                              expected_current_sha256=self.adapter.project_hash(self.project))
            self.assertEqual(error.exception.code, "corrupt_revision")
            with self.adapter.db:
                self.adapter.db.execute("UPDATE files SET body=? WHERE project_id=? AND path='main.py'",
                                        (b"tampered", self.project))
            with self.assertRaises(AdapterError) as error:
                self.adapter.read_file(self.adapter.context(), self.project, "main.py")
            self.assertEqual(error.exception.code, "corrupt_project")
            self.assertEqual(second.read_file(second.context(), other, "main.py")["text"], "private B")
        finally:
            second.destroy_disposable_environment()

    def test_interrupted_write_recovery(self):
        self.write("original\n")
        env_id = self.adapter.meta["environment_id"]
        db_path = self.adapter.path
        self.adapter.close_environment()
        script = ("import os,sqlite3,sys\n"
                  "db=sqlite3.connect(sys.argv[1])\n"
                  "db.execute('BEGIN IMMEDIATE')\n"
                  "db.execute(\"UPDATE files SET body=? WHERE path='main.py'\",(b'partial',))\n"
                  "os._exit(0)\n")
        subprocess.run([sys.executable, "-c", script, str(db_path)], check=True, timeout=5)
        self.adapter = ExecutionAdapterV1.open_environment(self.root, env_id, "install-A", "world-A",
                                                            "resident-A", RUNTIME if RUNTIME.available() else None)
        self.assertEqual(self.adapter.read_file(self.adapter.context(), self.project, "main.py")["text"],
                         "original\n")

    def test_interrupted_import_publication_rolls_back_without_orphan_rows(self):
        self.write("original source\n")
        env_id = self.adapter.meta["environment_id"]
        db_path = self.adapter.path
        self.adapter.close_environment()
        script = ("import os,sqlite3,sys\n"
                  "db=sqlite3.connect(sys.argv[1])\n"
                  "db.execute('BEGIN IMMEDIATE')\n"
                  "db.execute(\"INSERT INTO files VALUES (?,?,?,?,?)\", "
                  "('" + self.project + "','interrupted-import.py',b'partial', 'bad-hash', 'synthetic'))\n"
                  "os._exit(0)\n")
        subprocess.run([sys.executable, "-c", script, str(db_path)], check=True, timeout=5)
        self.adapter = ExecutionAdapterV1.open_environment(self.root, env_id, "install-A", "world-A",
                                                            "resident-A", RUNTIME if RUNTIME.available() else None)
        files = self.adapter.list_files(self.adapter.context(), self.project)["files"]
        self.assertEqual([item["path"] for item in files], ["main.py"])
        self.assertEqual(self.adapter.read_file(self.adapter.context(), self.project, "main.py")["text"],
                         "original source\n")

    def test_rebound_runtime_rejects_stale_operation_identity(self):
        original_context = self.adapter.context("before-restart")
        self.adapter.bind_runtime_incarnation("runtime-after-restart")
        with self.assertRaises(AdapterError) as stale:
            self.adapter.list_projects(original_context)
        self.assertEqual(stale.exception.code, "stale_runtime")
        current = self.adapter.list_projects(self.adapter.context("after-restart"))
        self.assertEqual(current["projects"][0]["id"], self.project)

    def test_environment_lifecycle_attribution(self):
        created = ExecutionAdapterV1.create_environment(self.root, "install-C", "world-C", "resident-C",
                                                         request_id="synthetic-create-1")
        environment_id = created.meta["environment_id"]
        self.assertEqual(created.creation_receipt["request_id"], "synthetic-create-1")
        self.assertEqual(created.creation_receipt["environment_id"], environment_id)
        closed = created.close_environment(created.context("synthetic-close-1"))
        self.assertTrue(closed["closed"])
        reopened = ExecutionAdapterV1.create_environment(self.root, "install-C", "world-C", "resident-C",
                                                          request_id="synthetic-create-1")
        self.assertEqual(reopened.meta["environment_id"], environment_id)
        self.assertTrue(reopened.creation_receipt["replayed"])
        receipt = reopened.destroy_disposable_environment(reopened.context("synthetic-destroy-1"))
        self.assertTrue(receipt["destroyed"])

    def test_storage_quota_and_sandbox_unavailable(self):
        small = Limits(file_bytes=1024, storage_bytes=2048)
        self.adapter.limits = small
        with self.assertRaises(AdapterError) as error:
            self.write("x" * 1025)
        self.assertEqual(error.exception.code, "storage_limit")
        self.adapter.runtime = None
        self.write("print(1)")
        with self.assertRaises(AdapterError) as error:
            self.adapter.execute(self.adapter.context(), self.project, "main.py")
        self.assertEqual(error.exception.code, "sandbox_unavailable")

    def test_virtual_path_validation(self):
        for path in ("../owner.txt", "C:/Users/owner", "CON", "notes\\escape.txt", "main?.py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.write("x", path)
        self.write("alpha", "Main.py")
        with self.assertRaises(AdapterError) as error:
            self.write("beta", "main.py")
        self.assertEqual(error.exception.code, "path_conflict")

    def test_reference(self):
        topics = self.adapter.list_reference_topics(self.adapter.context())["topics"]
        self.assertIn("input", [topic["id"] for topic in topics])
        self.assertIn("input(prompt)", self.adapter.get_reference(self.adapter.context(), "input")["reference"]["functions"])
        self.assertTrue(self.adapter.search_reference(self.adapter.context(), "JSON")["matches"])
        self.assertTrue(self.adapter.bookmark_reference(self.adapter.context(), "json")["bookmarked"])
        self.assertEqual(self.adapter.list_bookmarks(self.adapter.context())["topics"], ["json"])


@unittest.skipUnless(RUNTIME.available(), "Pinned project-local WASI runtime not bootstrapped")
class GenuineWasiTests(AdapterFixture):
    def test_arithmetic_stdout_stderr_and_genuine_errors(self):
        state, events = self.run_program("import sys\nprint(2 + 3)\nprint('warn', file=sys.stderr)\n")
        self.assertEqual(state, "completed")
        self.assertIn("5", "".join(e["text"] for e in events if e["stream"] == "stdout"))
        self.assertIn("warn", "".join(e["text"] for e in events if e["stream"] == "stderr"))
        state, events = self.run_program("if True print('broken')\n")
        self.assertEqual(state, "runtime_error")
        self.assertIn("SyntaxError", "".join(e["text"] for e in events))
        state, events = self.run_program("print(1 / 0)\n")
        self.assertEqual(state, "runtime_error")
        self.assertIn("ZeroDivisionError", "".join(e["text"] for e in events))

    def test_resource_receipt_and_idle_watchdog(self):
        state, _ = self.run_program("print(7 * 6)\n")
        self.assertEqual(state, "completed")
        eid = self.adapter.db.execute("SELECT id FROM executions ORDER BY started_utc DESC LIMIT 1").fetchone()[0]
        usage = self.adapter.resource_usage(self.adapter.context(), eid)["usage"]
        self.assertGreater(usage["process_cpu_seconds"], 0)
        self.assertGreater(usage["peak_working_set_bytes"], 0)
        self.assertEqual(usage["host_process_limit_bytes"], 512 * 1024 * 1024)
        assets = ASSETS
        short = WasiRuntime(assets / "wasmtime/wasmtime-v51.0.2-x86_64-windows/wasmtime.exe",
                            assets / "python-wasi/python.wasm", assets / "python-wasi/lib",
                            Limits(wall_seconds=5, idle_seconds=1))
        self.adapter.runtime = short
        self.write("input('Waiting? ')\n")
        eid = self.adapter.execute(self.adapter.context(), self.project, "main.py")["execution_id"]
        wait_for(self.adapter, eid, "waiting_for_input")
        time.sleep(1.3)  # No model/owner poll: the watchdog must still stop the worker.
        self.assertEqual(self.adapter.inspect_execution(self.adapter.context(), eid)["state"], "execution_timeout")
        self.assertEqual(short._active, 0)

    def test_debug_lifecycle_and_revision_restore(self):
        bad = self.write("if True print('wrong')\n")
        eid = self.adapter.execute(self.adapter.context(), self.project, "main.py")["execution_id"]
        self.assertEqual(wait_for(self.adapter, eid), "runtime_error")
        self.assertIn("SyntaxError", "".join(e["text"] for e in output(self.adapter, eid)))
        corrected = self.adapter.edit_file(self.adapter.context(), self.project, "main.py", bad["sha256"],
                                           1, 1, "print(1 / 0)\n")
        eid = self.adapter.execute(self.adapter.context(), self.project, "main.py")["execution_id"]
        self.assertEqual(wait_for(self.adapter, eid), "runtime_error")
        self.assertIn("ZeroDivisionError", "".join(e["text"] for e in output(self.adapter, eid)))
        working = self.adapter.edit_file(self.adapter.context(), self.project, "main.py", corrected["sha256"],
                                         1, 1, "print(42)\n")
        r1 = self.adapter.save_revision(self.adapter.context(), self.project, "working")["revision_id"]
        eid = self.adapter.execute(self.adapter.context(), self.project, "main.py")["execution_id"]
        self.assertEqual(wait_for(self.adapter, eid), "completed")
        self.assertIn("42", "".join(e["text"] for e in output(self.adapter, eid)))
        with self.assertRaises(AdapterError) as stopped:
            self.adapter.supply_input(self.adapter.context(),eid,"late input")
        self.assertEqual(stopped.exception.code,"not_waiting")
        self.adapter.edit_file(self.adapter.context(), self.project, "main.py", working["sha256"],
                               1, 1, "print(43)\n")
        r2 = self.adapter.save_revision(self.adapter.context(), self.project, "changed")["revision_id"]
        self.assertIn("+print(43)", self.adapter.compare_revisions(self.adapter.context(), self.project, r1,
                                                                r2, path="main.py")["diff"])
        env_id = self.adapter.meta["environment_id"]
        self.adapter.close_environment()
        self.adapter = ExecutionAdapterV1.open_environment(self.root, env_id, "install-A", "world-A", "resident-A", RUNTIME)
        self.adapter.restore_revision(self.adapter.context(), self.project, r1,
                                      expected_current_sha256=self.adapter.project_hash(self.project))
        eid = self.adapter.execute(self.adapter.context(), self.project, "main.py")["execution_id"]
        self.assertEqual(wait_for(self.adapter, eid), "completed")
        self.assertIn("42", "".join(e["text"] for e in output(self.adapter, eid)))

    def test_interactive_game_save_reload_replay_cancel(self):
        self.write(GAME)
        eid = self.adapter.execute(self.adapter.context(), self.project, "main.py")["execution_id"]
        for command in ("bad", "look", "cross", "take", "light", "cross", "quit"):
            self.assertEqual(wait_for(self.adapter, eid, "waiting_for_input"), "waiting_for_input")
            self.adapter.supply_input(self.adapter.context(), eid, command)
        self.assertEqual(wait_for(self.adapter, eid), "completed")
        transcript = "".join(e["text"] for e in output(self.adapter, eid))
        self.assertIn("Unknown command", transcript)
        self.assertIn("Victory!", transcript)
        save = json.loads(self.adapter.read_file(self.adapter.context(), self.project, "save.json")["text"])
        self.assertTrue(save["won"])
        saved = self.adapter.save_program_state(self.adapter.context(), self.project, "save.json")
        self.assertEqual(saved["kind"], "game_authored_file")
        env_id = self.adapter.meta["environment_id"]
        self.adapter.close_environment()
        self.adapter = ExecutionAdapterV1.open_environment(self.root, env_id, "install-A", "world-A", "resident-A", RUNTIME)
        again = self.adapter.resume_program_state(self.adapter.context(), self.project, "main.py", "save.json")["execution_id"]
        wait_for(self.adapter, again, "waiting_for_input")
        self.assertIn("earlier victory is saved", "".join(e["text"] for e in output(self.adapter, again)))
        for command in ("reset", "take", "light", "cross", "quit"):
            wait_for(self.adapter, again, "waiting_for_input")
            self.adapter.supply_input(self.adapter.context(), again, command)
        self.assertEqual(wait_for(self.adapter, again), "completed")
        self.assertIn("Victory!", "".join(e["text"] for e in output(self.adapter, again)))
        cancelled = self.adapter.execute(self.adapter.context(), self.project, "main.py")["execution_id"]
        wait_for(self.adapter, cancelled, "waiting_for_input")
        self.assertEqual(self.adapter.terminate(self.adapter.context(), cancelled)["state"], "user_cancelled")

    def test_closed_game_save_survives_interrupted_worker_and_service_restart(self):
        self.write("from pathlib import Path\nPath('save.json').write_text('{\\\"turn\\\":7}')\ninput('next turn? ')\n")
        eid = self.adapter.execute(self.adapter.context(), self.project, "main.py")["execution_id"]
        self.assertEqual(wait_for(self.adapter, eid, "waiting_for_input"), "waiting_for_input")
        self.assertEqual(self.adapter.terminate(self.adapter.context(), eid)["state"], "user_cancelled")
        env_id = self.adapter.meta["environment_id"]
        self.adapter.close_environment()
        self.adapter = ExecutionAdapterV1.open_environment(self.root, env_id,
            "install-A", "world-A", "resident-A", RUNTIME)
        saved = self.adapter.read_file(self.adapter.context(), self.project, "save.json")["text"]
        self.assertEqual(saved, '{"turn":7}')

    def test_explicit_suspension_is_cooperative_bounded_and_resumable(self):
        self.write("answer = input('ready? ')\nprint('received', answer)\n")
        eid=self.adapter.execute(self.adapter.context(),self.project,"main.py")["execution_id"]
        self.assertEqual(wait_for(self.adapter,eid,"waiting_for_input"),"waiting_for_input")
        suspended=self.adapter.suspend_program(self.adapter.context(),eid)
        self.assertEqual(suspended["state"],"suspended")
        self.assertEqual(self.adapter.inspect_execution(self.adapter.context(),eid)["state"],"suspended")
        with self.assertRaises(AdapterError) as caught:
            self.adapter.supply_input(self.adapter.context(),eid,"too soon")
        self.assertEqual(caught.exception.code,"not_waiting")
        time.sleep(.05)
        self.adapter.resume_suspended_program(self.adapter.context(),eid)
        self.assertEqual(self.adapter.inspect_execution(self.adapter.context(),eid)["state"],"waiting_for_input")
        self.adapter.supply_input(self.adapter.context(),eid,"yes")
        self.assertEqual(wait_for(self.adapter,eid),"completed")
        receipt=self.adapter.inspect_execution(self.adapter.context(),eid)
        self.assertGreaterEqual(receipt["usage"]["wait_seconds"]["program_suspended"],.04)
        self.assertIn("received yes","".join(event["text"] for event in output(self.adapter,eid)))

    def test_cpu_bound_worker_can_be_process_suspended_and_resumed(self):
        self.adapter.runtime=WasiRuntime(None,RUNTIME.python_wasm,RUNTIME.python_lib,Limits(fuel=20_000_000_000))
        self.write("while True:\n    pass\n")
        eid=self.adapter.execute(self.adapter.context(),self.project,"main.py")["execution_id"]
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            receipt=self.adapter.inspect_execution(self.adapter.context(),eid);state=receipt["state"]
            if state=="running" and receipt["usage"]["active_seconds"]>.02:break
            time.sleep(.01)
        self.assertEqual(state,"running")
        self.adapter.suspend_program(self.adapter.context(),eid)
        before=self.adapter.inspect_execution(self.adapter.context(),eid)["usage"]["process_cpu_seconds"]
        time.sleep(.15)
        suspended=self.adapter.inspect_execution(self.adapter.context(),eid)
        self.assertEqual(suspended["state"],"suspended")
        self.assertEqual(suspended["usage"]["process_cpu_seconds"],before)
        self.adapter.resume_suspended_program(self.adapter.context(),eid)
        time.sleep(.08)
        resumed=self.adapter.inspect_execution(self.adapter.context(),eid)
        self.assertEqual(resumed["state"],"running")
        self.assertGreater(resumed["usage"]["process_cpu_seconds"],before)
        self.assertEqual(self.adapter.terminate(self.adapter.context(),eid)["state"],"user_cancelled")

    def test_direct_stdin_read_cannot_bypass_active_execution_budget(self):
        limits=Limits(wall_seconds=1,fuel=20_000_000_000)
        self.adapter.runtime=WasiRuntime(None,RUNTIME.python_wasm,RUNTIME.python_lib,limits)
        self.write("import sys\nsys.stdin.readline()\nprint('continued')\n")
        eid=self.adapter.execute(self.adapter.context(),self.project,"main.py")["execution_id"]
        deadline=time.monotonic()+6
        while time.monotonic()<deadline:
            receipt=self.adapter.inspect_execution(self.adapter.context(),eid)
            if receipt["state"]=="running" and receipt["usage"]["active_seconds"]>.2:break
            time.sleep(.02)
        self.assertEqual(receipt["state"],"running")
        self.assertGreater(receipt["usage"]["active_seconds"],.2)
        self.assertEqual(wait_for(self.adapter,eid,seconds=4),"execution_timeout")

    def test_project_state_v1_links_errors_success_revisions_and_game_save(self):
        facts=ProjectStateV1(self.adapter).read(self.adapter.context(),self.project)
        self.assertEqual(facts["contract_version"],1)
        self.write("print(\n")
        bad=self.adapter.execute(self.adapter.context(),self.project,"main.py")["execution_id"]
        self.assertEqual(wait_for(self.adapter,bad),"runtime_error")
        self.write("from pathlib import Path\nPath('save.json').write_text('{\"level\":2}')\nprint('ok')\n")
        revision=self.adapter.save_revision(self.adapter.context(),self.project,"successful source")
        good=self.adapter.execute(self.adapter.context(),self.project,"main.py")["execution_id"]
        self.assertEqual(wait_for(self.adapter,good),"completed")
        self.adapter.save_program_state(self.adapter.context(),self.project,"save.json")
        facts=ProjectStateV1(self.adapter).read(self.adapter.context(),self.project)
        self.assertEqual([run["state"] for run in facts["execution_attempts"]], ["runtime_error","completed"])
        self.assertIn("SyntaxError",facts["execution_attempts"][0]["error_excerpt"])
        self.assertEqual(facts["last_successful_execution"]["execution_id"],good)
        self.assertEqual(facts["last_successful_execution"]["matching_revision_id"],revision["revision_id"])
        self.assertEqual(facts["game_authored_saves"][0]["path"],"save.json")

    def test_bridge_observation_has_pending_prompt_recent_output_and_last_error(self):
        principal=Principal("install-A","world-A","resident-A","runtime-A")
        bridge=ResidentComputeBridgeV1(self.adapter,principal)
        try:
            bridge.dispatch("project_open",{"project_id":self.project},"observe-open")
            bridge.dispatch("file_create",{"project_id":self.project,"path":"main.py",
                "text":"print('program started')\nname=input('Your name? ')\nraise ValueError('bad ' + name)\n"},"observe-source")
            run=bridge.dispatch("program_run",{"project_id":self.project,"entry":"main.py"},"observe-run")
            eid=run["result"]["execution_id"]
            self.assertEqual(wait_for(self.adapter,eid,"waiting_for_input"),"waiting_for_input")
            status=bridge.dispatch("computer_status",{},"observe-wait") ["result"]
            self.assertEqual(status["pending_input_prompt"],"Your name? ")
            self.assertIn("program started",status["recent_program_output"])
            bridge.dispatch("program_input",{"execution_id":eid,"text":"Ada"},"observe-input")
            self.assertEqual(wait_for(self.adapter,eid),"runtime_error")
            status=bridge.dispatch("computer_status",{},"observe-error")["result"]
            self.assertIn("ValueError",status["last_execution_error"])
            self.assertEqual(status["project_work"]["last_edited_file"]["path"],"main.py")
        finally:bridge.close()

    def test_timeout_memory_output_storage_and_host_isolation(self):
        state, _ = self.run_program("while True:\n    pass\n")
        self.assertEqual(state, "execution_timeout")
        state, events = self.run_program("x = bytearray(256 * 1024 * 1024)\nprint(len(x))\n")
        self.assertEqual(state, "memory_limit")
        self.assertTrue(any("MemoryError" in e["text"] or "memory" in e["text"].lower() for e in events))
        state, _ = self.run_program("while True:\n    print('X' * 1000)\n")
        self.assertEqual(state, "output_limit")
        state, _ = self.run_program("open('large.bin','wb').write(b'x' * 300000)\n")
        self.assertEqual(state, "storage_limit")
        state, _ = self.run_program("open('large.bin','wb').write(b'x' * 300000)\ninput('continue? ')\n")
        self.assertEqual(state, "storage_limit")
        state, events = self.run_program("from pathlib import Path\nprint(Path('/etc/passwd').exists())\nprint(Path('C:/Users').exists())\n")
        self.assertEqual(state, "completed")
        self.assertIn("False", "".join(e["text"] for e in events))
        os.environ["YGG_SYNTHETIC_SECRET"] = "synthetic-canary"
        try:
            state, events = self.run_program("import os\nprint(os.getenv('YGG_SYNTHETIC_SECRET'))\n"
                                             "try:\n import socket\n s=socket.socket()\n"
                                             " s.connect(('127.0.0.1',11434))\n"
                                             " print('NETWORK_OPEN')\n"
                                             "except (ImportError, OSError):\n print('NETWORK_DENIED')\n")
        finally:
            os.environ.pop("YGG_SYNTHETIC_SECRET", None)
        transcript = "".join(e["text"] for e in events)
        self.assertEqual(state, "completed")
        self.assertNotIn("synthetic-canary", transcript)
        self.assertIn("NETWORK_DENIED", transcript)
        self.assertNotIn("NETWORK_OPEN", transcript)
        self.assertNotIn("large.bin", [f["path"] for f in self.adapter.list_files(self.adapter.context(), self.project)["files"]])

    def test_output_pagination_smallest_budget(self):
        self.write("print('X' * 3000)\n")
        eid = self.adapter.execute(self.adapter.context(), self.project, "main.py")["execution_id"]
        self.assertEqual(wait_for(self.adapter, eid), "completed")
        cursor = 0
        parts = []
        while True:
            page = self.adapter.read_output(self.adapter.context(), eid, after=cursor, budget=1024)
            parts.extend(event["text"] for event in page["events"])
            if not page["more"]:
                break
            self.assertGreater(page["next"], cursor)
            cursor = page["next"]
        self.assertEqual("".join(parts), "X" * 3000 + "\n")

    def test_wasi_storage_boundary_is_hard_and_aggregate(self):
        source = "for i in range(8):\n    with open(f'blob-{i}.bin', 'wb') as f:\n        f.write(b'x' * (256 * 1024))\n"
        self.write(source)
        execution_id = self.adapter.execute(self.adapter.context(), self.project, "main.py")["execution_id"]
        state = wait_for(self.adapter, execution_id)
        output(self.adapter, execution_id)
        self.assertEqual(state, "storage_limit")
        files = self.adapter.list_files(self.adapter.context(), self.project)["files"]
        total = sum(item["bytes"] for item in files)
        self.assertLessEqual(total, RUNTIME.limits.storage_bytes)
        self.assertLessEqual(max((item["bytes"] for item in files), default=0), RUNTIME.limits.file_bytes)
        usage = self.adapter.inspect_execution(self.adapter.context(), execution_id)["usage"]
        evidence = ROOT / "evidence/046-05b/storage-aggregate.json"
        evidence.write_text(json.dumps({"schema": 1, "synthetic": True,
            "operation": "eight sequential individually legal 256 KiB file writes",
            "configured_storage_bytes": RUNTIME.limits.storage_bytes,
            "configured_file_bytes": RUNTIME.limits.file_bytes,
            "termination": state, "persisted_project_bytes": total,
            "persisted_file_count": len(files), "usage": usage}, indent=2) + "\n", encoding="utf8")

    def test_storage_overshoot_measurement_under_rapid_writes(self):
        limits = Limits(storage_bytes=4096, file_bytes=4096,
                        history_bytes=8 * 1024 * 1024)
        runtime = WasiRuntime(ASSETS / "wasmtime/wasmtime-v51.0.2-x86_64-windows/wasmtime.exe",
                              ASSETS / "python-wasi/python.wasm", ASSETS / "python-wasi/lib", limits)
        adapter = ExecutionAdapterV1.create_environment(self.root / "rapid", "install-R", "world-R", "resident-R", runtime, limits)
        try:
            project = adapter.create_project(adapter.context(), "rapid")['project_id']
            adapter.write_file(adapter.context(), project, "main.py",
                "f=open('rapid.bin','wb', buffering=0)\nchunk=b'x'*1024\n\nwhile True: f.write(chunk)\n")
            eid=adapter.execute(adapter.context(),project,"main.py")["execution_id"]
            try:
                state=wait_for(adapter,eid,seconds=12)
            except AssertionError:
                program=adapter.active.get(eid)
                details={"termination":getattr(program,"termination",None),"poll":program.poll() if program else None,
                         "watchdog_scans":getattr(program,"watchdog_scans",None),"watchdog_error":getattr(program,"watchdog_error",None),
                         "max_scanned":getattr(program,"max_scanned_project_bytes",None),
                         "stage_files":[(str(x.relative_to(program.stage)),x.stat().st_size) for x in program.stage.rglob("*") if x.is_file()] if program else None,
                         "output":adapter.read_output(adapter.context(),eid)}
                raise AssertionError(f"rapid write did not stop: {details}")
            self.assertEqual(state,"storage_limit")
            usage=adapter.resource_usage(adapter.context(),eid)["usage"]
            files=adapter.list_files(adapter.context(),project)["files"]
            total=sum(item["bytes"] for item in files)
            self.assertLessEqual(total,limits.storage_bytes)
            self.assertEqual(usage["observed_storage_overshoot_bytes"],0,usage)
            evidence=ROOT/"evidence/046-05b/storage-hard-boundary-qualification.json"
            evidence.parent.mkdir(parents=True,exist_ok=True)
            evidence.write_text(json.dumps({"schema":1,"synthetic":True,"quota_bytes":4096,
                "enforcement":"in-memory WASI filesystem, per-write atomic check",
                "termination":state,"persisted_project_bytes":total,"usage":usage},indent=2)+"\n",encoding="utf8")
        finally:adapter.destroy_disposable_environment()

    def test_separate_active_residents(self):
        second = ExecutionAdapterV1.create_environment(self.root, "install-A", "world-B", "resident-B", RUNTIME)
        try:
            other = second.create_project(second.context(), "project")["project_id"]
            self.write("input('A? ')\nprint('A done')\n")
            second.write_file(second.context(), other, "main.py", "input('B? ')\nprint('B done')\n")
            ea = self.adapter.execute(self.adapter.context(), self.project, "main.py")["execution_id"]
            eb = second.execute(second.context(), other, "main.py")["execution_id"]
            wait_for(self.adapter, ea, "waiting_for_input")
            wait_for(second, eb, "waiting_for_input")
            self.adapter.terminate(self.adapter.context(), ea)
            self.assertEqual(second.inspect_execution(second.context(), eb)["state"], "waiting_for_input")
            second.supply_input(second.context(), eb, "go")
            self.assertEqual(wait_for(second, eb), "completed")
            self.assertIn("B done", "".join(e["text"] for e in output(second, eb)))
            self.assertEqual(self.adapter.active, {})
            self.assertEqual(second.active, {})
            revision_b = second.save_revision(second.context(), other, "B working")["revision_id"]
            self.assertEqual(self.adapter.list_revisions(self.adapter.context(), self.project)["revisions"], [])
            environment_b = second.meta["environment_id"]
            second.close_environment()
            second = ExecutionAdapterV1.open_environment(self.root, environment_b, "install-A", "world-B",
                                                          "resident-B", RUNTIME)
            self.assertEqual(second.list_revisions(second.context(), other)["revisions"][0]["id"], revision_b)
            self.assertIn("B done", "".join(e["text"] for e in output(second, eb)))
        finally:
            second.destroy_disposable_environment()


if __name__ == "__main__":
    unittest.main()
