from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
import hashlib
import json

from tools.mimir_gpu import GPUWindow, exact_options
from tools.mimir_qualify import setup_fixture, trial, wire_response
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
                                           "port": 8765, "ollama_port": 11434, "options": options}))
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
