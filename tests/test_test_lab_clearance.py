"""Owner GPU receipt checks use mock transport and never load a model."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import sys
import time
import unittest
from unittest.mock import patch
import psutil

from tests.test_test_lab import config
from yggdrasil.inference import InferenceError
from yggdrasil.test_lab import TestLab
from yggdrasil.test_lab_clearance import (ACKS, DAYTIME_OVERRIDE, gpu_snapshot, make_receipt,
                                          key_at, make_local_start_receipt, stable_gpu_baseline,
                                          verify_local_start_receipt, verify_receipt)
from tools.test_lab_worker import Control, GpuMonitor, LabGuard, required_gpu_seconds


def after_hours():
    local = datetime.now().astimezone()
    candidate = local.replace(hour=19, minute=0, second=0, microsecond=0)
    if candidate <= local:
        candidate += timedelta(days=1)
    return candidate.astimezone(timezone.utc)


class TestLabClearanceTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        key_at(self.root, create=True)  # disposable test-only key
        self.now = after_hours()
        self.sample = config()
        self.sample["device"] = "gpu"
        self.sample["model"] = "qwen3.8:27b"

    def receipt(self):
        return make_receipt(self.root, config=self.sample, config_id="a" * 32,
                            request_id="b" * 32, run_id="c" * 32,
                            end_utc=(self.now + timedelta(hours=2)).isoformat(),
                            acknowledgments=dict.fromkeys(ACKS, True), now=self.now)

    def test_missing_expired_tampered_and_wrong_run_receipts_fail_closed(self):
        receipt = self.receipt()
        self.assertEqual(verify_receipt(self.root, receipt, config=self.sample,
                                        run_id="c" * 32, now=self.now)["device"], "gpu")
        with self.assertRaisesRegex(ValueError, "match"):
            verify_receipt(self.root, receipt, config=self.sample, run_id="d" * 32, now=self.now)
        changed = dict(receipt, end_utc=(self.now + timedelta(hours=6)).isoformat())
        with self.assertRaisesRegex(ValueError, "signature"):
            verify_receipt(self.root, changed, config=self.sample, run_id="c" * 32, now=self.now)
        changed_config = dict(self.sample, context=8192)
        with self.assertRaisesRegex(ValueError, "match"):
            verify_receipt(self.root, receipt, config=changed_config, run_id="c" * 32, now=self.now)
        with self.assertRaisesRegex(ValueError, "expired"):
            verify_receipt(self.root, receipt, config=self.sample, run_id="c" * 32,
                           now=self.now + timedelta(minutes=6))

    def test_owner_attestation_is_required_and_window_is_bounded(self):
        with self.assertRaisesRegex(ValueError, "Confirm"):
            make_receipt(self.root, config=self.sample, config_id="a" * 32,
                         request_id="b" * 32, run_id="c" * 32,
                         end_utc=(self.now + timedelta(hours=2)).isoformat(),
                         acknowledgments={key: False for key in ACKS}, now=self.now)
        with self.assertRaisesRegex(ValueError, "eight hours"):
            make_receipt(self.root, config=self.sample, config_id="a" * 32,
                         request_id="b" * 32, run_id="c" * 32,
                         end_utc=(self.now + timedelta(hours=9)).isoformat(),
                         acknowledgments=dict.fromkeys(ACKS, True), now=self.now)

    def test_daytime_window_requires_explicit_owner_override(self):
        daytime = datetime.now().astimezone().replace(hour=12, minute=0, second=0,
                                                       microsecond=0).astimezone(timezone.utc)
        end = daytime + timedelta(hours=2)
        attestations = dict.fromkeys(ACKS, True)
        with self.assertRaisesRegex(ValueError, "daytime override"):
            make_receipt(self.root, config=self.sample, config_id="a" * 32,
                         request_id="b" * 32, run_id="c" * 32,
                         end_utc=end.isoformat(), acknowledgments=attestations, now=daytime)
        daytime_attestations = attestations | {DAYTIME_OVERRIDE: True}
        receipt = make_receipt(self.root, config=self.sample, config_id="a" * 32,
                               request_id="b" * 32, run_id="c" * 32,
                               end_utc=end.isoformat(), acknowledgments=daytime_attestations,
                               now=daytime)
        self.assertTrue(receipt["attestations"][DAYTIME_OVERRIDE])
        self.assertTrue(verify_receipt(self.root, receipt, config=self.sample,
                                       run_id="c" * 32, now=daytime))
        tampered = json.loads(json.dumps(receipt))
        tampered["attestations"][DAYTIME_OVERRIDE] = False
        with self.assertRaisesRegex(ValueError, "signature"):
            verify_receipt(self.root, tampered, config=self.sample,
                           run_id="c" * 32, now=daytime)

    def test_local_owner_start_consumes_single_use_signed_receipt(self):
        environment = {"YGG_TEST_LAB_MOCK": "1", "YGG_TEST_LAB_SYNTHETIC_GPU": "1",
                       "YGG_TEST_LAB_SYNTHETIC_NOW": self.now.isoformat()}
        with patch.dict(os.environ, environment):
            lab = TestLab(self.root / "lab", mock_enabled=True)
            key_at(lab.root, create=True)  # disposable test-only signing key
            gpu_sample = dict(self.sample, device="gpu", model="qwen3.8:27b")
            saved = lab.save({"config": gpu_sample})
            request = "f" * 32
            with self.assertRaisesRegex(ValueError, "single-use local GPU owner receipt"):
                lab.start({"config_id": saved["id"], "request_id": request})
            run = lab.start_owner({"config_id": saved["id"], "request_id": request})
            lab.process.wait(timeout=20)
            result = lab.status(run["id"])
            self.assertEqual(result["state"], "COMPLETE")
            self.assertTrue(result["synthetic_gpu_mock_transport"])
            self.assertEqual([arm["qualified"] for arm in result["arms"]], [3, 3])
            self.assertEqual(lab.start({"config_id": saved["id"], "request_id": request}),
                             {"id": run["id"], "duplicate": True})
            self.assertTrue((lab.root / "runs" / run["id"] / "release.json").is_file())
            release = json.loads((lab.root / "runs" / run["id"] / "release.json").read_text(encoding="utf-8"))
            self.assertEqual(release["mode"], "single_use_owner_receipt")
            with closing(lab.connect()) as db:
                self.assertEqual(db.execute("SELECT used FROM clearances WHERE run_id=?", (run["id"],)).fetchone()[0], 1)
            self.assertTrue(lab.export(run["id"], "source_receipt.json").is_file())
            self.assertTrue(lab.export(run["id"], "profile.json").is_file())
            folder = lab.root / "runs" / run["id"]
            direct = subprocess.run([sys.executable, "-m", "tools.test_lab_worker", str(folder)],
                                    cwd=Path(__file__).resolve().parents[1], capture_output=True,
                                    text=True, timeout=8, env=os.environ.copy())
            self.assertNotEqual(direct.returncode, 0)
            self.assertIn("must be launched by the backend", direct.stderr + direct.stdout)

    def test_single_use_receipt_rejects_tampering_expiry_and_missing_key(self):
        root = self.root / "receipt-root"
        root.mkdir()
        key_at(root, create=True)  # disposable test-only signing key
        receipt = make_local_start_receipt(root, config=self.sample, config_id="a" * 32,
                                           request_id="b" * 32, run_id="c" * 32, now=self.now)
        self.assertEqual(verify_local_start_receipt(root, receipt, config=self.sample,
            config_id="a" * 32, run_id="c" * 32, request_id="b" * 32,
            now=self.now + timedelta(seconds=1))["authorization"], "local_authenticated_admin_start")
        altered = dict(receipt, run_id="d" * 32)
        with self.assertRaisesRegex(ValueError, "signature"):
            verify_local_start_receipt(root, altered, config=self.sample, config_id="a" * 32,
                run_id="d" * 32, request_id="b" * 32, now=self.now)
        with self.assertRaisesRegex(ValueError, "expired"):
            verify_local_start_receipt(root, receipt, config=self.sample, config_id="a" * 32,
                run_id="c" * 32, request_id="b" * 32, now=self.now + timedelta(minutes=6))
        (root / "clearance.key").unlink()
        with self.assertRaisesRegex(ValueError, "missing or unreadable"):
            verify_local_start_receipt(root, receipt, config=self.sample, config_id="a" * 32,
                run_id="c" * 32, request_id="b" * 32, now=self.now)

    def test_owner_start_does_not_create_missing_private_key(self):
        root = self.root / "no-key-lab"
        lab = TestLab(root, mock_enabled=True)
        saved = lab.save({"config": dict(self.sample, device="gpu")})
        with self.assertRaisesRegex(ValueError, "missing or unreadable"):
            lab.start_owner({"config_id": saved["id"], "request_id": "d" * 32})
        self.assertFalse((root / "clearance.key").exists())
        self.assertEqual(lab.runs(), [])

    def test_gpu_probe_rejects_competing_compute_and_missing_telemetry(self):
        processes = "43210, C:\\Program Files\\Ollama\\ollama.exe\n"
        def completed(argv, **kwargs):
            output = "2, 512, 24576\n" if "--query-gpu=utilization.gpu,memory.used,memory.total" in argv else processes
            return subprocess.CompletedProcess(argv, 0, output, "")
        with patch("yggdrasil.test_lab_clearance.subprocess.run", side_effect=completed), patch(
                "yggdrasil.test_lab_clearance.Ollama.request", return_value={"models": []}):
            with self.assertRaisesRegex(RuntimeError, "competing"):
                gpu_snapshot()
        with patch("yggdrasil.test_lab_clearance.subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(RuntimeError, "telemetry is unavailable"):
                gpu_snapshot()

    def test_wddm_desktop_baseline_allows_existing_gui_but_blocks_new_pid(self):
        processes = "43210, C:\\Windows\\explorer.exe\n54321, C:\\Program Files\\Chrome\\chrome.exe\n"
        def completed(argv, **kwargs):
            output = "20, 4110, 24564\n" if "--query-gpu=utilization.gpu,memory.used,memory.total" in argv else processes
            return subprocess.CompletedProcess(argv, 0, output, "")
        with patch("yggdrasil.test_lab_clearance.subprocess.run", side_effect=completed), patch(
                "yggdrasil.test_lab_clearance.Ollama.request", return_value={"models": []}), patch(
                "yggdrasil.test_lab_clearance.psutil.Process") as owned:
            owned.return_value.create_time.return_value = 123.0
            owned.return_value.children.return_value = []
            baseline = gpu_snapshot()
            self.assertEqual(baseline["compute_pids"], [43210, 54321])
            gpu_snapshot(owned_pid=60000, baseline_pids=baseline["compute_pids"])
            processes += "65432, C:\\Windows\\notepad.exe\n"
            with self.assertRaisesRegex(RuntimeError, "new non-owned"):
                gpu_snapshot(owned_pid=60000, baseline_pids=baseline["compute_pids"])
            processes = processes.replace("C:\\Windows\\explorer.exe", "C:\\Windows\\calc.exe")
            processes = processes.replace("65432, C:\\Windows\\notepad.exe\n", "")
            with self.assertRaisesRegex(RuntimeError, "identity changed"):
                gpu_snapshot(owned_pid=60000, baseline_pids=baseline["compute_pids"],
                             baseline_names=baseline["compute_names"])

    def test_unknown_gpu_identity_fails_closed_when_os_cannot_resolve_it(self):
        def completed(argv, **kwargs):
            output = "5, 1000, 24564\n" if "--query-gpu=utilization.gpu,memory.used,memory.total" in argv else "43210, [Insufficient Permissions]\n"
            return subprocess.CompletedProcess(argv, 0, output, "")
        with patch("yggdrasil.test_lab_clearance.subprocess.run", side_effect=completed), patch(
                "yggdrasil.test_lab_clearance.psutil.Process", side_effect=psutil.NoSuchProcess(43210)):
            with self.assertRaisesRegex(RuntimeError, "identity could not be verified"):
                gpu_snapshot()

    def test_primary_ollama_probe_rejects_unverified_residency(self):
        def completed(argv, **kwargs):
            output = "5, 1000, 24564\n" if "--query-gpu=utilization.gpu,memory.used,memory.total" in argv else ""
            return subprocess.CompletedProcess(argv, 0, output, "")
        with patch("yggdrasil.test_lab_clearance.subprocess.run", side_effect=completed):
            with patch("yggdrasil.test_lab_clearance.Ollama.request", side_effect=InferenceError("HTTP 500")):
                with self.assertRaisesRegex(RuntimeError, "residency could not be verified"):
                    gpu_snapshot()
            refused = InferenceError("connection refused")
            refused.__cause__ = ConnectionRefusedError()
            with patch("yggdrasil.test_lab_clearance.Ollama.request", side_effect=refused):
                self.assertEqual(gpu_snapshot()["primary_models"], 0)

    def test_quiet_gpu_baseline_requires_all_samples_and_keeps_seen_pids(self):
        samples = [{"gpu_percent": 12, "vram_free_mib": 20000, "compute_pids": [1],
                    "compute_names": {"1": "explorer.exe"}, "compute_created": {"1": 100.0}},
                   {"gpu_percent": 18, "vram_free_mib": 19500, "compute_pids": [1, 2],
                    "compute_names": {"1": "explorer.exe", "2": "chrome.exe"},
                    "compute_created": {"1": 100.0, "2": 200.0}},
                   {"gpu_percent": 15, "vram_free_mib": 19800, "compute_pids": [2],
                    "compute_names": {"2": "chrome.exe"}, "compute_created": {"2": 200.0}}]
        with patch("yggdrasil.test_lab_clearance.gpu_snapshot", side_effect=samples), patch(
                "yggdrasil.test_lab_clearance.time.sleep") as sleeping:
            baseline = stable_gpu_baseline()
        self.assertEqual(baseline["compute_pids"], [1, 2])
        self.assertEqual(baseline["compute_names"], {"1": "explorer.exe", "2": "chrome.exe"})
        self.assertEqual(len(baseline["quiet_samples"]), 3)
        self.assertEqual(sleeping.call_count, 2)
        with patch("yggdrasil.test_lab_clearance.gpu_snapshot", side_effect=[samples[0], RuntimeError("busy")]), patch(
                "yggdrasil.test_lab_clearance.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "busy"):
                stable_gpu_baseline()

    def test_monitor_aborts_only_its_owned_worker_on_conflict(self):
        class OwnedService:
            pid = 12345
            stopped = False
            def poll(self):
                return 1 if self.stopped else None
            def terminate(self):
                self.stopped = True
        owned = OwnedService()
        control = Control(self.root, {"state": "running"}, time.time() + 20)
        with LabGuard(time.time() + 20, control, owned_process=owned) as guard:
            control.guard = guard
            with patch("tools.test_lab_worker.gpu_snapshot", side_effect=RuntimeError("competing process")):
                with GpuMonitor(self.root, owned, guard):
                    deadline = time.monotonic() + 2
                    while guard.resource_failure is None and time.monotonic() < deadline:
                        time.sleep(.01)
                    self.assertTrue(owned.stopped)
                    with self.assertRaisesRegex(RuntimeError, "competing process"):
                        guard.check()

    def test_conservative_forecast_requires_a_window_with_restoration_margin(self):
        self.assertEqual(required_gpu_seconds(1.2, 2000), 5640.0)
        self.assertEqual(required_gpu_seconds(3.0, 2000), 9000.0)
        with self.assertRaises(ValueError):
            required_gpu_seconds(0, 2000)


if __name__ == "__main__":
    unittest.main()
