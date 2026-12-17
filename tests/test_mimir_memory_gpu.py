"""CPU-only safeguards for the disposable memory comparison launcher."""

import hashlib
import io
import json
import shutil
import subprocess
import sys
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import threading
import unittest
from unittest.mock import patch

from tests.support import MockProvider, stalled_ollama
from tools.mimir_accelerated import VirtualClock
from tools.mimir_cpu_opportunity import fixture
from tools.mimir_memory_gpu import (AbsoluteDeadline, GuardedOllama, RESTORE_MARGIN_SECONDS, arm,
                                    bounded_request_timeout, dry_run_pairs, forecast_arm_seconds,
                                    forecast_pair_seconds, pair_order, require_probe_margin,
                                    validate_hour_cutoff)
from yggdrasil.inference import InferenceError, Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class MemoryHarnessTests(unittest.TestCase):
    @staticmethod
    def controlled_case(root, provider, guard, store_type=Store):
        source, _ = fixture(root, "journals")
        clone = root / "controlled.sqlite3"
        shutil.copy2(source, clone)
        store = store_type(clone, create=False)
        before = store.db.execute("SELECT max(id) FROM events").fetchone()[0]
        sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(),
                         controlled=True, decision_guard=guard)
        return store, sim, before

    def test_controlled_guard_accepts_before_cutoff_and_rejects_late_response(self):
        with TemporaryDirectory() as root:
            with AbsoluteDeadline(time.time() + 2) as guard:
                store, sim, before = self.controlled_case(Path(root), MockProvider(), guard)
                try:
                    sim.advance_to_ready()
                    sim.controlled_decision()
                    self.assertEqual(store.db.execute(
                        "SELECT count(*) FROM events WHERE origin='inhabitant' AND id>?",
                        (before,)).fetchone()[0], 1)
                    self.assertEqual(len(guard.commit_observations), 1)
                    self.assertFalse(guard.commit_observations[0]["late"])
                finally:
                    sim.stop()
                    store.close()

        class LateProvider(MockProvider):
            def complete(self, *args):
                time.sleep(.12)
                self.returned_at = time.monotonic()
                return super().complete(*args)

        with TemporaryDirectory() as root:
            provider = LateProvider()
            with AbsoluteDeadline(time.time() + .04) as guard:
                store, sim, before = self.controlled_case(Path(root), provider, guard)
                try:
                    sim.advance_to_ready()
                    with self.assertRaises(TimeoutError):
                        sim.controlled_decision()
                    self.assertGreaterEqual(provider.returned_at, guard.deadline)
                    self.assertEqual(store.db.execute(
                        "SELECT count(*) FROM events WHERE origin='inhabitant' AND id>?",
                        (before,)).fetchone()[0], 0)
                finally:
                    sim.stop()
                    store.close()

    def test_delay_after_valid_answer_rolls_back_before_commit(self):
        class TimedProvider(MockProvider):
            def complete(self, *args):
                result = super().complete(*args)
                self.returned_at = time.monotonic()
                return result

        with TemporaryDirectory() as root:
            provider = TimedProvider()
            with AbsoluteDeadline(time.time() + .15) as guard:
                store, sim, before = self.controlled_case(Path(root), provider, guard)
                original = sim.actions.execute
                reached_action = []

                def delayed(*args):
                    reached_action.append(True)
                    result = original(*args)
                    time.sleep(.22)
                    return result

                sim.actions.execute = delayed
                try:
                    sim.advance_to_ready()
                    with self.assertRaises(TimeoutError):
                        sim.controlled_decision()
                    self.assertTrue(reached_action)
                    self.assertLess(provider.returned_at, guard.deadline)
                    self.assertEqual(store.db.execute(
                        "SELECT count(*) FROM events WHERE origin='inhabitant' AND id>?",
                        (before,)).fetchone()[0], 0)
                finally:
                    sim.stop()
                    store.close()

    def test_trace_delay_recovers_pre_cutoff_commit_once(self):
        class TraceDelay(AbsoluteDeadline):
            def committed(self, event_id):
                super().committed(event_id)
                time.sleep(.6)
                raise TimeoutError("Trace emission delayed after a valid commit")

        with TemporaryDirectory() as root:
            path = Path(root)
            source, digest = fixture(path, "journals")
            directory = path / "trace-delay"
            with TraceDelay(time.time() + .4) as guard:
                with self.assertRaisesRegex(TimeoutError, "Trace emission delayed"):
                    arm(MockProvider(), source, digest, directory, False,
                        time.time() + 10, commit_guard=guard)
            result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
            trace = [json.loads(line) for line in (directory / "actions.jsonl").read_text(
                encoding="utf-8").splitlines()]
            self.assertEqual(result["disposition"], "PARTIAL")
            self.assertEqual(result["accepted"], 1)
            self.assertEqual(result["recovered_trace_actions"], 1)
            self.assertTrue(result["accounting_match"])
            self.assertEqual(len(trace), 1)
            self.assertTrue(trace[0]["recovered_after_cutoff"])
            self.assertEqual(result["commit_observations"][0]["event_id"], trace[0]["event_id"])
            self.assertFalse(result["commit_observations"][0]["late"])

    def test_commit_crossing_cutoff_is_observed_and_fails_closed(self):
        class SlowCommitStore(Store):
            slow_next = False

            @contextmanager
            def transaction(self):
                with super().transaction() as db:
                    yield db
                    if self.slow_next:
                        self.slow_next = False
                        time.sleep(.3)

        with TemporaryDirectory() as root:
            with AbsoluteDeadline(time.time() + .18) as guard:
                store, sim, before = self.controlled_case(Path(root), MockProvider(), guard,
                                                          SlowCommitStore)
                original = sim.actions.execute

                def delay_commit(*args):
                    result = original(*args)
                    store.slow_next = True
                    return result

                sim.actions.execute = delay_commit
                try:
                    sim.advance_to_ready()
                    with self.assertRaisesRegex(TimeoutError, "committed after"):
                        sim.controlled_decision()
                    rows = store.db.execute(
                        "SELECT id FROM events WHERE origin='inhabitant' AND id>?", (before,)).fetchall()
                    self.assertEqual(len(rows), 1)
                    self.assertEqual(guard.late_commit_events, [rows[0][0]])
                    self.assertTrue(guard.commit_observations[0]["late"])
                finally:
                    sim.stop()
                    store.close()

    def test_arm_marks_post_commit_boundary_violation_blocked(self):
        class LateObservation(AbsoluteDeadline):
            def committed(self, event_id):
                time.sleep(.4)
                super().committed(event_id)

        with TemporaryDirectory() as root:
            path = Path(root)
            source, digest = fixture(path, "journals")
            directory = path / "late-boundary"
            with LateObservation(time.time() + .2) as guard:
                with self.assertRaisesRegex(RuntimeError, "late commit was observed"):
                    arm(MockProvider(), source, digest, directory, False,
                        time.time() + 10, commit_guard=guard)
            result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(result["disposition"], "BLOCKED")
            self.assertEqual(result["accepted"], 1)
            self.assertEqual(result["recovered_trace_actions"], 1)
            self.assertEqual(len(result["late_commit_events"]), 1)
            self.assertTrue(result["accounting_match"])
            self.assertLess(result["admission_seconds_from_cutoff"][0], 0)
            self.assertGreaterEqual(result["commit_observations"][0]["seconds_from_cutoff"], 0)

    def test_guarded_complete_rejects_answer_finishing_after_absolute_cutoff(self):
        provider = GuardedOllama(1, io.StringIO(), time.time() + .03, None)

        def late_answer(*_):
            time.sleep(.06)
            return {"choice": "idle"}, {}

        with patch.object(Ollama, "complete", side_effect=late_answer):
            with self.assertRaisesRegex(TimeoutError, "before committing an action"):
                provider.complete("system", "observation", {}, {"model": "qwen3.8:27b"})

    def test_only_explicit_current_clock_hour_and_pair_order_are_accepted(self):
        now = datetime(2026, 12, 17, 18, 20, tzinfo=timezone.utc).timestamp()
        self.assertEqual(validate_hour_cutoff("2026-12-17T19:00:00+00:00", now),
                         datetime(2026, 12, 17, 19, tzinfo=timezone.utc).timestamp())
        for value in ("2026-12-17T18:45:00+00:00", "2026-12-17T20:00:00+00:00",
                      "2026-12-17T19:00:00", "2026-12-17T19:00:00-08:00"):
            with self.assertRaises(ValueError):
                validate_hour_cutoff(value, now)
        self.assertEqual(pair_order("off-on"), (False, True))
        self.assertEqual(pair_order("on-off"), (True, False))
        with self.assertRaises(ValueError):
            pair_order("off-on-off")
        require_probe_margin(1000, now=820)
        with self.assertRaises(TimeoutError):
            require_probe_margin(1000, now=821)

    def test_selected_pair_order_is_used_by_disposable_driver(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            source, digest = fixture(path, "journals")
            results = dry_run_pairs(path, source, digest, MockProvider, orders=("on-off",))
            self.assertEqual([row["memory_enabled"] for row in results], [True, False])
            self.assertEqual([row["pair_order"] for row in results], ["on-off", "on-off"])
            self.assertEqual([row["accepted"] for row in results], [50, 50])
            self.assertTrue(all(row["accounting_match"] for row in results))

    def test_absolute_supervisor_interrupts_inflight_loopback_before_socket_timeout(self):
        class FreePrimary:
            def request(self, path, timeout):
                return {"models": []}

        with stalled_ollama() as server:
            wire = io.StringIO()
            provider = GuardedOllama(server.server_address[1], wire, time.time() + 30,
                                     FreePrimary())
            payload = {"model": "qwen3.8:27b", "think": False,
                       "options": {"num_ctx": 4096, "num_predict": 640, "temperature": .65}}
            started = time.monotonic()
            with AbsoluteDeadline(time.time() + .4) as deadline:
                deadline.add(provider)
                with self.assertRaises(InferenceError):
                    provider.request("/api/chat", payload, timeout=20, inference=True)
                self.assertTrue(deadline.cancelled.is_set())
            self.assertLess(time.monotonic() - started, 3)
            self.assertTrue(server.body_started.is_set())

    def test_supervisor_stops_only_owned_child(self):
        command = [sys.executable, "-c", "import time;time.sleep(30)"]
        owned = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        unrelated = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            with AbsoluteDeadline(time.time() + .2, owned_process=owned) as deadline:
                self.assertTrue(deadline.cancelled.wait(2))
            owned.wait(timeout=3)
            self.assertIsNotNone(owned.poll())
            self.assertIsNone(unrelated.poll())
        finally:
            for process in (owned, unrelated):
                if process.poll() is None:
                    process.terminate()
                process.wait(timeout=3)

    def test_cutoff_preserves_committed_partial_trace_without_late_action(self):
        class SlowAfterOne(MockProvider):
            def __init__(self):
                super().__init__()
                self.release = threading.Event()

            def complete(self, system, observation, schema, config):
                if self.calls:
                    self.release.wait(3)
                    raise TimeoutError("Owned qualification cancelled")
                return super().complete(system, observation, schema, config)

            def cancel(self):
                self.release.set()

        with TemporaryDirectory() as root:
            path = Path(root)
            source, digest = fixture(path, "journals")
            with closing(Store(source, create=False)) as initial:
                before = initial.db.execute("SELECT max(id) FROM events").fetchone()[0]
            provider = SlowAfterOne()
            directory = path / "partial-deadline"
            with AbsoluteDeadline(time.time() + .3) as deadline:
                deadline.add(provider)
                with self.assertRaises(TimeoutError):
                    arm(provider, source, digest, directory, False, time.time() + 30)
                self.assertTrue(deadline.cancelled.is_set())
            result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
            trace = (directory / "actions.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(result["accepted"], 1)
            self.assertEqual(len(trace), 1)
            self.assertEqual(result["committed_actions"], result["trace_actions"])
            self.assertTrue(result["accounting_match"])
            with closing(Store(directory / "world.sqlite3", create=False)) as store:
                rows = store.db.execute(
                    "SELECT id,json_extract(details,'$.decision') FROM events "
                    "WHERE origin='inhabitant' AND id > ?", (before,)).fetchall()
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0][0], json.loads(trace[0])["event_id"])
                self.assertEqual(rows[0][1], json.loads(trace[0])["details"]["decision"])
                time.sleep(.05)
                self.assertEqual(store.db.execute(
                    "SELECT count(*) FROM events WHERE origin='inhabitant' AND id > ?",
                    (before,)).fetchone()[0], 1)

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
