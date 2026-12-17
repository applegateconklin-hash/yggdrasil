from datetime import datetime, timezone
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import hashlib
import json

from tools.mimir_gpu import GPUWindow, exact_options
from tools.mimir_qualify import audit_wire, require_arm_window, setup_fixture, trial, wire_response
from tools.qualify_cpu_ollama import reported_compute_devices, reports_library
from tools.release_switch_qualify import ModelFixture


class QualificationToolsTests(TestCase):
    def test_ollama_cuda_report_can_follow_http_readiness_and_use_uppercase(self):
        with TemporaryDirectory() as temp:
            log = Path(temp) / "ollama.log"
            log.write_text('msg="Listening on 127.0.0.1:51945"\n', encoding="utf8")

            def report_later():
                from time import sleep
                sleep(.1)
                with log.open("a", encoding="utf8") as output:
                    output.write('msg="inference compute" library=CUDA name=CUDA0\n')

            thread = Thread(target=report_later)
            thread.start()
            try:
                devices = reported_compute_devices(log, process=type("Running", (), {"poll": lambda self: None})(), timeout=2)
            finally:
                thread.join()
            self.assertTrue(reports_library(devices, "cuda"))
            self.assertFalse(reports_library(devices, "cpu"))

    def test_wire_preserves_exact_action_text_without_reasoning(self):
        schema = {"anyOf": [{"required": ["choice"], "properties": {"choice": {"enum": ["idle"]}}}]}
        content = '{ "choice": "idle" }'
        result = wire_response({"done": True, "message": {"content": content, "thinking": "secret"}}, schema)
        self.assertEqual(result["selected_json"], content)
        self.assertNotIn("secret", json.dumps(result))
        rejected = wire_response({"message": {"content": "<think>hidden</think>"}}, schema)
        self.assertNotIn("selected_json", rejected)
        self.assertEqual(len(rejected["unretained_content_sha256"]), 64)

    def test_gpu_window_checks_explicit_time_and_production_pause(self):
        fixed = datetime(2026, 12, 16, 6, 5, tzinfo=timezone.utc)
        options = exact_options({"model": "qwen3.8:27b", "interval": 11, "timeout": 120, "retries": 1,
                                 "context": 4096, "tokens": 640})
        with TemporaryDirectory() as directory:
            profile = Path(directory) / "profile.json"
            profile.write_text(json.dumps({"runtime_fingerprint": "build", "world": "world",
                                           "port": 8765, "ollama_port": 11434, "options": options,
                                           "gpu_reference": {"size": 100, "size_vram": 100,
                                                             "context_length": 4096}}))
            window = profile.with_name("window.json")
            authorization = {"profile_sha256": hashlib.sha256(profile.read_bytes()).hexdigest(),
                             "start_utc": "2026-12-16T06:00:00+00:00", "end_utc": "2026-12-16T07:00:00+00:00"}
            with patch("tools.mimir_gpu.now", return_value=fixed):
                window.write_text(json.dumps(authorization | {"end_utc": "2026-12-16T06:10:00+00:00"}))
                with self.assertRaisesRegex(RuntimeError, "window is closed or too short"):
                    GPUWindow(profile, window, 1200)
                window.write_text(json.dumps(authorization))
                with (patch("tools.mimir_gpu.inspect_pair", return_value={"runtime": "build", "world_id": "world"}),
                      patch("tools.mimir_gpu.windows_desktop", return_value=Path(directory)),
                      patch("tools.mimir_gpu.local_request", side_effect=[
                          {"ready": True, "world_id": "world", "pid": 7},
                          {"status": {"paused": False, "busy": False, "stopping": False}, "config": options},
                      ])):
                    with self.assertRaisesRegex(RuntimeError, "must stay paused"):
                        GPUWindow(profile, window, 1200)

    def test_guarded_world_can_keep_distinct_trial_context(self):
        guard = GPUWindow.__new__(GPUWindow)
        guard.profile = {
            "options": {"model": "qwen3.8:27b", "context": 8192, "tokens": 1600},
            "trial_options": {"model": "qwen3.8:27b", "context": 4096, "tokens": 640},
            "gpu_reference": {"size": 100, "size_vram": 100, "context_length": 8192},
            "trial_gpu_reference": {"size": 100, "size_vram": 100, "context_length": 4096},
        }
        provider = SimpleNamespace(request=lambda *_args, **_kwargs: {"models": [
            {"model": "qwen3.8:27b", "size": 100, "size_vram": 100, "context_length": 4096}]})
        with patch.object(GPUWindow, "check_production", return_value={}):
            self.assertTrue(guard.sample(provider))

    def test_trial_keeps_fixture_inputs_and_raw_action_over_the_provider_api(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            world = root / "fixture.sqlite3"
            setup_fixture(world, "projects")
            with ThreadingHTTPServer(("127.0.0.1", 0), ModelFixture) as endpoint:
                worker = Thread(target=endpoint.serve_forever, kwargs={"poll_interval": .05})
                worker.start()
                try:
                    trial(world, 7, endpoint.server_port, root, 4)
                finally:
                    endpoint.shutdown()
                    worker.join(timeout=3)
            rows = [json.loads(line) for line in (root / "provider-wire.jsonl").read_text().splitlines()]
            self.assertTrue(rows)
            self.assertEqual(rows[0]["input"]["model"], "qwen3.8:27b")
            self.assertIn("num_ctx", rows[0]["input"]["options"])
            self.assertEqual(json.loads(rows[0]["output"]["selected_json"])["choice"], "write")
            self.assertTrue(json.loads((root / "window.json").read_text())["identity_preserved_on_reopen"])
            checked = audit_wire(root / "provider-wire.jsonl", "projects", "qwen3.8:27b",
                                 {"context": 4096, "tokens": 640}, allow_cpu_threads=True)
            self.assertEqual(checked["chat_requests_verified"], len(rows))

    def test_versioned_intention_fixture_preserves_original_project_fixture(self):
        from yggdrasil.store import Store
        with TemporaryDirectory() as directory:
            root = Path(directory)
            original, versioned = root / "original.sqlite3", root / "intention.sqlite3"
            setup_fixture(original, "projects")
            setup_fixture(versioned, "intentions_v2")
            for path, expected, name in ((original, 0, "Cedar"), (versioned, 1, "Ash")):
                with closing(Store(path, create=False)) as store:
                    with store.transaction() as db:
                        state = store.state(db)
                        self.assertEqual(state["identity"]["name"], name)
                        self.assertEqual(db.execute("SELECT count(*) FROM intentions").fetchone()[0], expected)
                        if expected:
                            link = db.execute("SELECT link FROM intentions").fetchone()[0]
                            self.assertTrue(link.startswith("artifact:draft-"))

    def test_short_arm_preserves_restoration_margin(self):
        fixed = datetime(2026, 12, 16, 6, 0, tzinfo=timezone.utc)
        with patch("tools.mimir_gpu.now", return_value=fixed):
            require_arm_window(SimpleNamespace(end=fixed.replace(hour=6, minute=25)), 600)
            with self.assertRaisesRegex(RuntimeError, "restoration margin"):
                require_arm_window(SimpleNamespace(end=fixed.replace(hour=6, minute=24)), 600)
