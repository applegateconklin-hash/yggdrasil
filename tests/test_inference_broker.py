from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time
import unittest

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock, run_until_actions
from yggdrasil.inference_broker import InferenceBroker, Request
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world_manager import WorldManager, checked_path


class BrokerTests(unittest.TestCase):
    def test_resource_policy_changes_bounded_queue_at_runtime(self):
        limits={'inference_queue_limit':1,'aging_seconds':15}
        broker=InferenceBroker(policy_resolver=lambda:limits)
        broker.register_runtime('i','a','r1','x1');broker.register_runtime('i','b','r2','x2');broker.register_runtime('i','c','r3','x3')
        entered,release=threading.Event(),threading.Event()
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(broker.complete,'i','a','r1','x1',0,time.monotonic()+5,
                               lambda _: (entered.set(),release.wait(3),'active')[-1])
            self.assertTrue(entered.wait(2))
            request=Request('i','b','r2','x2',0,time.monotonic()+5,lambda _:'queued')
            broker.submit(request)
            with self.assertRaisesRegex(RuntimeError,'queue is full'):
                broker.submit(Request('i','c','r3','x3',0,time.monotonic()+5,lambda _:'overflow'))
            release.set();self.assertEqual(future.result(2),'active')
        self.assertEqual(broker.status()['queue_limit'],1)
        broker.close()

    def test_queue_saturation_is_bounded_and_aged_priority_is_fair(self):
        now = [100.0]
        broker = InferenceBroker(clock=lambda: now[0], aging_seconds=10, max_pending=2)
        broker.register_runtime("i", "a", "r1", "x1")
        broker.register_runtime("i", "b", "r2", "x2")
        broker.register_runtime("i", "c", "r3", "x3")
        broker.register_runtime("i", "d", "r4", "x4")
        high = Request("i", "a", "r1", "x1", 5, 1000, lambda _: "high", enqueued=100)
        aged = Request("i", "b", "r2", "x2", 0, 1000, lambda _: "aged", enqueued=40)
        entered, release = threading.Event(), threading.Event()
        order = []
        def blocking(_):
            entered.set()
            release.wait(2)
            order.append("active")
            return "first"
        second = Request("i", "b", "r2", "x2", 0, 1000,
                         lambda _: (order.append("aged"), "second")[1], enqueued=0)
        third = Request("i", "c", "r3", "x3", 5, 1000,
                        lambda _: (order.append("high-priority"), "third")[1], enqueued=100)
        with ThreadPoolExecutor(max_workers=2) as pool:
            future = pool.submit(broker.complete, "i", "a", "r1", "x1", 0, 1000, blocking)
            self.assertTrue(entered.wait(2))
            broker.submit(second)
            broker.submit(third)
            with self.assertRaisesRegex(RuntimeError, "queue is full"):
                broker.submit(Request("i", "d", "r4", "x4", 0, 1000, lambda _: "overflow"))
            release.set()
            self.assertEqual(future.result(2), "first")
        self.assertTrue(second.finished.wait(2))
        self.assertTrue(third.finished.wait(2))
        self.assertEqual(second.result, "second")
        self.assertEqual(third.result, "third")
        self.assertEqual(order, ["active", "aged", "high-priority"])
        self.assertEqual(broker.status()["queue_limit"], 2)
        broker.close()

    def test_three_isolated_worlds_complete_200_mock_decisions_with_serial_inference(self):
        with TemporaryDirectory() as folder:
            base = Path(folder) / "root.sqlite3"
            with closing(Store(base)) as store:
                source = store.world_id
                with store.transaction() as db:
                    state = store.state(db)
                    state["config"].update(paused=True, interval=2, retries=0)
                    store.save(db, state)
            manager = WorldManager(base, source)
            source_sim = manager.start(lambda store: Simulation(store, MockProvider(), LocalArchive(), held=True))
            broker = InferenceBroker()
            worlds, simulations, providers = [], {}, {}
            active = 0
            peak = 0
            counter_lock = threading.Lock()

            class TrackedProvider(MockProvider):
                def complete(self, *args):
                    nonlocal active, peak
                    with counter_lock:
                        active += 1
                        peak = max(peak, active)
                    try:
                        return super().complete(*args)
                    finally:
                        with counter_lock:
                            active -= 1

            try:
                for index in range(3):
                    item = manager.spawn({"confirm": True, "name": f"Concurrent fixture {index + 1}",
                                          "terrain": "custom", "seed": 5100 + index,
                                          "welcome_letter": False}, manager.selection())
                    with manager.update() as db:
                        manager.insert(db, item)
                    worlds.append(item.id)
                    provider = TrackedProvider([{
                        "choice": "awaken", "title": f"Resident {index + 1}",
                        "body": f"An isolated synthetic resident in fixture {index + 1}."
                    }])
                    providers[item.id] = provider
                    store = Store(checked_path(base, item), create=False, expected_world=item.id)
                    clock = VirtualClock(time.monotonic())
                    simulation = Simulation(store, provider, LocalArchive(), clock=clock,
                                            controlled=True, inference_broker=broker,
                                            installation_id="qualification-installation")
                    simulations[item.id] = simulation

                def qualify(world):
                    result = run_until_actions(simulations[world], target=200, allow_small=True,
                                               wall_limit=45, simulated_limit=100_000)
                    return result

                with ThreadPoolExecutor(max_workers=3) as pool:
                    results = list(pool.map(qualify, worlds))

                self.assertEqual([item["accepted"] for item in results], [200, 200, 200])
                self.assertEqual(peak, 1, "Inference callbacks overlapped despite serialized broker mode.")
                residents = [simulations[world].store.resident_id for world in worlds]
                self.assertEqual(len(set(residents)), 3)
                self.assertEqual(len(set(worlds)), 3)
                for world, result in zip(worlds, results):
                    sim = simulations[world]
                    self.assertEqual(result["accepted"], 200)
                    self.assertGreater(result["simulated_seconds"], 0)
                    with sim.store.lock:
                        identity = sim.store.state(sim.store.db)["identity"]
                        count = sim.store.db.execute(
                            "SELECT count(*) FROM events WHERE origin='inhabitant'").fetchone()[0]
                    self.assertIsNotNone(identity)
                    self.assertEqual(count, 200)
                self.assertEqual(broker.status()["registered_runtimes"], 3)
                for sim in simulations.values():
                    sim.stop()
                self.assertEqual(broker.status()["registered_runtimes"], 0)
                report = {"worlds": worlds, "accepted_per_world": [r["accepted"] for r in results],
                          "inference_overlap_peak": peak,
                          "simulated_seconds_per_world": [r["simulated_seconds"] for r in results],
                          "wall_seconds_per_world": [round(r["wall_seconds"], 3) for r in results],
                          "broker": broker.status()}
                self.assertTrue(report["broker"]["serialized"])
                evidence_root = os.environ.get("YGGDRASIL_04603_EVIDENCE")
                if evidence_root:
                    root = Path(evidence_root)
                    traces = {world: result["actions"] for world, result in zip(worlds, results)}
                    report["resident_ids"] = residents
                    report["trace_sha256"] = {world: hashlib.sha256(json.dumps(
                        traces[world], sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
                        for world in worlds}
                    (root / "concurrent-mock-actions.json").write_text(json.dumps(traces, ensure_ascii=False,
                        separators=(",", ":")) + "\n", encoding="utf-8")
                    (root / "concurrent-mock-report.json").write_text(json.dumps(report, indent=2) + "\n",
                        encoding="utf-8")
            finally:
                for sim in simulations.values():
                    if not sim.closed:
                        sim.stop()
                broker.close()
                source_sim.stop()
                manager.close()

    def test_broker_rejects_unregistered_and_stale_runtime_responses(self):
        broker = InferenceBroker()
        entered, release = threading.Event(), threading.Event()
        broker.register_runtime("install", "world", "resident", "runtime-1")
        with self.assertRaisesRegex(RuntimeError, "stale or unregistered"):
            broker.complete("install", "world", "resident", "runtime-old", 0,
                            time.monotonic() + 2, lambda cancelled: (entered.set(), release.wait(2), "old")[-1])

        def call():
            try:
                broker.complete("install", "world", "resident", "runtime-1", 0,
                                time.monotonic() + 3,
                                lambda cancelled: (entered.set(), release.wait(2), "old-response")[-1])
            except RuntimeError as exc:
                return str(exc)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(call)
            self.assertTrue(entered.wait(2))
            broker.retire_runtime("install", "world", "resident", "runtime-1")
            broker.register_runtime("install", "world", "resident", "runtime-2")
            release.set()
            self.assertIn("stale runtime", future.result(3))
        self.assertEqual(broker.status()["completed"], 0)
        self.assertEqual(broker.status()["registered_runtimes"], 1)
        broker.close()


if __name__ == "__main__":
    unittest.main()
