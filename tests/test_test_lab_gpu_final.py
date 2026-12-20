"""No-socket GPU Test Lab path checks; these never load an Ollama model."""

from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import hashlib
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from tests.test_test_lab import config
from tools.test_lab_worker import (LabOllama, gpu_release_receipt, main, preload_gpu_model,
                                   verify_gpu_residency)
from yggdrasil.inference import Ollama
from yggdrasil.test_lab import TestLab
from yggdrasil.test_lab_clearance import (gpu_snapshot, key_at, make_local_start_receipt)


DIGEST = "a" * 64
SIZE = 16_699_799_631


def gpu_config():
    value = config()
    value.update(device="gpu", model="qwen3.8:27b", fixture="journals", decisions=2)
    return value


def resident(**changes):
    return {"model": "qwen3.8:27b", "digest": DIGEST, "size": SIZE,
            "size_vram": SIZE, "context_length": 4096} | changes


class FakeService:
    pid = 67890
    stopped = False

    def poll(self):
        return 0 if self.stopped else None

    def terminate(self):
        self.stopped = True

    def wait(self, timeout=None):
        self.stopped = True
        return 0


class GpuFinalTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.sample = gpu_config()
        local = datetime.now().astimezone()
        self.fake_now = local.replace(hour=19, minute=0, second=0, microsecond=0)
        if self.fake_now <= local:
            self.fake_now += timedelta(days=1)
        self.fake_now = self.fake_now.astimezone(timezone.utc)

    def test_residency_requires_exact_owned_model_digest_context_and_full_vram(self):
        class Client:
            models = [resident()]
            def request(self, path, timeout=3):
                self_path = path
                if self_path != "/api/ps":
                    raise AssertionError(self_path)
                return {"models": self.models}
        client = Client()
        receipt = verify_gpu_residency(client, self.sample, DIGEST, self.root, "preflight")
        self.assertEqual(receipt["size_vram"], SIZE)
        self.assertEqual(len((self.root / "residency.jsonl").read_text().splitlines()), 1)
        for changed in ({"size_vram": SIZE - 1}, {"context_length": 8192},
                        {"digest": "b" * 64}, {"model": "other:tag"}, {"size": 0}):
            client.models = [resident(**changed)]
            with self.assertRaisesRegex(RuntimeError, "differs"):
                verify_gpu_residency(client, self.sample, DIGEST, self.root, "arm-start")
        client.models = []
        with self.assertRaisesRegex(RuntimeError, "exactly one"):
            verify_gpu_residency(client, self.sample, DIGEST, self.root, "arm-start")

    def test_empty_model_load_precedes_residency_without_a_decision(self):
        class Client:
            loaded = False
            calls = []

            def request(self, path, payload=None, timeout=3, inference=False):
                self.calls.append((path, payload, timeout, inference))
                if path == "/api/ps":
                    return {"models": [resident()] if self.loaded else []}
                if path == "/api/generate":
                    self.loaded = True
                    return {"done": True, "model": self_model, "load_duration": 1000}
                raise AssertionError(path)

        self_model = self.sample["model"]
        client = Client()
        with self.assertRaisesRegex(RuntimeError, "exactly one"):
            verify_gpu_residency(client, self.sample, DIGEST, self.root, "before-load")
        preload_gpu_model(client, self.sample, self.root)
        verify_gpu_residency(client, self.sample, DIGEST, self.root, "preflight")
        path, payload, timeout, inference = client.calls[1]
        self.assertEqual(path, "/api/generate")
        self.assertEqual(payload, {"model": self_model, "stream": False,
                                   "keep_alive": "2m", "options": {
                                       "num_ctx": 4096, "num_predict": 640,
                                       "temperature": .65}})
        self.assertEqual(timeout, 300)
        self.assertTrue(inference)
        self.assertNotIn("prompt", payload)
        self.assertEqual(json.loads((self.root / "model-load.json").read_text())["model"], self_model)

    def test_actual_gpu_request_checks_profile_and_rejects_seed(self):
        wire = io.StringIO()
        provider = LabOllama(17888, self.sample, wire)
        payload = {"model": self.sample["model"], "stream": False, "think": False,
                   "options": {"num_ctx": 4096, "num_predict": 640}, "messages": []}
        answer = {"done": True, "message": {"content": '{"choice":"idle"}'},
                  "eval_count": 2, "prompt_eval_count": 10}
        with patch.object(Ollama, "request", return_value=answer):
            provider.request("/api/chat", payload, inference=True)
            saved = json.loads(wire.getvalue().splitlines()[0])["input"]
            self.assertEqual(saved["options"], {"num_ctx": 4096, "num_predict": 640,
                                                 "temperature": .65})
            self.assertNotIn("seed", saved["options"])
            for bad in (dict(payload, model="other:tag"),
                        dict(payload, options=payload["options"] | {"seed": 7}),
                        dict(payload, options=payload["options"] | {"num_ctx": 8192})):
                with self.assertRaisesRegex(RuntimeError, "differs"):
                    provider.request("/api/chat", bad, inference=True)

    def test_runtime_gpu_pressure_recycled_pid_and_malformed_primary_refuse(self):
        stats = "15, 22000, 24564\n"
        primary = {"models": []}
        stamp = 100.0
        def command(argv, **kwargs):
            output = stats if "--query-gpu=utilization.gpu,memory.used,memory.total" in argv else "43210, explorer.exe\n"
            return subprocess.CompletedProcess(argv, 0, output, "")
        with patch("yggdrasil.test_lab_clearance.subprocess.run", side_effect=command), patch(
                "yggdrasil.test_lab_clearance.psutil.Process") as process, patch(
                "yggdrasil.test_lab_clearance.Ollama.request", side_effect=lambda *a, **kw: primary):
            process.return_value.children.return_value = []
            process.return_value.create_time.side_effect = lambda: stamp
            sample = gpu_snapshot(owned_pid=67890, baseline_pids=[43210])
            self.assertEqual(sample["compute_created"]["43210"], 100.0)
            stamp = 0.0
            with self.assertRaisesRegex(RuntimeError, "creation identity"):
                gpu_snapshot(owned_pid=67890, baseline_pids=[43210])
            stamp = 200.0
            with self.assertRaisesRegex(RuntimeError, "replaced"):
                gpu_snapshot(owned_pid=67890, baseline_pids=[43210],
                             baseline_created={"43210": 100.0})
            stamp = 100.0
            stats = "15, 24000, 24564\n"
            with self.assertRaisesRegex(RuntimeError, "600 MiB"):
                gpu_snapshot(owned_pid=67890, baseline_pids=[43210])
            stats = "15, 22000, 24564\n"
            primary = {}
            with self.assertRaisesRegex(RuntimeError, "malformed"):
                gpu_snapshot(owned_pid=67890, baseline_pids=[43210])

    def test_release_receipt_marks_late_or_unverified(self):
        end = self.fake_now + timedelta(hours=2)
        clearance = {"end_utc": end.isoformat()}
        early = gpu_release_receipt(clearance, stopped=True, lease_released=True,
                                    now=end.timestamp() - 121)
        self.assertTrue(early["within_approved_window"])
        self.assertEqual(early["seconds_before_window_end"], 121)
        late = gpu_release_receipt(clearance, stopped=True, lease_released=True,
                                   now=end.timestamp() + 1)
        self.assertFalse(late["within_approved_window"])
        self.assertFalse(gpu_release_receipt(clearance, stopped=False, lease_released=True,
                                             now=end.timestamp() - 10)["owned_process_stopped"])

    def setup_run(self):
        lab = TestLab(self.root / "lab", mock_enabled=True)
        key_at(lab.root, create=True)  # disposable test-only key; production never auto-creates one
        sample = gpu_config()
        saved = lab.save({"config": sample})
        request_id = uuid4().hex
        run_id = uuid4().hex
        run = lab.root / "runs" / run_id
        run.mkdir()
        from yggdrasil.test_lab import validate_config
        sample = validate_config(sample, mock_enabled=True)
        (run / "config.json").write_text(json.dumps(sample), encoding="utf-8")
        token = "fixture-launch-token"
        self.launch_token = token
        expected_config = hashlib.sha256(json.dumps(
            sample, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
        receipt = make_local_start_receipt(lab.root, config=sample, config_id=saved["id"],
                                           request_id=request_id, run_id=run_id)
        (run / "clearance.json").write_text(json.dumps(receipt), encoding="utf-8")
        (run / "launch.json").write_text(json.dumps({
            "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
            "run_id": run_id, "config_id": saved["id"], "request_id": request_id,
            "config_sha256": expected_config}), encoding="utf-8")
        with closing(sqlite3.connect(lab.root / "lab.sqlite3")) as db, db:
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?)",
                       (run_id, request_id, saved["id"], self.fake_now.isoformat(), "running"))
        return run

    def test_signed_owner_receipt_run_claimed_before_failed_probe_and_cannot_retry(self):
        run = self.setup_run()
        with patch.dict(os.environ, {"YGG_TEST_LAB_MOCK": "1",
                                     "YGG_TEST_LAB_ROOT": str((self.root / "lab").resolve()),
                                     "YGG_TEST_LAB_LAUNCH_TOKEN": self.launch_token}), patch.object(
                sys, "argv", ["test_lab_worker", str(run)]), patch(
                "tools.test_lab_worker.stable_gpu_baseline", side_effect=RuntimeError("busy GPU")):
            self.assertEqual(main(), 1)
            self.assertEqual(json.loads((run / "status.json").read_text())["state"], "BLOCKED")
            self.assertTrue((run / "gpu-started").is_file())
            self.assertTrue((run / "release.json").is_file())
            self.assertEqual(main(), 1)
            self.assertIn("FileExistsError", json.loads((run / "status.json").read_text())["error"])

    def test_worker_refuses_missing_receipt_before_gpu_preflight(self):
        run = self.setup_run()
        (run / "clearance.json").unlink()
        with patch.dict(os.environ, {"YGG_TEST_LAB_MOCK": "1",
                                     "YGG_TEST_LAB_ROOT": str((self.root / "lab").resolve()),
                                     "YGG_TEST_LAB_LAUNCH_TOKEN": self.launch_token}), patch.object(
                sys, "argv", ["test_lab_worker", str(run)]), patch(
                "tools.test_lab_worker.stable_gpu_baseline") as probe:
            self.assertEqual(main(), 1)
            probe.assert_not_called()
        self.assertEqual(json.loads((run / "status.json").read_text())["state"], "BLOCKED")
        self.assertIn("receipt is missing", json.loads((run / "status.json").read_text())["error"])

    def test_no_socket_owned_gpu_path_completes_both_arms_and_releases(self):
        """Run the signed-receipt/preflight/arm path with transport and OS mocked."""
        run = self.setup_run()
        service = FakeService()
        service.stopped = False
        calls = []
        load_calls = []

        def fake_request(instance, path, payload=None, timeout=3, inference=False):
            if path == "/api/tags":
                return {"models": [{"name": self.sample["model"], "digest": DIGEST}]}
            if path == "/api/show":
                return {"model_info": {"general.architecture": "qwen3"},
                        "modelfile": "FROM C:/ollama/blobs/sha256-" + DIGEST}
            if path == "/api/ps":
                return {"models": [resident()] if load_calls else []}
            if path == "/api/generate":
                load_calls.append(payload)
                return {"done": True, "model": self.sample["model"], "load_duration": 1000}
            if path == "/api/chat":
                calls.append(payload)
                time.sleep(.005)
                return {"done": True, "message": {"content": '{"choice":"idle"}'},
                        "eval_count": 3, "prompt_eval_count": 20}
            raise AssertionError(path)

        @contextmanager
        def fake_ollama(*args, **kwargs):
            yield Ollama(18181), service, "0.test"
            service.stopped = True

        @contextmanager
        def fake_job(*args, **kwargs):
            yield object()

        baseline = {"compute_pids": [], "compute_names": {}, "compute_created": {}}
        sample = {"gpu_utilization_percent": 10, "gpu_memory_used_mib": 21000,
                  "gpu_memory_total_mib": 24564, "compute_pids": [],
                  "compute_names": {}, "compute_created": {}}
        with patch.dict(os.environ, {"YGG_TEST_LAB_MOCK": "1",
                                     "YGG_TEST_LAB_ROOT": str((self.root / "lab").resolve()),
                                     "YGG_TEST_LAB_LAUNCH_TOKEN": self.launch_token}), patch.object(
                sys, "argv", ["test_lab_worker", str(run)]), patch(
                "tools.test_lab_worker.stable_gpu_baseline", return_value=baseline), patch(
                "tools.test_lab_worker.gpu_snapshot", return_value=sample), patch(
                "tools.test_lab_worker.QualificationJob", fake_job), patch(
                "tools.test_lab_worker.isolated_ollama", fake_ollama), patch(
                "tools.test_lab_worker.Ollama.request", fake_request), patch(
                "tools.test_lab_worker.psutil.virtual_memory") as memory:
            memory.return_value.available = 128 * 1024**3
            memory.return_value.percent = 25
            self.assertEqual(main(), 0)
        result = json.loads((run / "results.json").read_text())
        self.assertEqual(result["state"], "COMPLETE")
        self.assertEqual([arm["qualified"] for arm in result["arms"]], [2, 2])
        self.assertEqual(result["gpu_release"]["mode"], "single_use_owner_receipt")
        self.assertTrue(result["gpu_release"]["owned_process_stopped"])
        self.assertTrue((run / "gpu-started").is_file())
        self.assertEqual(len(load_calls), 1)
        self.assertTrue((run / "model-load.json").is_file())
        self.assertEqual(TestLab(self.root / "lab", mock_enabled=True).export(run.name, "model-load.json"),
                         run / "model-load.json")
        self.assertEqual([json.loads(line)["stage"] for line in
                          (run / "residency.jsonl").read_text().splitlines()],
                         ["preflight", "arm-1-start", "arm-1-end", "arm-2-start",
                          "arm-2-end", "final"])
        self.assertGreaterEqual(len(calls), 4)
        for payload in calls:
            self.assertEqual(payload["model"], self.sample["model"])
            self.assertEqual(payload["think"], False)
            self.assertEqual(payload["options"], {"num_ctx": 4096,
                                                  "num_predict": 640,
                                                  "temperature": .65})
            self.assertNotIn("seed", payload)
