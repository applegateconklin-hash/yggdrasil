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
from types import SimpleNamespace
from unittest.mock import patch

import tools.mimir_memory_gpu as gpu
from tests.support import MockProvider, stalled_ollama
from tools.mimir_accelerated import VirtualClock
from tools.mimir_cpu_opportunity import fixture
from tools.mimir_memory_gpu import (AbsoluteDeadline, GuardedOllama, RESTORE_MARGIN_SECONDS, arm,
                                    bounded_request_timeout, dry_run_pairs, forecast_arm_seconds,
                                    forecast_pair_seconds, pair_order, require_probe_margin,
                                    reconcile_action_trace,
                                    sealed_journals_fixture, seal_blind_review,
                                    seal_wire_review,
                                    validate_hour_cutoff)
from yggdrasil.inference import InferenceError, Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class MemoryHarnessTests(unittest.TestCase):
    def test_launcher_preflight_and_shared_deadline_attribute_exact_arm_receipts(self):
        """Exercise main(), not just arm(), without a socket or owned model child."""
        class FakeService:
            pid = 12345
            returncode = None

            def poll(self):
                return self.returncode

            def wait(self, timeout):
                self.returncode = 0
                return 0

        class FakeJob:
            def __init__(self, **_):
                self.service = FakeService()

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.service.returncode = 0

        class FakeClient:
            port = 1

            def request(self, path, timeout=3):
                if path == "/api/ps":
                    return {"models": [{"size": 20, "size_vram": 20, "context_length": 4096}]}
                raise AssertionError(path)

        @contextmanager
        def fake_isolated(job, *_args, **_kwargs):
            yield FakeClient(), job.service, "test-version"

        def no_socket(_client, path, payload=None, timeout=3, inference=False):
            if path == "/api/ps":
                return {"models": []}
            if path == "/api/tags":
                return {"models": [{"name": gpu.MODEL}]}
            if path == "/api/show":
                return {"model_info": {"fixture": True},
                        "modelfile": "FROM C:/synthetic/blobs/sha256-" + "a" * 64,
                        "thinking": {"values": [False]}}
            if path == "/api/chat":
                return {"done": True, "message": {"content": '{"choice":"idle"}'}}
            raise AssertionError(path)

        def fake_git(args, **_kwargs):
            return SimpleNamespace(stdout="" if args[1] == "status" else "a" * 40)

        with TemporaryDirectory() as root:
            output = Path(root) / "combined"
            patches = (
                patch.object(gpu, "validate_hour_cutoff", return_value=time.time() + 1800),
                patch.object(gpu, "QualificationJob", FakeJob),
                patch.object(gpu, "isolated_ollama", fake_isolated),
                patch.object(gpu, "tag_digest", return_value=gpu.EXPECTED_DIGEST),
                patch.object(gpu, "port", return_value=1),
                patch.object(gpu.subprocess, "run", side_effect=fake_git),
                patch.object(Ollama, "request", new=no_socket),
                patch.object(sys, "argv", ["mimir_memory_gpu", str(output),
                                                "--cutoff-utc", "2026-12-18T00:00:00+00:00"]),
            )
            from contextlib import ExitStack
            with ExitStack() as stack:
                for item in patches:
                    stack.enter_context(item)
                gpu.main()
            status = json.loads((output / "status.json").read_text(encoding="utf-8"))
            self.assertEqual(status["disposition"], "COMPLETE")
            self.assertEqual(status["profile_receipt"]["owned_ollama_pid"], 12345)
            self.assertEqual(status["profile_receipt"]["digest"], gpu.EXPECTED_DIGEST)
            self.assertEqual(status["release_receipt"]["exit_code"], 0)
            self.assertGreater(status["release_receipt"]["seconds_before_resource_boundary"], 0)
            self.assertEqual([arm["accepted"] for arm in status["arms"]], [200, 200])
            for label, arm_result in zip(("memory-off", "memory-on"), status["arms"]):
                traced = [json.loads(line) for line in (output / label / "actions.jsonl").read_text(
                    encoding="utf-8").splitlines()]
                pairs = {(row["event_id"], row["details"]["decision"]) for row in traced}
                observed = {(row["event_id"], row["decision_id"])
                            for row in arm_result["commit_observations"]}
                self.assertEqual(len(arm_result["commit_observations"]), 200)
                self.assertEqual(observed, pairs)
                self.assertEqual(arm_result["late_commit_events"], [])

    def test_foreign_late_receipt_with_recycled_event_id_is_excluded(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            source, digest = fixture(path, "journals")
            with closing(Store(source, create=False)) as store:
                next_event = store.db.execute("SELECT max(id) + 1 FROM events").fetchone()[0]
            with AbsoluteDeadline(time.time() + 60) as guard:
                guard.late_commit_pairs.append((next_event, "another-arm-decision"))
                guard.late_commit_events.append(next_event)
                guard.commit_observations.append({"event_id": next_event,
                                                  "decision_id": "another-arm-decision",
                                                  "seconds_from_cutoff": 0.1, "late": True})
                result = arm(MockProvider(), source, digest, path / "current", False,
                             time.time() + 60, target=50, commit_guard=guard)
            self.assertEqual(result["accepted"], 50)
            self.assertEqual(len(result["commit_observations"]), 50)
            self.assertEqual(result["late_commit_events"], [])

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
            with AbsoluteDeadline(time.time() + 1.5) as guard:
                store, sim, before = self.controlled_case(Path(root), provider, guard)
                original = sim.actions.execute
                reached_action = []

                def delayed(*args):
                    reached_action.append(True)
                    result = original(*args)
                    time.sleep(1.7)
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
            def committed(self, event_id, decision_id=None):
                super().committed(event_id, decision_id)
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
            self.assertEqual(result["disposition"], "BLOCKED")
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
                        time.sleep(1.2)

        with TemporaryDirectory() as root:
            # The setup and first action need room to begin before the cutoff;
            # only the deliberately delayed commit should cross it.
            with AbsoluteDeadline(time.time() + 1.0) as guard:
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
            def committed(self, event_id, decision_id=None):
                time.sleep(.4)
                super().committed(event_id, decision_id)

        with TemporaryDirectory() as root:
            path = Path(root)
            source, digest = fixture(path, "journals")
            directory = path / "late-boundary"
            with LateObservation(time.time() + .2) as guard:
                with self.assertRaisesRegex(RuntimeError, "Unqualified"):
                    arm(MockProvider(), source, digest, directory, False,
                        time.time() + 10, commit_guard=guard)
            result = json.loads((directory / "result.json").read_text(encoding="utf-8"))
            self.assertEqual(result["disposition"], "BLOCKED")
            self.assertEqual(result["accepted"], 0)
            self.assertEqual(result["committed_actions"], 1)
            self.assertEqual(result["unqualified_durable_actions"], 1)
            self.assertEqual(result["recovered_trace_actions"], 1)
            self.assertEqual(len(result["late_commit_events"]), 1)
            self.assertTrue(result["accounting_match"])
            self.assertLess(result["admissions"][0]["seconds_from_cutoff"], 0)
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
            provider = GuardedOllama(server.server_address[1], wire, time.time() + 30,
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

    def test_two_hundred_action_pair_has_exact_qualified_counts_and_blind_packet(self):
        class FreePrimary:
            def request(self, path, timeout):
                return {"models": []}

        def no_socket(_client, path, payload=None, timeout=3, inference=False):
            if path == "/api/tags":
                return {"models": [{"name": "qwen3.8:27b"}]}
            if path == "/api/show":
                return {"model_info": {"fixture": True},
                        "modelfile": "FROM C:/synthetic/blobs/sha256-" + "a" * 64,
                        "thinking": {"values": [False]}}
            if path == "/api/chat":
                return {"done": True, "message": {"content": '{"choice":"idle"}'}}
            raise AssertionError("No socket operation is permitted in this fixture.")

        with TemporaryDirectory() as root:
            path = Path(root)
            source, digest = sealed_journals_fixture(path)
            original = source.read_bytes()
            results = []
            with patch.object(Ollama, "request", new=no_socket):
                for enabled in (False, True):
                    label = "memory-on" if enabled else "memory-off"
                    with (path / f"{label}-wire-audit.jsonl").open("w", encoding="utf-8") as audit_wire, \
                            (path / "requests.jsonl").open("a", encoding="utf-8") as full_wire:
                        provider = GuardedOllama(1, full_wire, time.time() + 240,
                                                 FreePrimary(), audit_wire=audit_wire,
                                                 arm_name=label, fixture_hash=digest)
                        result = arm(provider, source, digest, path / label, enabled,
                                     time.time() + 240, target=200)
                    self.assertEqual(result["disposition"], "COMPLETE")
                    self.assertEqual((result["accepted"], result["qualified_actions"],
                                      result["committed_actions"], result["trace_actions"]),
                                     (200, 200, 200, 200))
                    self.assertEqual(result["unqualified_durable_actions"], 0)
                    self.assertEqual(result["start_clone_sha256"], digest)
                    self.assertEqual(provider.request_count, 200)
                    results.append(result)
            self.assertEqual(source.read_bytes(), original)
            wire = seal_wire_review(path, source, digest)
            self.assertEqual([arm["requests"] for arm in wire["arms"]], [200, 200])
            packet = seal_blind_review(path, source, digest, results)
            self.assertTrue(Path(packet["output"], "reviewer.json").is_file())
            self.assertTrue(Path(packet["output"], "private-map.json").is_file())

    def test_trace_identity_refuses_missing_duplicate_reordered_and_foreign_pairs(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            source, digest = sealed_journals_fixture(path)
            directory = path / "identity"
            result = arm(MockProvider(), source, digest, directory, False,
                         time.time() + 60, target=50)
            trace = directory / "actions.jsonl"
            original = trace.read_text(encoding="utf-8")
            lines = original.splitlines()
            cases = {
                "missing-middle": lines[:1] + lines[2:],
                "duplicate": lines[:2] + lines[1:2] + lines[2:],
                "reordered": [lines[1], lines[0], *lines[2:]],
                "foreign-event": [json.dumps({**json.loads(lines[0]), "event_id": 999999}),
                                  *lines[1:]],
                "foreign-decision": [json.dumps({**json.loads(lines[0]),
                                                  "details": {**json.loads(lines[0])["details"],
                                                              "decision": "foreign"}}), *lines[1:]],
            }
            for name, altered in cases.items():
                with self.subTest(name=name):
                    trace.write_text("\n".join(altered) + "\n", encoding="utf-8")
                    before = trace.read_bytes()
                    actual, recorded, recovered = reconcile_action_trace(
                        directory / "world.sqlite3", trace, result["after_event"])
                    self.assertNotEqual(actual, recorded)
                    self.assertEqual(recovered, 0)
                    self.assertEqual(trace.read_bytes(), before)
            trace.write_text(original, encoding="utf-8")

    def test_two_hundred_real_mock_journal_versions_reach_blind_packet(self):
        with TemporaryDirectory() as root:
            path = Path(root)
            source, digest = sealed_journals_fixture(path)
            results = []
            for enabled in (False, True):
                outputs = [{"choice": "reflect", "title": f"Note {index}",
                            "body": f"I recorded observation {index} in this synthetic world."}
                           for index in range(200)]
                label = "memory-on" if enabled else "memory-off"
                results.append(arm(MockProvider(outputs), source, digest, path / label,
                                   enabled, time.time() + 240, target=200))
            packet = seal_blind_review(path, source, digest, results)
            self.assertEqual(packet["journals"], 400)
            private = json.loads(Path(packet["output"], "private-map.json").read_text(
                encoding="utf-8"))
            self.assertEqual([len(side["entries"]) for side in private["arms"]], [200, 200])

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
            self.assertEqual(result["disposition"], "BLOCKED")
            self.assertEqual(result["accepted"], 3)
            self.assertEqual(len(actions), 3)
            self.assertEqual(len({item["event_id"] for item in actions}), 3)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)


if __name__ == "__main__":
    unittest.main()
