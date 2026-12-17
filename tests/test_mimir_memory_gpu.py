"""CPU-only safeguards for the disposable memory comparison launcher."""

import hashlib
import io
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest

from tests.support import MockProvider, stalled_ollama
from tools.mimir_cpu_opportunity import fixture
from tools.mimir_memory_gpu import (GuardedOllama, RESTORE_MARGIN_SECONDS, arm, bounded_request_timeout,
                                    dry_run_pairs, forecast_arm_seconds, forecast_pair_seconds)
from yggdrasil.inference import InferenceError
from yggdrasil.store import Store


class MemoryHarnessTests(unittest.TestCase):
    def test_in_flight_loopback_request_times_out_and_records_failure(self):
        class FreePrimary:
            def request(self, path, timeout):
                return {"models": []}

        with stalled_ollama() as server:
            wire = io.StringIO()
            provider = GuardedOllama(server.server_address[1], wire, time.time() + 10,
                                     FreePrimary())
            payload = {"model": "qwen3.8:27b", "think": False,
                       "options": {"num_ctx": 4096, "num_predict": 640, "temperature": .65}}
            with self.assertRaises(InferenceError):
                provider.request("/api/chat", payload, timeout=.25, inference=True)
            self.assertTrue(server.body_started.is_set())
            self.assertEqual(len(provider.latencies), 1)
            self.assertLess(provider.latencies[0], 2)
            self.assertEqual(json.loads(wire.getvalue())["failure"], "InferenceError")

    def test_forecast_excludes_one_time_cold_load_and_reserves_recovery(self):
        timings = [59.3, .94, 2.09]
        self.assertAlmostEqual(forecast_pair_seconds(timings), 493.5)
        self.assertAlmostEqual(forecast_arm_seconds(timings), 186.75)
        self.assertEqual(RESTORE_MARGIN_SECONDS, 120)
        self.assertEqual(bounded_request_timeout(180, 10), 5)
        self.assertEqual(bounded_request_timeout(180, 100), 95)
        with self.assertRaises(TimeoutError):
            bounded_request_timeout(180, 9.99)
        with self.assertRaises(ValueError):
            forecast_pair_seconds([59.3, .94])

    def test_expired_cutoff_refuses_arm_before_copy_or_model_call(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            source, digest = fixture(path, "journals")
            provider = MockProvider()
            target = path / "never-started"
            with self.assertRaisesRegex(TimeoutError, "no disposable decision"):
                arm(provider, source, digest, target, False, time.time() - 1)
            self.assertFalse(target.exists())
            self.assertEqual(provider.calls, [])

    def test_two_counterbalanced_pairs_have_sealed_starts_and_exact_actions(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            source, digest = fixture(path, "journals")
            start_bytes = source.read_bytes()
            results = dry_run_pairs(path, source, digest, MockProvider)
            self.assertEqual([row["memory_enabled"] for row in results],
                             [False, True, True, False])
            self.assertEqual([row["accepted"] for row in results], [50] * 4)
            self.assertEqual([row["provider_calls"] for row in results], [50] * 4)
            self.assertEqual(source.read_bytes(), start_bytes)
            self.assertEqual(hashlib.sha256(start_bytes).hexdigest(), digest)
            configurations = []
            for row in results:
                label = f"pair-{row['pair']}-memory-{'on' if row['memory_enabled'] else 'off'}"
                directory = path / label
                actions = [json.loads(line) for line in (directory / "actions.jsonl").read_text(
                    encoding="utf-8").splitlines()]
                self.assertEqual(len(actions), 50)
                self.assertEqual(len({item["event_id"] for item in actions}), 50)
                self.assertEqual(row["source_sha256"], digest)
                with closing(Store(directory / "world.sqlite3", create=False)) as store:
                    state = store.state(store.db)
                    self.assertEqual(state["config"]["cognitive"], {"memory": row["memory_enabled"]})
                    self.assertEqual(state["identity"]["name"], "Linden")
                    config = dict(state["config"])
                    config["cognitive"] = {}
                    configurations.append(config)
            self.assertTrue(all(config == configurations[0] for config in configurations))

    def test_partial_arm_keeps_trace_and_result_after_cycle_cutoff(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            source, digest = fixture(path, "journals")
            directory = path / "partial"
            with self.assertRaisesRegex(RuntimeError, "Stopped after 3 cycles"):
                arm(MockProvider(), source, digest, directory, False, time.time() + 60,
                    max_cycles=3)
            result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
            actions = [json.loads(line) for line in (directory / "actions.jsonl").read_text(
                encoding="utf-8").splitlines()]
            self.assertEqual(result["disposition"], "PARTIAL")
            self.assertEqual(result["accepted"], 3)
            self.assertEqual(len(actions), 3)
            self.assertEqual(len({item["event_id"] for item in actions}), 3)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
