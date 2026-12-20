"""Three-process, 400-action disposable scheduling and recovery qualification."""
import argparse
import csv
import hashlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from yggdrasil.inference_broker import InferenceBroker
from yggdrasil.knowledge import LocalArchive
from yggdrasil.process_world_workers import ProcessWorldWorkers
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world_manager import WorldManager, checked_path


class CountingMockProvider:
    """Deterministic local fixture provider called only by the host broker."""
    def __init__(self, world, counters): self.world, self.counters = world, counters
    def complete(self, system, observation, schema, config):
        with self.counters["lock"]:
            self.counters["active"] += 1
            self.counters["peak"] = max(self.counters["peak"], self.counters["active"])
            self.counters["calls"][self.world] += 1
        try: return {"choice": "idle"}, {"eval_count": 1}
        finally:
            with self.counters["lock"]: self.counters["active"] -= 1
    def status(self): return {"reachable": True, "models": ["mock:fixture"]}
    def cancel(self): pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--target", type=int, default=400)
    args = parser.parse_args()
    if args.target < 400 or args.target > 1200:
        raise SystemExit("Qualification target must be 400 through 1,200 accepted actions.")
    args.output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="ygg-04603-process-qualification-") as folder:
        root = Path(folder)
        base = root / "root.sqlite3"
        with closing(Store(base)) as store:
            source = store.world_id
            with store.transaction() as db:
                state = store.state(db)
                state["config"].update(paused=True, retries=0, interval=2, model="mock:fixture")
                store.save(db, state)
        broker = InferenceBroker(max_pending=64)
        manager = WorldManager(base, source)
        primary = manager.start(lambda store: Simulation(store, CountingMockProvider(source,
            {"lock": threading.RLock(), "active": 0, "peak": 0, "calls": {source: 0}}),
            LocalArchive(), held=True, inference_broker=broker, installation_id="process-qualification"))
        worlds = []
        try:
            counter = {"lock": threading.RLock(), "active": 0, "peak": 0, "calls": {}}
            each, remainder = divmod(args.target, 3)
            targets = [each + (1 if index < remainder else 0) for index in range(3)]
            for index, seed in enumerate((70201, 70201, 70201), start=1):
                item = manager.spawn({"confirm": True, "name": f"Process Fixture {index}",
                    "terrain": "custom", "seed": seed, "welcome_letter": False}, manager.selection())
                with manager.update() as db: manager.insert(db, item)
                path = checked_path(base, item)
                with closing(Store(path, create=False, expected_world=item.id)) as store, store.transaction() as db:
                    state = store.state(db)
                    state["config"].update(paused=False, retries=0, interval=2, model="mock:fixture")
                    state["identity"] = {"id": store.resident_id, "name": f"Fixture Resident {index}",
                        "description": "A synthetic process scheduling fixture.",
                        **{key: [] for key in ("interest", "preference", "goal", "project", "relationship")}}
                    store.save(db, state)
                counter["calls"][item.id] = 0
                worlds.append(item.id)
            workers = ProcessWorldWorkers(base, "process-qualification", broker=broker,
                provider_factory=lambda world: CountingMockProvider(world, counter),
                worker_options={"controlled": True})
            started = []
            try:
                for world in worlds: started.append(workers.start(world))
                initial_pids = {item["world"]: item["pid"] for item in started}
                initial_processes = {item["world"]: {"pid": item["pid"],
                    "created_at": item["process_created_at"], "source_identity": item["source_identity"],
                    "rss_bytes": item["resources"]["rss_bytes"], "cpu_percent": item["resources"]["cpu_percent"]}
                    for item in started}
                if len({item["pid"] for item in started}) != 3:
                    raise RuntimeError("Three worlds did not receive distinct operating-system worker PIDs.")
                if len({item["runtime"] for item in started}) != 3:
                    raise RuntimeError("World runtime incarnations were not unique.")
                if len({item["resident"]["id"] for item in started}) != 3:
                    raise RuntimeError("Resident identities were not isolated across worlds.")
                action_rows = {world: [] for world in worlds}
                queue_samples = {"max_queued": 0, "max_oldest_wait_seconds": 0.0}
                sampling_stop = threading.Event()
                def sample_queue():
                    while not sampling_stop.wait(.01):
                        status = broker.status()
                        queue_samples["max_queued"] = max(queue_samples["max_queued"], status["queued"])
                        queue_samples["max_oldest_wait_seconds"] = max(
                            queue_samples["max_oldest_wait_seconds"], status["oldest_wait_seconds"])
                sampler = threading.Thread(target=sample_queue, daemon=True, name="process-queue-qualification-sampler")
                sampler.start()
                def run_world(world, target):
                    proxy = workers.simulation(world)
                    for index in range(target):
                        result = proxy.call("controlled-decision", timeout=30)
                        action_rows[world].append({"sequence": index + 1, **result})
                    return world, len(action_rows[world])
                begun = time.monotonic()
                try:
                    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="process-qualification") as pool:
                        futures = [pool.submit(run_world, world, target) for world, target in zip(worlds, targets)]
                        for future in as_completed(futures, timeout=180):
                            future.result()
                finally:
                    sampling_stop.set(); sampler.join(timeout=2)
                wall = time.monotonic() - begun
                for world in worlds: workers.operate(world, "stop")
                results = {}
                for world in worlds:
                    with closing(Store(checked_path(base, manager.find(world)), create=False,
                                       expected_world=world)) as store:
                        with store.lock:
                            accepted = store.db.execute("SELECT count(*) FROM decisions").fetchone()[0]
                            events = store.db.execute("SELECT count(*) FROM events WHERE origin='inhabitant'").fetchone()[0]
                            tick = store.state(store.db)["tick"]
                            identity = store.state(store.db)["identity"]
                    if accepted < len(action_rows[world]) or events != len(action_rows[world]):
                        raise RuntimeError(f"Accepted action accounting mismatch for {world}.")
                    results[world] = {"target": targets[worlds.index(world)], "accepted": len(action_rows[world]),
                        "decision_rows": accepted, "resident_events": events, "world_tick": tick,
                        "resident": identity["name"], "worker_pid": initial_pids[world],
                        "action_sha256": hashlib.sha256(json.dumps(action_rows[world], sort_keys=True,
                            separators=(",", ":")).encode()).hexdigest()}
                with (args.output / "process-actions.jsonl").open("w", encoding="utf-8", newline="") as stream:
                    for world in worlds:
                        for row in action_rows[world]:
                            stream.write(json.dumps({"world": world, **row}, ensure_ascii=False, sort_keys=True) + "\n")
                with (args.output / "process-actions.csv").open("w", encoding="utf-8-sig", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=("world", "sequence", "id", "utc", "tick", "kind", "summary"))
                    writer.writeheader()
                    for world in worlds:
                        for row in action_rows[world]:
                            writer.writerow({"world": world, **{key: row.get(key) for key in writer.fieldnames if key != "world"}})
                # Verify that a dead worker is detected and an explicit restart
                # reopens the same persistent world with a new runtime identity.
                damaged = worlds[0]
                before_crash = workers.start(damaged)
                old_runtime = before_crash["runtime"]
                process = workers.workers[damaged][1]
                proxy = workers.simulation(damaged)
                failure = []
                thread = threading.Thread(target=lambda: _capture_crash(proxy, failure), daemon=True)
                thread.start(); process.join(timeout=5); thread.join(timeout=2)
                if process.is_alive() or not failure:
                    raise RuntimeError("Injected disposable worker crash did not terminate and report through its isolated channel.")
                failed = workers._record(damaged)
                if failed["state"] != "failure": raise RuntimeError("Worker crash was not surfaced as failure.")
                recovered = workers.operate(damaged, "restart")
                if recovered["state"] != "running" or recovered["runtime"] == old_runtime:
                    raise RuntimeError("Explicit worker restart did not create a fresh runtime incarnation.")
                workers.operate(damaged, "stop")
                with closing(Store(checked_path(base, manager.find(damaged)), create=False,
                                   expected_world=damaged)) as store:
                    if store.state(store.db)["identity"]["name"] != results[damaged]["resident"]:
                        raise RuntimeError("Worker recovery changed the persistent resident identity.")
                report = {"result": "PASS", "execution": "three spawned OS world workers",
                    "fixture": "three isolated temporary SQLite worlds, same terrain seed and fresh resident setup",
                    "accepted_target": args.target, "accepted_total": sum(v["accepted"] for v in results.values()),
                    "wall_seconds": round(wall, 3), "simulated_world_seconds":
                        {world: results[world]["world_tick"] for world in worlds},
                    "worlds": results, "provider_calls": counter["calls"],
                    "worker_processes": initial_processes,
                    "host_broker_max_parallel_provider_calls": counter["peak"],
                    "queue_samples": queue_samples,
                    "broker": broker.status(), "failure_recovery": "unexpected process exit detected; explicit restart reused database and preserved resident identity",
                    "inference": "synthetic deterministic mock only; no Ollama, GPU, production service, or owner data",
                    "action_traces": {"jsonl": "process-actions.jsonl", "csv": "process-actions.csv"}}
                (args.output / "process-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            finally:
                workers.close()
        finally:
            primary.stop(); manager.close(); broker.close()
    files = []
    for path in sorted(args.output.iterdir()):
        if path.is_file():
            data = path.read_bytes()
            files.append({"path": path.name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    (args.output / "manifest.json").write_text(json.dumps({"files": files}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"report": str(args.output / "process-report.json"), "manifest_entries": len(files)}))


def _capture_crash(proxy, errors):
    try: proxy.call("crash")
    except RuntimeError as exc: errors.append(str(exc))


if __name__ == "__main__": main()
