"""Read-only Test Lab readiness diagnostics; no inference or network sockets."""

from datetime import datetime, timedelta, timezone
from contextlib import closing
import json
from pathlib import Path
import os
import subprocess
import sys
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from tests.test_test_lab import config
from yggdrasil.inference import Ollama
from yggdrasil.test_lab import TestLab
from yggdrasil.test_lab_clearance import ACKS, stable_gpu_baseline


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "lab"
        self.lab = TestLab(self.root, mock_enabled=True)

    def payload(self, value=None):
        return {"config": value or config(), "end_utc": None, "attestations": {}}

    def test_mock_readiness_is_read_only_and_has_expiring_timestamp(self):
        db_before = (self.root / "lab.sqlite3").read_bytes()
        result = self.lab.readiness(self.payload())
        self.assertEqual(result["state"], "READY")
        self.assertEqual(result["model_profile"],
                         "mock:fixture · 4096 context · 640 output · temperature 0.65 · thinking False")
        self.assertTrue(all("state" in check and "summary" in check for check in result["checks"]))
        self.assertEqual(datetime.fromisoformat(result["expires_utc"]) -
                         datetime.fromisoformat(result["observed_utc"]), timedelta(seconds=15))
        self.assertEqual((self.root / "lab.sqlite3").read_bytes(), db_before)
        with closing(self.lab.connect()) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM clearances").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 0)
        self.assertFalse((self.root / "worker.lock").exists())

    def test_local_service_unavailable_and_model_missing_are_blocked(self):
        sample = config()
        sample.update(device="cpu", model="qwen3.8:27b")
        with patch("yggdrasil.test_lab.Ollama.status", return_value={"reachable": False,
                                                                      "models": [], "error": "offline"}):
            unavailable = self.lab.readiness(self.payload(sample))
        model_check = next(check for check in unavailable["checks"] if check["name"] == "Model and local service")
        self.assertEqual(unavailable["state"], "BLOCKED")
        self.assertIn("Start the installed local Ollama", model_check["summary"])
        with patch("yggdrasil.test_lab.Ollama.status", return_value={"reachable": True, "models": []}):
            missing = self.lab.readiness(self.payload(sample))
        self.assertEqual(missing["state"], "BLOCKED")
        self.assertIn("never downloads", next(check for check in missing["checks"]
                                               if check["name"] == "Model and local service")["summary"])
        self.assertEqual(next(check for check in missing["checks"]
                              if check["name"] == "Exact model manifest and digest")["state"], "UNKNOWN")

    def test_worker_lease_blocks_readiness_without_starting_inference(self):
        with patch.object(self.lab, "worker_busy", return_value=True):
            result = self.lab.readiness(self.payload())
        self.assertEqual(result["state"], "BLOCKED")
        check = next(check for check in result["checks"] if check["name"] == "Active worker and lease")
        self.assertEqual(check["state"], "BLOCKED")
        self.assertIn("Wait for it to finish", check["summary"])

    def test_saved_fixture_readiness_checks_seal_and_checksum(self):
        identifier = "a" * 32
        previous = self.root / "runs" / identifier
        previous.mkdir(parents=True)
        fixture_file = previous / "fixture.sqlite3"
        fixture_file.write_bytes(b"disposable fixture state")
        import hashlib
        sealed = hashlib.sha256(fixture_file.read_bytes()).hexdigest()
        (previous / "status.json").write_text(json.dumps({"state": "COMPLETE",
                                                           "fixture_sha256": sealed}), encoding="utf-8")
        sample = config()
        sample["fixture"] = "saved:" + identifier
        result = self.lab.readiness(self.payload(sample))
        fixture_check = next(check for check in result["checks"] if check["name"] == "Disposable fixture")
        self.assertEqual(fixture_check["state"], "READY")
        self.assertEqual(fixture_check["detail"]["fixture_sha256"], sealed)
        fixture_file.write_bytes(b"changed fixture state")
        blocked = self.lab.readiness(self.payload(sample))
        fixture_check = next(check for check in blocked["checks"] if check["name"] == "Disposable fixture")
        self.assertEqual(fixture_check["state"], "BLOCKED")
        self.assertIn("SHA-256", fixture_check["summary"])

    def _gpu_probe(self, utilization):
        def run(command, *args, **kwargs):
            if any(str(arg).startswith("--query-gpu=") for arg in command):
                output = f"{utilization}, 3000, 24564\n"
            else:
                output = "No running processes found\n"
            return subprocess.CompletedProcess(command, 0, stdout=output, stderr="")
        return run

    def _gpu_payload(self):
        sample = config()
        sample.update(device="gpu", model="qwen3.8:27b")
        now = datetime.now(timezone.utc)
        end = (now + timedelta(hours=2)).isoformat()
        attestations = dict.fromkeys(ACKS, True) | {"after_hours_override": True}
        return {"config": sample, "end_utc": end, "attestations": attestations}

    def _patch_gpu(self, utilization):
        return (patch("yggdrasil.test_lab.Ollama.status", return_value={"reachable": True,
                                                                       "models": ["qwen3.8:27b"]}),
                patch("yggdrasil.test_lab_clearance.subprocess.run", side_effect=self._gpu_probe(utilization)),
                patch.object(Ollama, "request", return_value={"models": []}),
                patch("yggdrasil.test_lab_clearance.time.sleep"))

    def test_33_percent_utilization_is_reported_as_blocked_by_existing_gpu_guard(self):
        patches = self._patch_gpu(33)
        with patches[0], patches[1], patches[2], patches[3]:
            result = self.lab.readiness(self._gpu_payload())
        self.assertEqual(result["state"], "BLOCKED")
        gpu = next(check for check in result["checks"] if check["name"] == "GPU baseline and workloads")
        self.assertEqual(gpu["state"], "BLOCKED")
        self.assertEqual(gpu["detail"]["gpu_percent"], 33)
        self.assertIn("limit 25%", gpu["detail"]["reason"])
        self.assertIn("free VRAM", gpu["detail"]["reason"])
        window = next(check for check in result["checks"] if check["name"] == "Owner window and attestations")
        self.assertEqual(window["state"], "READY")
        self.assertIn("did not issue or reserve", window["summary"])

    def test_clear_gpu_snapshot_reports_release_safe_ready_state(self):
        patches = self._patch_gpu(10)
        with patches[0], patches[1], patches[2], patches[3]:
            result = self.lab.readiness(self._gpu_payload())
        self.assertEqual(result["state"], "READY")
        gpu = next(check for check in result["checks"] if check["name"] == "GPU baseline and workloads")
        self.assertEqual(gpu["state"], "READY")
        self.assertEqual(gpu["detail"]["gpu_percent"], 10)
        self.assertGreaterEqual(len(gpu["detail"]["quiet_samples"]), 1)
        self.assertEqual(gpu["detail"]["primary_models"], 0)
        with closing(self.lab.connect()) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM clearances").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 0)

    def test_primary_ollama_residency_refusal_reports_model_count(self):
        with (patch("yggdrasil.test_lab.Ollama.status", return_value={"reachable": True,
                                                                       "models": ["qwen3.8:27b"]}),
              patch("yggdrasil.test_lab_clearance.subprocess.run", side_effect=self._gpu_probe(10)),
              patch.object(Ollama, "request", return_value={"models": [{"name": "qwen3.8:27b"}]}),
              patch("yggdrasil.test_lab_clearance.time.sleep")):
            result = self.lab.readiness(self._gpu_payload())
        gpu = next(check for check in result["checks"] if check["name"] == "GPU baseline and workloads")
        self.assertEqual(result["state"], "BLOCKED")
        self.assertEqual(gpu["state"], "BLOCKED")
        self.assertEqual(gpu["detail"]["primary_models"], 1)
        self.assertIn("active model", gpu["detail"]["reason"])

    def test_stable_gpu_helper_keeps_threshold_fail_closed_with_diagnostics(self):
        diagnostics = {}
        patches = self._patch_gpu(33)
        with patches[1], patches[2], patches[3]:
            with self.assertRaisesRegex(RuntimeError, "utilization 33%"):
                stable_gpu_baseline(diagnostics=diagnostics)
        self.assertEqual(diagnostics["samples"][0]["gpu_percent"], 33)
        self.assertEqual(diagnostics["samples"][0]["vram_free_mib"], 21564)

    def _saved_mock_run(self):
        lab = TestLab(self.root / f"startup-lab-{uuid4().hex}", mock_enabled=True)
        saved = lab.save({"config": config()})
        return lab, saved["id"]

    def test_pre_ready_spawn_failure_has_specific_structured_diagnostic(self):
        lab, config_id = self._saved_mock_run()
        with patch("yggdrasil.test_lab.subprocess.Popen", side_effect=OSError("spawn denied")):
            with self.assertRaisesRegex(ValueError, "could not be spawned"):
                lab.start({"config_id": config_id, "request_id": uuid4().hex})
        run = next((lab.root / "runs").iterdir())
        status = json.loads((run / "status.json").read_text(encoding="utf-8"))
        self.assertEqual(status["failure_code"], "SPAWN_FAILED")
        self.assertIn("spawn denied", status["error"])

    def test_pre_ready_process_crash_and_timeout_remain_distinct(self):
        class Exited:
            def poll(self): return 9
        lab, config_id = self._saved_mock_run()
        with patch("yggdrasil.test_lab.subprocess.Popen", return_value=Exited()):
            with self.assertRaisesRegex(ValueError, "exited before readiness"):
                lab.start({"config_id": config_id, "request_id": uuid4().hex})
        crash = json.loads((next((lab.root / "runs").iterdir()) / "status.json").read_text())
        self.assertEqual(crash["failure_code"], "PROCESS_EXITED_BEFORE_READY")

        other, other_config = self._saved_mock_run()
        class Hanging:
            def poll(self): return None
            def terminate(self): self.terminated = True
            def wait(self, timeout=None): return 0
        with patch("yggdrasil.test_lab.subprocess.Popen", return_value=Hanging()), \
                patch("yggdrasil.test_lab.time.monotonic", side_effect=[0, 4]), \
                patch("yggdrasil.test_lab.time.sleep"):
            with self.assertRaisesRegex(ValueError, "timed out before readiness"):
                other.start({"config_id": other_config, "request_id": uuid4().hex})
        timeout = json.loads((next((other.root / "runs").iterdir()) / "status.json").read_text())
        self.assertEqual(timeout["failure_code"], "READINESS_TIMEOUT")

    def test_authoritative_worker_refusal_survives_empty_log_and_release_record(self):
        lab = TestLab(self.root / "gpu-lab", mock_enabled=True)
        sample = config()
        sample.update(device="gpu", model="qwen3.8:27b")
        saved = lab.save({"config": sample})
        now = datetime.now(timezone.utc)
        with patch.dict(os.environ, {"YGG_TEST_LAB_SYNTHETIC_GPU": "1",
                                     "YGG_TEST_LAB_MOCK": "1",
                                     "YGG_TEST_LAB_SYNTHETIC_NOW": now.isoformat()}):
            lab.synthetic_gpu = True
            request_id = uuid4().hex
            receipt = lab.authorize_gpu({"config_id": saved["id"], "request_id": request_id,
                "end_utc": (now + timedelta(hours=2)).isoformat(),
                "attestations": dict.fromkeys(ACKS, True) | {"after_hours_override": True}})
            blocked = {"state": "BLOCKED", "error": "RuntimeError: GPU preflight refused: GPU utilization 33% (limit 25%), free VRAM 14564/24564 MiB."}
            release = {"owned_process_stopped": True, "host_lease_released": True,
                       "within_approved_window": True}

            class FailedWorker:
                def poll(self): return 1
                def wait(self, timeout=None): return 1

            def spawn(*args, **kwargs):
                folder = Path(args[0][-1])
                (folder / "status.json").write_text(json.dumps(blocked), encoding="utf-8")
                (folder / "results.json").write_text(json.dumps(blocked), encoding="utf-8")
                (folder / "release.json").write_text(json.dumps(release), encoding="utf-8")
                return FailedWorker()

            with patch("yggdrasil.test_lab.subprocess.Popen", side_effect=spawn):
                with self.assertRaisesRegex(ValueError, "GPU utilization 33%"):
                    lab.start({"config_id": saved["id"], "request_id": request_id,
                               "clearance_id": receipt["id"]})
        run = lab.root / "runs" / receipt["run_id"]
        status_bytes = (run / "status.json").read_bytes()
        self.assertEqual(json.loads(status_bytes), blocked)
        self.assertEqual(json.loads((run / "results.json").read_text()), blocked)
        self.assertEqual(json.loads((run / "release.json").read_text()), release)
        self.assertEqual((run / "worker.log").read_text(), "")
        self.assertEqual((run / "status.json").read_bytes(), status_bytes)
        with closing(sqlite3.connect(lab.root / "lab.sqlite3")) as db:
            self.assertEqual(db.execute("SELECT state FROM runs WHERE id=?", (receipt["run_id"],)).fetchone()[0],
                             "BLOCKED")


if __name__ == "__main__":
    unittest.main()
