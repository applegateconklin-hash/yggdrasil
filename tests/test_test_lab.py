"""Disposable Test Lab functional and access boundary checks."""

from contextlib import closing
from hashlib import sha256
import base64
import http.client
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import socket
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory
from threading import RLock, Thread
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from yggdrasil.test_lab import TEST_LAB_API_VERSION, TestLab, validate_config
from yggdrasil.server import LocalServer, WatchtowerServer
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import SYSTEM, Simulation
from yggdrasil.actions import schema as action_schema
from yggdrasil.store import FileLease, Store
from yggdrasil.watchtower import DeviceAccess
from tests.support import MockProvider
from tools.test_lab_worker import Control, append_bounded, materialize_sable_actions, write_json
from tools.mimir_accelerated import run_until_actions


def config():
    switches = dict.fromkeys(("memory", "working", "procedural", "curiosity", "interests",
                              "intentions", "learning"), False)
    return {"name": "Fixture comparison", "model": "mock:fixture", "device": "mock",
            "cpu_threads": 8, "context": 4096, "tokens": 640, "temperature": .65,
            "thinking": False, "decisions": 3, "fixture": "fresh", "speed": "fast",
            "arms": [{"name": name, "opportunities": True, "habituation": False,
                      "cognitive": switches.copy()} for name in ("A", "B")]}


def synthetic_sable_bundle():
    profile = {"model": "qwen3.8:27b", "thinking": False,
               "context": 4096, "output_tokens": 640, "temperature": 0.65}
    scenarios = {name: {"paired_seeds": 8, "requests_prepared": 16, "order_changed_pairs": 8}
                 for name in ("fresh", "reading", "workshop", "project", "companion", "many_actions")}
    records = []
    for scenario in scenarios:
        for repeat in range(8):
            enum_order = ["idle", "read_unread:book"]
            enum_choices = {key: key for key in enum_order}
            output_schema = action_schema(enum_choices)
            for condition, order in (("existing_order", enum_order),
                                     ("neutral_order", list(reversed(enum_order)))):
                choices = {key: key for key in order}
                observation = json.dumps({"choices": choices, "fixture_state": scenario}, separators=(",", ":"))
                request = {"model": profile["model"], "system": SYSTEM,
                           "observation": observation, "output_schema": output_schema,
                           "options": {"num_ctx": 4096, "num_predict": 640,
                                       "temperature": 0.65, "seed": 1000 + repeat},
                           "observation_order": order, "decoder_enum_order": enum_order,
                           "presentation_seed": 500 + repeat}
                encoded = json.dumps(request, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")
                records.append({"scenario": scenario, "repeat": repeat, "condition": condition,
                                "model_seed": 1000 + repeat, "trial_executed": False,
                                "request": request, "request_sha256": sha256(encoded).hexdigest()})
    raw = b"".join(json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
                   for item in records)
    summary = {"format": "sable-neutral-action-matched-preflight-v1", "trial_executed": False,
               "inference_contacted": False, "profile": profile,
               "source_snapshot_sha256": "a" * 64, "private_requests_sha256": sha256(raw).hexdigest(),
               "total_requests_prepared": 96, "scenarios": scenarios}
    return (json.dumps(summary, separators=(",", ":")).encode("utf-8"), raw)


class TestLabTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.lab = TestLab(self.root / "lab", mock_enabled=True)

    def allow_synthetic_sable_bundle(self, summary_raw, requests_raw):
        """Keep the Test Lab's exact hash gate intact while isolating synthetic tests."""
        from tools import sable_neutral_bundle_runner as runner
        self.enterContext(patch.multiple(
            runner,
            APPROVED_SUMMARY_SHA256=sha256(summary_raw).hexdigest(),
            APPROVED_REQUESTS_SHA256=sha256(requests_raw).hexdigest(),
            APPROVED_SOURCE_SNAPSHOT_SHA256=json.loads(summary_raw)["source_snapshot_sha256"]))

    def test_validation_rejects_unavailable_or_unsafe_options(self):
        sample = config()
        with self.assertRaisesRegex(ValueError, "available"):
            validate_config(sample)
        sample["arms"][0]["habituation"] = True
        with self.assertRaisesRegex(ValueError, "unavailable"):
            validate_config(sample, mock_enabled=True)
        sample["arms"][0]["habituation"] = False
        sample["model"] = "https://remote.example/model"
        with self.assertRaisesRegex(ValueError, "installed local"):
            validate_config(sample, mock_enabled=True)

    def test_sealed_sable_import_is_hash_verified_and_profile_is_pinned(self):
        summary_raw, requests_raw = synthetic_sable_bundle()
        self.allow_synthetic_sable_bundle(summary_raw, requests_raw)
        imported = self.lab.import_sable_bundle({
            "public_summary_b64": base64.b64encode(summary_raw).decode("ascii"),
            "private_requests_b64": base64.b64encode(requests_raw).decode("ascii")})
        self.assertEqual(imported["requests"], 96)
        self.assertEqual(imported["pairs"], 48)
        bundle_id = sha256(summary_raw + b"\0" + requests_raw).hexdigest()
        self.assertEqual(imported["bundle_id"], bundle_id)
        config_value = config()
        config_value.update(name="Sable neutral action order", model="qwen3.8:27b", device="gpu",
                            decisions=48, context=4096, tokens=640, temperature=0.65,
                            thinking=False, fixture="fresh", speed="fast",
                            sable_bundle_id=bundle_id,
                            sable_window_end_utc=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat())
        config_value["arms"][0]["name"] = "Existing order"
        config_value["arms"][1]["name"] = "Neutral order"
        saved = self.lab.save({"config": config_value})
        self.assertEqual(saved["config"]["sable_bundle_id"], bundle_id)
        self.assertEqual(len(self.lab._sable_bundle_path(bundle_id).joinpath(
            "private-matched-requests.jsonl").read_bytes()), len(requests_raw))
        changed = json.loads(json.dumps(config_value)); changed["tokens"] = 641
        with self.assertRaisesRegex(ValueError, "exact 2 × 48"):
            validate_config(changed, mock_enabled=True)
        changed = json.loads(json.dumps(config_value))
        changed["arms"][0]["cognitive"]["memory"] = True
        changed["arms"][1]["cognitive"]["memory"] = True
        with self.assertRaisesRegex(ValueError, "do not apply per-arm world features"):
            validate_config(changed, mock_enabled=True)
        tampered = self.lab._sable_bundle_path(bundle_id) / "private-matched-requests.jsonl"
        tampered.write_bytes(tampered.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "hash"):
            self.lab.save({"id": saved["id"], "config": config_value})

    def test_sealed_sable_import_rejects_unapproved_self_consistent_bundle(self):
        summary_raw, requests_raw = synthetic_sable_bundle()
        with self.assertRaisesRegex(ValueError, "reviewed offline preparation hashes"):
            self.lab.import_sable_bundle({
                "public_summary_b64": base64.b64encode(summary_raw).decode("ascii"),
                "private_requests_b64": base64.b64encode(requests_raw).decode("ascii")})
        bundle_root = self.lab.root / "sable-bundles"
        self.assertEqual(list(bundle_root.iterdir()), [])

    def test_sealed_model_choices_are_not_exported_as_simulated_world_actions(self):
        run = self.root / "sealed-run"
        evidence = run / "sable-evidence"
        evidence.mkdir(parents=True)
        (evidence / "private-execution.jsonl").write_text(json.dumps({
            "condition": "existing_order", "response": {"choice": "read_unread:book-a"},
            "valid": True, "started_utc": "2026-12-25T00:00:00+00:00",
            "ended_utc": "2026-12-25T00:00:01+00:00", "scenario": "reading",
            "repeat": 0, "model_seed": 11, "latency_ms": 1000,
            "request_sha256": "a" * 64}) + "\n", encoding="utf-8")
        counts = materialize_sable_actions(run)
        self.assertEqual(counts["existing_order"], 1)
        record = json.loads((run / "arm-1" / "actions.jsonl").read_text(encoding="utf-8"))
        self.assertIsNone(record["tick"])
        self.assertEqual(record["kind"], "read_unread")
        self.assertEqual(record["summary"], "read_unread:book-a")
        csv_text = (run / "arm-1" / "actions.csv").read_text(encoding="utf-8-sig")
        self.assertIn("read_unread:book-a", csv_text)
        self.assertNotIn("T+0", csv_text)

    def test_sealed_sable_owner_start_receipt_binds_bundle_and_deadline(self):
        summary_raw, requests_raw = synthetic_sable_bundle()
        self.allow_synthetic_sable_bundle(summary_raw, requests_raw)
        imported = self.lab.import_sable_bundle({
            "public_summary_b64": base64.b64encode(summary_raw).decode("ascii"),
            "private_requests_b64": base64.b64encode(requests_raw).decode("ascii")})
        config_value = config()
        config_value.update(name="Sable neutral action order", model="qwen3.8:27b", device="gpu",
                            decisions=48, context=4096, tokens=640, temperature=0.65,
                            thinking=False, fixture="fresh", speed="fast",
                            sable_bundle_id=imported["bundle_id"],
                            sable_window_end_utc=(datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat())
        config_value["arms"][0]["name"] = "Existing order"
        config_value["arms"][1]["name"] = "Neutral order"
        saved = self.lab.save({"config": config_value})
        (self.lab.root / "clearance.key").write_bytes(b"k" * 32)
        def completed_fake_worker(command, **_kwargs):
            # The owner-start test is about receipt binding, not worker
            # execution.  Model a worker that wrote readiness then exited.
            Path(command[-1], "worker-ready").write_text("mock-ready", encoding="utf-8")
            return SimpleNamespace(pid=os.getpid(), poll=lambda: 0)
        with patch("yggdrasil.test_lab.stable_gpu_baseline", return_value={"mock": True}), \
                patch("yggdrasil.test_lab.Ollama") as ollama, \
                patch("yggdrasil.test_lab.subprocess.Popen", side_effect=completed_fake_worker):
            ollama.return_value.status.return_value = {"reachable": True, "models": ["qwen3.8:27b"]}
            started = self.lab.start_owner({"config_id": saved["id"], "request_id": "a" * 32})
        run = self.lab.root / "runs" / started["id"]
        receipt = json.loads((run / "clearance.json").read_text(encoding="utf-8"))
        from yggdrasil.test_lab_clearance import verify_local_start_receipt
        verified = verify_local_start_receipt(self.lab.root, receipt, config=saved["config"],
                                               config_id=saved["id"], run_id=started["id"],
                                               request_id="a" * 32)
        self.assertEqual(verified["config_sha256"], sha256(
            json.dumps(saved["config"], sort_keys=True, separators=(",", ":")).encode()).hexdigest())
        self.assertTrue((run / "launch.json").is_file())
        self.assertFalse((run / "fixture.sqlite3").exists())

    def test_direct_worker_requires_backend_launch_before_creating_a_fixture(self):
        run = self.root / "lab" / "runs" / ("a" * 32)
        run.mkdir(parents=True)
        sample = config()
        sample["model"], sample["device"] = "qwen3.8:27b", "gpu"
        (run / "config.json").write_text(json.dumps(sample), encoding="utf-8")
        result = subprocess.run([sys.executable, "-m", "tools.test_lab_worker", str(run)],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True,
                                text=True, timeout=8)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("must be launched by the backend", result.stderr + result.stdout)
        self.assertFalse((run / "fixture.sqlite3").exists())

    def test_1000_decision_limit_and_total_budget(self):
        sample = config()
        sample["decisions"] = 1000
        self.assertEqual(validate_config(sample, mock_enabled=True)["decisions"], 1000)
        sample["arms"].append({**sample["arms"][0], "name": "C"})
        with self.assertRaisesRegex(ValueError, "total"):
            validate_config(sample, mock_enabled=True)
        sample["decisions"] = 1001
        with self.assertRaisesRegex(ValueError, "decisions"):
            validate_config(sample, mock_enabled=True)
        with self.assertRaisesRegex(ValueError, "controlled disposable"):
            run_until_actions(SimpleNamespace(controlled=True), target=201, allow_small=True)

    def test_global_resource_admission_refuses_test_lab_without_creating_run(self):
        from yggdrasil.resource_governance import ResourceGovernance
        governance=ResourceGovernance(self.root/'resources.sqlite3')
        policy=governance.policy();policy['max_running_worlds']=1
        governance.configure(policy)
        governance.reserve('primary-world','permanent','primary-runtime')
        lab=TestLab(self.root/'guarded-lab',mock_enabled=True,resources=governance)
        saved=lab.save({'config':config()})
        with self.assertRaisesRegex(ValueError,'Resource admission refused'):
            lab.start({'config_id':saved['id'],'request_id':'c'*32})
        self.assertEqual(lab.runs(),[])

    def test_test_lab_reservation_binds_to_worker_before_readiness_completion(self):
        from yggdrasil.resource_governance import ResourceGovernance
        governance=ResourceGovernance(self.root/'worker-resources.sqlite3')
        lab=TestLab(self.root/'reserved-lab',mock_enabled=True,resources=governance)
        saved=lab.save({'config':config()})
        started=lab.start({'config_id':saved['id'],'request_id':'d'*32})
        reservation=next(item for item in governance.status()['world_workers']['items']
                         if item['classification']=='test_lab')
        self.assertEqual(reservation['state'],'active')
        self.assertEqual(reservation['pid'],lab.process.pid)
        self.assertEqual(reservation['runtime'],started['id'])
        deadline=time.monotonic()+20
        while time.monotonic()<deadline and lab.status(started['id']).get('state') not in {'COMPLETE','BLOCKED','CANCELLED'}:
            time.sleep(.02)
        self.assertEqual(lab.status(started['id']).get('state'),'COMPLETE')
        lab.process.wait(timeout=5)
        governance.reconcile()
        self.assertFalse(governance.status()['world_workers']['items'])

    def test_direct_worker_rejects_untyped_configuration(self):
        run = self.root / "lab" / "runs" / ("b" * 32)
        run.mkdir(parents=True)
        sample = config()
        sample["context"] = "4096"
        (run / "config.json").write_text(json.dumps(sample), encoding="utf-8")
        result = subprocess.run([sys.executable, "-m", "tools.test_lab_worker", str(run)],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True,
                                text=True, timeout=8,
                                env=os.environ | {"YGG_TEST_LAB_MOCK": "1"})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("context", result.stderr + result.stdout)
        self.assertFalse((run / "fixture.sqlite3").exists())

    def test_output_ceiling_keeps_the_complete_last_record(self):
        path = self.root / "trace.jsonl"
        with path.open("w", encoding="utf-8") as wire:
            with self.assertRaisesRegex(RuntimeError, "partial evidence was retained"):
                append_bounded(wire, {"action": "complete"}, 4, "Trace")
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"action": "complete"})

    def test_worker_json_seal_retries_transient_replace_permission_error(self):
        target = self.root / "sealed.json"
        replace = Path.replace
        attempts = 0
        def transient(source, destination):
            nonlocal attempts
            attempts += 1
            if attempts == 1:
                raise PermissionError("temporary sharing violation")
            return replace(source, destination)
        with patch.object(Path, "replace", transient):
            write_json(target, {"state": "COMPLETE"})
        self.assertEqual(attempts, 2)
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"state": "COMPLETE"})

    def test_two_arm_mock_run_replay_exports_and_fixture_preservation(self):
        saved = self.lab.save({"config": config()})
        duplicate = self.lab.duplicate({"id": saved["id"]})
        self.assertNotEqual(saved["id"], duplicate["id"])
        self.assertEqual(len(self.lab.configs()), 2)
        request = {"config_id": saved["id"], "request_id": "1" * 32}
        run = self.lab.start(request)
        self.assertEqual(self.lab.start(request), {"id": run["id"], "duplicate": True})
        with self.assertRaisesRegex(ValueError, "already running"):
            self.lab.start({"config_id": saved["id"], "request_id": "2" * 32})
        self.lab.process.wait(timeout=30)
        state = self.lab.status(run["id"])
        self.assertEqual(state["state"], "COMPLETE")
        self.assertEqual(state["current_arm"], 2)
        self.assertEqual(state["completed"], 3)
        self.assertEqual([arm["qualified"] for arm in state["arms"]], [3, 3])
        self.assertEqual(len({arm["fixture_sha256"] for arm in state["arms"]}), 1)
        for index in (1, 2):
            self.assertEqual(len(self.lab.actions(run["id"], index)["actions"]), 3)
            for name in ("actions.csv", "actions.jsonl", "inference.jsonl", "result.json"):
                self.assertTrue(self.lab.export(run["id"], f"arm-{index}/{name}").is_file())
                self.assertIn(f"arm-{index}/{name}", state["exports_available"])
        for name in ("results.json", "report.md", "status.json", "sha256.json"):
            self.assertTrue(self.lab.export(run["id"], name).is_file())
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.lab.export(run["id"], "../world.sqlite3")
        manifest = json.loads(self.lab.export(run["id"], "sha256.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest)
        self.assertFalse((self.root / "world.sqlite3").exists())

    def test_cancel_keeps_partial_actions_and_releases_worker(self):
        sample = config()
        sample["speed"] = "fast"
        sample["decisions"] = 50
        sample["arms"] = sample["arms"][:1]
        saved = self.lab.save({"config": sample})
        gate = self.root / "fixture-gate"
        with patch.dict(os.environ, {"YGG_TEST_LAB_FIXTURE_GATE": str(gate)}):
            run = self.lab.start({"config_id": saved["id"], "request_id": "c" * 32})
        def stop_worker_if_needed():
            if self.lab.process.poll() is None:
                self.lab.process.terminate()
                self.lab.process.wait(timeout=5)
        self.addCleanup(stop_worker_if_needed)
        deadline = time.monotonic() + 8
        while not gate.with_suffix(".ready").is_file() and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(gate.with_suffix(".ready").is_file())
        self.assertGreaterEqual(self.lab.status(run["id"]).get("completed", 0), 1)
        self.lab.control(run["id"], "pause")
        self.assertEqual(self.lab.status(run["id"])["state"], "running")
        gate.with_suffix(".release").write_text("continue\n", encoding="ascii")
        while self.lab.status(run["id"])["state"] != "paused" and time.monotonic() < deadline:
            time.sleep(.05)
        self.assertEqual(self.lab.status(run["id"])["state"], "paused")
        self.assertEqual(self.lab.status(run["id"])["completed"], 2)
        self.lab.control(run["id"], "cancel")
        self.lab.process.wait(timeout=8)
        self.assertEqual(self.lab.status(run["id"])["state"], "CANCELLED")
        self.assertEqual(len(self.lab.actions(run["id"], 1)["actions"]), 2)
        self.assertTrue(self.lab.export(run["id"], "arm-1/actions.csv").is_file())
        self.assertFalse(self.lab.worker_busy())

    def test_pause_and_resume_release_the_controlled_cycle(self):
        run = self.root / "control-fixture"
        run.mkdir()
        command = run / "control.json"
        command.write_text('{"command":"pause"}', encoding="utf-8")
        control = Control(run, {"state": "running"}, time.time() + 8)
        worker = Thread(target=control.before_cycle, args=(None, "fast"))
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(command.write_text, '{"command":"resume"}', encoding="utf-8")
        deadline = time.monotonic() + 3
        while not (run / "status.json").is_file() and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(json.loads((run / "status.json").read_text(encoding="utf-8"))["state"], "paused")
        command.write_text('{"command":"resume"}', encoding="utf-8")
        worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(control.status["state"], "running")

    def test_normal_wait_pause_and_deadline(self):
        run = self.root / "normal-control"
        run.mkdir()
        command = run / "control.json"
        sim = SimpleNamespace(store=SimpleNamespace(lock=RLock()),
                              world=lambda db: {"activity": {"until": .5}, "tick": 0},
                              next_due=.5, clock=lambda: 0)
        sim.store.db = object()
        control = Control(run, {"state": "running"}, time.time() + .5)
        failures = []
        worker = Thread(target=lambda: self._capture_control(control, sim, failures))
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(command.write_text, '{"command":"resume"}', encoding="utf-8")
        time.sleep(.05)
        command.write_text('{"command":"pause"}', encoding="utf-8")
        deadline = time.monotonic() + 2
        while control.status["state"] != "paused" and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(control.status["state"], "paused")
        self.assertTrue(worker.is_alive())
        worker.join(timeout=1.5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(failures, ["TimeoutError"])

    def test_normal_wait_pause_resume_and_cancel(self):
        sim = SimpleNamespace(store=SimpleNamespace(lock=RLock()),
                              world=lambda db: {"activity": {"until": .3}, "tick": 0},
                              next_due=.3, clock=lambda: 0)
        sim.store.db = object()
        for command_after, expected in (("resume", []), ("cancel", ["LabStopped"])):
            with self.subTest(command=command_after):
                run = self.root / f"normal-{command_after}"
                run.mkdir()
                command = run / "control.json"
                control = Control(run, {"state": "running"}, time.time() + 4)
                failures = []
                worker = Thread(target=lambda: self._capture_control(control, sim, failures))
                worker.start()
                self.addCleanup(worker.join, 2)
                self.addCleanup(command.write_text, '{"command":"resume"}', encoding="utf-8")
                time.sleep(.04)
                command.write_text('{"command":"pause"}', encoding="utf-8")
                deadline = time.monotonic() + 2
                while control.status["state"] != "paused" and time.monotonic() < deadline:
                    time.sleep(.01)
                self.assertEqual(control.status["state"], "paused")
                time.sleep(.3)
                self.assertTrue(worker.is_alive(), "Pause must prevent the next inference boundary.")
                command.write_text(json.dumps({"command": command_after}), encoding="utf-8")
                worker.join(timeout=2)
                self.assertFalse(worker.is_alive())
                self.assertEqual(failures, expected)
                if command_after == "resume":
                    self.assertEqual(control.status["state"], "running")

    @staticmethod
    def _capture_control(control, sim, failures):
        try:
            control.before_cycle(sim, "normal")
        except Exception as exc:
            failures.append(type(exc).__name__)

    def test_emergency_stop_retains_flushed_partial_trace(self):
        sample = config()
        sample["decisions"] = 50
        sample["arms"] = sample["arms"][:1]
        saved = self.lab.save({"config": sample})
        gate = self.root / "emergency-gate"
        with patch.dict(os.environ, {"YGG_TEST_LAB_FIXTURE_GATE": str(gate)}):
            run = self.lab.start({"config_id": saved["id"], "request_id": "f" * 32})
        def stop_worker_if_needed():
            if self.lab.process.poll() is None:
                self.lab.process.terminate()
                self.lab.process.wait(timeout=5)
        self.addCleanup(stop_worker_if_needed)
        deadline = time.monotonic() + 8
        while not gate.with_suffix(".ready").is_file() and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(gate.with_suffix(".ready").is_file())
        self.lab.control(run["id"], "emergency-stop")
        self.lab.process.wait(timeout=5)
        self.assertEqual(self.lab.status(run["id"])["state"], "INTERRUPTED")
        self.assertGreaterEqual(len(self.lab.actions(run["id"], 1)["actions"]), 1)
        self.assertFalse(self.lab.worker_busy())

    def test_completed_run_is_a_verified_saved_disposable_fixture(self):
        first = self.lab.save({"config": config()})
        original = self.lab.start({"config_id": first["id"], "request_id": "d" * 32})["id"]
        self.lab.process.wait(timeout=30)
        source = self.lab.root / "runs" / original / "fixture.sqlite3"
        before = sha256(source.read_bytes()).hexdigest()
        self.assertIn("saved:" + original, self.lab.capabilities()["fixtures"])
        replay = config()
        replay["fixture"] = "saved:" + original
        replay["decisions"] = 1
        replay["arms"] = replay["arms"][:1]
        second = self.lab.save({"config": replay})
        run = self.lab.start({"config_id": second["id"], "request_id": "e" * 32})["id"]
        self.lab.process.wait(timeout=30)
        self.assertEqual(self.lab.status(run)["state"], "COMPLETE")
        self.assertEqual(sha256(source.read_bytes()).hexdigest(), before)

    def _index_terminal_run(self, identifier, *, fixture="fresh", state="COMPLETE"):
        folder = self.lab.root / "runs" / identifier
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "config.json").write_text(json.dumps({"fixture": fixture}), encoding="utf-8")
        (folder / "status.json").write_text(json.dumps({"state": state}), encoding="utf-8")
        with closing(self.lab.connect()) as db, db:
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?)",
                       (identifier, identifier, "e" * 32,
                        "2026-12-17T00:00:00Z", state))
        return folder

    def test_delete_terminal_run_removes_history_receipt_and_evidence_only(self):
        run_id = "1" * 32
        folder = self._index_terminal_run(run_id)
        (folder / "arm-1").mkdir()
        (folder / "arm-1" / "world.sqlite3").write_bytes(b"disposable")
        (folder / "receipt.json").write_text("receipt", encoding="utf-8")
        with closing(self.lab.connect()) as db, db:
            db.execute("INSERT INTO clearances VALUES (?,?,?,?,?,1)",
                       ("2" * 32, run_id, "3" * 32, "e" * 32, "{}"))
        production = self.root / "production.sqlite3"
        production.write_bytes(b"protected")
        self.assertEqual(self.lab.delete_run(run_id), {"id": run_id, "deleted": True})
        self.assertFalse(folder.exists())
        with closing(self.lab.connect()) as db:
            self.assertIsNone(db.execute("SELECT id FROM runs WHERE id=?", (run_id,)).fetchone())
            self.assertIsNone(db.execute("SELECT id FROM clearances WHERE run_id=?", (run_id,)).fetchone())
        self.assertEqual(production.read_bytes(), b"protected")

    def test_delete_refuses_active_run_and_saved_fixture_dependency(self):
        active = "4" * 32
        active_folder = self._index_terminal_run(active, state="running")
        self.lab.active = active
        self.lab.process = SimpleNamespace(poll=lambda: None)
        with self.assertRaisesRegex(ValueError, "active|worker"):
            self.lab.delete_run(active)
        self.lab.process = None
        self.lab.active = None
        self.assertTrue(active_folder.exists())
        source = "5" * 32
        source_folder = self._index_terminal_run(source)
        (source_folder / "fixture.sqlite3").write_bytes(b"saved fixture")
        dependent = "6" * 32
        dependent_folder = self._index_terminal_run(dependent, fixture="saved:" + source)
        with self.assertRaisesRegex(ValueError, "saved fixture"):
            self.lab.delete_run(source)
        self.assertTrue(source_folder.exists())
        self.assertTrue(dependent_folder.exists())

    def test_bulk_cleanup_deletes_terminal_runs_and_preserves_saved_fixture_chain(self):
        source = "7" * 32
        source_folder = self._index_terminal_run(source)
        (source_folder / "fixture.sqlite3").write_bytes(b"saved")
        dependent = "8" * 32
        dependent_folder = self._index_terminal_run(dependent, fixture="saved:" + source)
        unrelated = "9" * 32
        unrelated_folder = self._index_terminal_run(unrelated)
        result = self.lab.cleanup_runs()
        self.assertCountEqual(result["deleted"], [source, dependent, unrelated])
        self.assertEqual(result["retained"], [])
        self.assertFalse(source_folder.exists())
        self.assertFalse(dependent_folder.exists())
        self.assertFalse(unrelated_folder.exists())

    def test_delete_refuses_fixture_used_by_saved_configuration(self):
        source = "b" * 32
        folder = self._index_terminal_run(source)
        (folder / "fixture.sqlite3").write_bytes(b"saved")
        with closing(self.lab.connect()) as db, db:
            config = json.dumps({"fixture": "saved:" + source})
            db.execute("INSERT INTO configs VALUES (?,?,?,?,?)",
                       ("c" * 32, "Uses saved fixture", config,
                        "2026-12-17T00:00:00Z", "2026-12-17T00:00:00Z"))
        with self.assertRaisesRegex(ValueError, "saved fixture"):
            self.lab.delete_run(source)
        self.assertTrue((folder / "fixture.sqlite3").is_file())

    def test_delete_refuses_symlink_tree_and_target_escape(self):
        run_id = "a" * 32
        folder = self._index_terminal_run(run_id)
        outside = self.root / "outside-evidence"
        outside.mkdir()
        (outside / "keep.txt").write_text("keep", encoding="utf-8")
        try:
            (folder / "linked").symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("This Windows account cannot create a test symlink.")
        with self.assertRaisesRegex(ValueError, "symlink or junction"):
            self.lab.delete_run(run_id)
        self.assertTrue((outside / "keep.txt").is_file())
        self.assertTrue(folder.exists())

    def test_status_and_export_refuse_symlinked_arm_artifacts(self):
        run_id = "c" * 32
        folder = self._index_terminal_run(run_id)
        arm = folder / "arm-1"
        arm.mkdir()
        outside = self.root / "outside-actions.csv"
        outside.write_text("private evidence", encoding="utf-8")
        try:
            (arm / "actions.csv").symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("This Windows account cannot create a test symlink.")
        self.assertNotIn("arm-1/actions.csv", self.lab.status(run_id)["exports_available"])
        with self.assertRaisesRegex(ValueError, "Symlink or junction"):
            self.lab.export(run_id, "arm-1/actions.csv")
        self.assertEqual(outside.read_text(encoding="utf-8"), "private evidence")

    def test_standalone_server_serves_dedicated_ui_without_world(self):
        server = LocalServer(0, None, test_lab=self.lab)
        server.test_lab_only = True
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as connection:
            connection.request("GET", "/")
            with connection.getresponse() as response:
                html = response.read().decode()
                self.assertEqual(response.status, 200)
                self.assertIn("WATCHTOWER Test Lab", html)
                self.assertNotIn('<canvas id="map"', html)
                self.assertNotIn("/app.js", html)
        with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as connection:
            connection.request("GET", "/api/test-lab/ready")
            with connection.getresponse() as response:
                ready = json.loads(response.read())
                self.assertEqual(response.status, 200)
                self.assertEqual(ready["mode"], "standalone-test-lab")
                self.assertEqual(ready["api_version"], TEST_LAB_API_VERSION)
        self.assertIsNone(server.sim)
        with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as connection:
            connection.request("GET", "/test-lab-console.js")
            with connection.getresponse() as response:
                source = response.read().decode("utf-8")
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader("Content-Type"), "text/javascript; charset=utf-8")
                self.assertIn("export function createTestLabConsole", source)

    def test_standalone_post_readiness_unknown_and_delete_routes(self):
        server = LocalServer(0, None, test_lab=self.lab)
        server.test_lab_only = True
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        origin = f"http://127.0.0.1:{server.server_port}"

        def post(path, body, bearer=None, request_origin=origin):
            headers = {"Origin": request_origin, "Content-Type": "application/json"}
            if bearer:
                headers["Authorization"] = "Bearer " + bearer
            with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)) as connection:
                connection.request("POST", path, json.dumps(body), headers)
                with connection.getresponse() as response:
                    return response.status, json.loads(response.read())

        status, session = post("/api/session", {"mode": "admin"})
        self.assertEqual(status, 200)
        token = session["token"]
        self.assertEqual(post("/api/test-lab/readiness", {"config": config()}, token,
                              "http://unrelated.example")[0], 403)
        status, ready = post("/api/test-lab/readiness", {"config": config()}, token)
        self.assertEqual(status, 200)
        self.assertEqual(ready["state"], "READY")
        self.assertEqual(post("/api/test-lab/sable-bundle/import", {}, token,
                              "http://unrelated.example")[0], 403)
        status, refused_import = post("/api/test-lab/sable-bundle/import", {}, token)
        self.assertEqual(status, 400)
        self.assertIn("sealed Sable bundle", refused_import["error"])
        self.assertEqual(post("/api/test-lab/not-an-operation", {}, token)[0], 404)
        saved = self.lab.save({"config": config()})
        run_id = self.lab.start({"config_id": saved["id"], "request_id": "d" * 32})["id"]
        self.lab.process.wait(timeout=30)
        self.assertEqual(self.lab.status(run_id)["state"], "COMPLETE")
        self.assertEqual(post(f"/api/test-lab/config/{saved['id']}/delete", {}, token,
                              "http://unrelated.example")[0], 403)
        self.assertEqual(post(f"/api/test-lab/config/{saved['id']}/delete", {"extra": True}, token)[0], 403)
        status, removed_config = post(f"/api/test-lab/config/{saved['id']}/delete", {}, token)
        self.assertEqual(status, 200)
        self.assertEqual(removed_config, {"id": saved["id"], "deleted": True, "runs_retained": 1})
        self.assertFalse(any(item["id"] == saved["id"] for item in self.lab.configs()))
        self.assertEqual(self.lab.status(run_id)["state"], "COMPLETE")
        self.assertTrue(self.lab.export(run_id, "results.json").is_file())
        self.assertEqual(post(f"/api/test-lab/config/{saved['id']}/delete", {}, token)[0], 400)
        lease = FileLease(self.lab.root / "worker.lock")
        try:
            status, refused = post(f"/api/test-lab/run/{run_id}/delete", {}, token)
            self.assertEqual(status, 400)
            self.assertIn("worker", refused["error"])
            self.assertTrue((self.lab.root / "runs" / run_id).exists())
        finally:
            lease.close()
        status, deleted = post(f"/api/test-lab/run/{run_id}/delete", {}, token)
        self.assertEqual(status, 200)
        self.assertEqual(deleted, {"id": run_id, "deleted": True})
        self.assertFalse((self.lab.root / "runs" / run_id).exists())
        self.assertFalse(any(row["id"] == run_id for row in self.lab.runs()))

    def test_standalone_adapter_matches_shared_test_lab_route_contract(self):
        source = (Path(__file__).resolve().parents[1] / "web" / "test-lab-standalone.js").read_text(
            encoding="utf-8")
        self.assertIn('fetch(`/api/${path}`, options)', source)
        self.assertIn('await import("/test-lab-console.js")', source)
        self.assertIn('The running Test Lab backend cannot serve this interface version.', source)
        self.assertIn('api("test-lab/runs/cleanup", {})', source)
        self.assertIn('api("test-lab/shutdown", {})', source)
        self.assertNotIn('fetch(`/api/test-lab/${path}`, options)', source)

    def test_console_keeps_advanced_controls_and_run_file_location(self):
        source = (Path(__file__).resolve().parents[1] / "web" / "test-lab-console.js").read_text(
            encoding="utf-8")
        self.assertIn('node("strong", "Advanced")', source)
        self.assertIn('advanced.append(features)', source)
        self.assertIn('advanced.append(settingsSection)', source)
        self.assertIn('Captured model profile and stop cutoff', source)
        self.assertIn('Latest valid model choice', source)
        self.assertIn('sealed ? "Model choice" : "Action"', source)
        self.assertIn('"Not simulated"', source)
        self.assertIn('"Where the files go"', source)
        self.assertIn('test-lab/config/${id}/delete', source)
        self.assertEqual(self.lab.capabilities(owner_gpu=True)["run_root"], str(self.lab.root / "runs"))
        self.assertIsNone(self.lab.capabilities(owner_gpu=False)["run_root"])

    def test_launcher_rejects_stale_backend_without_console_asset(self):
        standalone_source = (Path(__file__).resolve().parents[1] / "web" /
                             "test-lab-standalone.js").read_text(encoding="utf-8")
        self.assertIn(f"identity.api_version !== {TEST_LAB_API_VERSION}", standalone_source)
        launcher = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                                      "tools" / "launch_test_lab.pyw"))
        ready = launcher["ready"]
        identity = json.dumps({"ready": True, "mode": "standalone-test-lab",
                               "api_version": TEST_LAB_API_VERSION}).encode()

        class Reply:
            status = 200
            headers = SimpleNamespace(get_content_type=lambda: "text/javascript")

            def __init__(self, body):
                self.body = body

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

            def read(self, *_):
                return self.body

        calls = []

        def available(url, **_):
            calls.append(url)
            return Reply(identity if url.endswith("/ready") else b"export {}")

        with patch.dict(ready.__globals__, {"urlopen": available}):
            self.assertTrue(ready())
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[1].endswith("/test-lab-console.js"))

        def stale(url, **_):
            if url.endswith("/ready"):
                return Reply(identity)
            from urllib.error import HTTPError
            raise HTTPError(url, 401, "Unauthorized", {}, None)

        with patch.dict(ready.__globals__, {"urlopen": stale}):
            self.assertFalse(ready())

    def test_console_separates_run_snapshot_from_editable_draft_and_has_four_workspaces(self):
        source = (Path(__file__).resolve().parents[1] / "web" / "test-lab-console.js").read_text(
            encoding="utf-8")
        for label in ("Overview", "Configure", "Activity", "Evidence"):
            self.assertIn(f'"{label.lower()}"', source.lower())
        self.assertIn("SELECTED RUN · RECORDED SNAPSHOT", source)
        self.assertIn("draftId", source)
        self.assertIn("Opportunity projection", source)
        self.assertIn("Distinct local reading passages", source)
        self.assertIn("GPU forecast exceeds the available window.", source)
        self.assertIn("does not instantiate a world, apply cognition switches", source)
        self.assertIn("Prepared requests per condition", source)
        self.assertIn("Captured request conditions", source)
        self.assertIn('control.disabled = true', source)

    def test_standalone_initialization_surfaces_api_errors(self):
        source = (Path(__file__).resolve().parents[1] / "web" / "test-lab-standalone.js").read_text(
            encoding="utf-8")
        self.assertIn('try { await lab.renew(); }', source)
        self.assertIn('catch (error) { report(error.message); }', source)

    def test_gpu_ui_starts_without_owner_window_attestations(self):
        source = (Path(__file__).resolve().parents[1] / "web" / "test-lab.js").read_text(
            encoding="utf-8")
        self.assertNotIn("after_hours_override", source)
        for check in ("calendar_checked", "projects_released", "owner_activity_clear", "gpu_end"):
            self.assertNotIn(check, source)
        self.assertIn("Start runs immediately", source)
        self.assertIn("GPU load", source)

    def test_standalone_cli_launch_reconnect_and_graceful_shutdown(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        data = self.root / "standalone-data" / "lab.sqlite3"
        log = self.root / "standalone.log"
        output = log.open("wb")
        process = subprocess.Popen([sys.executable, "-m", "yggdrasil", "--test-lab-only",
                                    "--data", str(data), "--port", str(port),
                                    "--ollama-port", "18766"],
                                   cwd=Path(__file__).resolve().parents[1], stdout=output,
                                   stderr=subprocess.STDOUT)
        self.addCleanup(lambda: process.poll() is None and process.terminate())
        self.addCleanup(output.close)
        origin = f"http://127.0.0.1:{port}"
        deadline = time.monotonic() + 10
        ready = None
        while time.monotonic() < deadline:
            try:
                with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=1)) as connection:
                    connection.request("GET", "/api/test-lab/ready")
                    with connection.getresponse() as response:
                        if response.status == 200:
                            ready = json.loads(response.read())
                            break
            except OSError:
                time.sleep(.05)
        self.assertEqual(ready["mode"], "standalone-test-lab")
        with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=2)) as connection:
            connection.request("GET", "/")
            with connection.getresponse() as response:
                html = response.read().decode("utf-8")
        self.assertIn("test-lab-standalone.js", html)
        self.assertNotIn("/app.js", html)
        self.assertNotIn('<canvas id="map"', html)
        self.assertFalse(data.exists(), "Standalone startup must not initialize a resident database.")
        with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=2)) as connection:
            connection.request("POST", "/api/session", json.dumps({"mode": "admin"}),
                                {"Origin": origin, "Content-Type": "application/json"})
            with connection.getresponse() as response:
                self.assertEqual(response.status, 200)
                token = json.loads(response.read())["token"]
        simulated_external_worker = FileLease(data.parent / ".test-lab" / "worker.lock")
        try:
            with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=2)) as connection:
                connection.request("POST", "/api/test-lab/shutdown", "{}",
                                    {"Origin": origin, "Content-Type": "application/json",
                                     "Authorization": "Bearer " + token})
                with connection.getresponse() as response:
                    self.assertEqual(response.status, 400)
                    self.assertIn("worker is still active", response.read().decode("utf-8"))
            self.assertIsNone(process.poll(), "Shutdown must not terminate a separately leased worker.")
        finally:
            simulated_external_worker.close()
        with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=2)) as connection:
            connection.request("POST", "/api/test-lab/shutdown", "{}",
                                {"Origin": origin, "Content-Type": "application/json",
                                 "Authorization": "Bearer " + token})
            with connection.getresponse() as response:
                self.assertEqual(response.status, 200)
                self.assertTrue(json.loads(response.read())["stopping"])
        process.wait(timeout=8)
        self.assertEqual(process.returncode, 0)
        self.assertFalse(data.exists())

    def test_http_access_requires_local_admin_or_separate_phone_grant(self):
        store = Store(self.root / "production-fixture.sqlite3")
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["paused"] = True
            store.save(db, state)
        sim = Simulation(store, MockProvider(), LocalArchive())
        self.addCleanup(sim.stop)
        access = DeviceAccess(self.root / "devices.sqlite3", store.world_id,
                              "https://private-fixture.example")
        local = LocalServer(0, sim, test_lab=self.lab)
        remote = WatchtowerServer(0, sim, access, test_lab=self.lab)
        for server in (local, remote):
            thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .05})
            thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(thread.join, 2)
            self.addCleanup(server.shutdown)

        def request(server, path, body=None, headers=None):
            defaults = ({"Origin": f"http://127.0.0.1:{server.server_port}",
                         "Content-Type": "application/json"} if body is not None and server is local else {})
            with closing(http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)) as connection:
                connection.request("GET" if body is None else "POST", path,
                                   None if body is None else json.dumps(body), defaults | (headers or {}))
                with connection.getresponse() as response:
                    data = response.read()
                    return response.status, json.loads(data) if data else {}

        self.assertEqual(request(local, "/api/test-lab/configs")[0], 401)
        self.assertEqual(request(remote, "/api/test-lab/configs",
                                 headers={"Host": "private-fixture.example",
                                          "Origin": "https://private-fixture.example"})[0], 401)
        status, observer = request(local, "/api/session", {"mode": "observer"},
                                   {"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        header = {"Authorization": "Bearer " + observer["token"]}
        self.assertEqual(request(local, "/api/test-lab/configs", headers=header)[0], 403)
        status, admin = request(local, "/api/session", {"mode": "admin"},
                                {"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        header = {"Authorization": "Bearer " + admin["token"]}
        self.assertEqual(request(local, "/api/test-lab/configs", headers=header)[0], 200)
        self.assertEqual(request(local, "/api/test-lab/export/" + "a" * 32 + "/missing.json",
                                 headers=header)[0], 400)


if __name__ == "__main__":
    unittest.main()
