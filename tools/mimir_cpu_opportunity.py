"""Guarded, disposable CPU-only opportunity-projection comparison."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time

import psutil

from tools.mimir_accelerated import VirtualClock, run_until_actions
from tools.mimir_baseline import measure
from tools.mimir_gpu import tag_digest
from tools.mimir_qualify import setup_fixture, wire_response
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.release_switch_qualify import port
from yggdrasil.inference import Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


MODEL = "qwen3.8:27b"
THREADS = 8
FIRST = (False, True, True, False)
SECOND = (True, False, False, True)


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def seal(root):
    files = sorted(file for file in root.rglob("*") if file.is_file() and file.name != "sha256.json")
    write_json(root / "sha256.json", {str(file.relative_to(root)).replace("\\", "/"): digest(file)
                                      for file in files})


def fixture(root, scenario):
    path = root / f"{scenario}-sealed.sqlite3"
    setup_fixture(path, scenario)
    with closing(Store(path, create=False)) as store, store.transaction() as db:
        state = store.state(db)
        state["config"]["paused"] = False
        store.save(db, state)
    return path, digest(path)


class CapturedOllama(Ollama):
    def __init__(self, listen_port, wire, deadline, *, threads=THREADS):
        super().__init__(listen_port, cpu_threads=threads)
        self.wire = wire
        self.deadline = deadline
        self.latencies = []
        self.high_cpu = 0

    def request(self, path, payload=None, timeout=3, inference=False):
        if path != "/api/chat":
            return super().request(path, payload, timeout, inference)
        if time.time() + min(timeout, 240) + 900 >= self.deadline:
            raise RuntimeError("Remaining qualification window is shorter than one bounded inference request.")
        expected = {"num_ctx": 4096, "num_predict": 640, "temperature": 0.65,
                    "num_gpu": 0, "num_thread": self.cpu_threads}
        if (payload.get("model") != MODEL or payload.get("think") is not False
                or payload.get("options") != expected):
            raise RuntimeError("An actual model request drifted from the matched CPU inference settings.")
        cpu = psutil.cpu_percent(interval=.2)
        available = psutil.virtual_memory().available
        self.high_cpu = self.high_cpu + 1 if cpu > 85 else 0
        if self.high_cpu >= 2 or available < 24 * 1024**3:
            raise RuntimeError("CPU contention or free-memory floor stopped the comparison.")
        began = time.perf_counter()
        record = {"utc": stamp(), "input": payload, "host_cpu_percent": cpu,
                  "free_memory_bytes": available}
        try:
            reply = super().request(path, payload, timeout, inference)
            record["output"] = wire_response(reply, payload.get("format", {}))
            return reply
        except BaseException as exc:
            record["failure"] = type(exc).__name__
            raise
        finally:
            elapsed = time.perf_counter() - began
            self.latencies.append(elapsed)
            record["elapsed_seconds"] = round(elapsed, 3)
            self.wire.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            self.wire.flush()


def sample(provider, source, directory, count=3):
    directory.mkdir()
    clone = directory / "world.sqlite3"
    shutil.copy2(source, clone)
    with closing(Store(clone, create=False)) as store:
        sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(),
                         controlled=True, opportunities_enabled=False)
        try:
            for _ in range(count):
                sim.advance_to_ready()
                sim.controlled_decision()
            with store.lock:
                accepted = store.db.execute("SELECT count(*) FROM events WHERE origin='inhabitant' AND "
                                            "id>(SELECT max(id) FROM events WHERE origin='system' AND kind='start')").fetchone()[0]
            if accepted < 2:
                raise RuntimeError("Preflight did not complete enough real model-selected actions.")
            return {"calls": count, "accepted": accepted, "latencies": provider.latencies[-count:]}
        finally:
            sim.stop()


def arm(provider, source, source_hash, directory, enabled, deadline):
    directory.mkdir()
    clone = directory / "world.sqlite3"
    shutil.copy2(source, clone)
    if digest(clone) != source_hash:
        raise RuntimeError("The disposable arm did not start from the sealed checkpoint.")
    with closing(sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)) as origin:
        after = origin.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
    trace = directory / "actions.jsonl"
    with trace.open("w", encoding="utf-8") as actions, closing(Store(clone, create=False)) as store:
        sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(),
                         controlled=True, opportunities_enabled=enabled)
        try:
            def record(row):
                actions.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                actions.flush()
            remaining = max(1, deadline - time.time() - 900)
            result = run_until_actions(sim, target=50, wall_limit=remaining,
                                       simulated_limit=7200, on_action=record)
        finally:
            sim.stop()
    result.pop("actions")
    result["opportunities_enabled"] = enabled
    result["source_sha256"] = source_hash
    result["measure"] = measure(clone, after=after)
    write_json(directory / "result.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--deadline-utc", required=True)
    parser.add_argument("--threads", type=int, choices=(8, 12, 16, 20), default=8)
    parser.add_argument("--cpu-percent", type=int, choices=(25, 45, 55, 65), default=25)
    args = parser.parse_args()
    if (args.threads, args.cpu_percent) not in {(8, 25), (12, 45), (16, 55), (20, 65)}:
        parser.error("Use a bounded CPU-only profile: 8/25, 12/45, 16/55, or 20/65.")
    deadline = datetime.fromisoformat(args.deadline_utc)
    if deadline.utcoffset() is None or deadline.utcoffset().total_seconds() != 0:
        parser.error("Use an explicit UTC deadline.")
    deadline = deadline.timestamp()
    if not 0 < deadline - time.time() <= 4 * 3600:
        parser.error("The authorized window must be open and no longer than four hours.")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    checkout = Path(__file__).resolve().parents[1]
    if subprocess.run(["git", "status", "--porcelain"], cwd=checkout, capture_output=True,
                      text=True, check=True).stdout.strip():
        raise RuntimeError("Seal and commit the qualification source before starting the model trial.")
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=checkout, capture_output=True,
                              text=True, check=True).stdout.strip()
    summary = {"began_utc": stamp(), "deadline_utc": args.deadline_utc,
               "source_commit": revision,
               "model": MODEL, "threads": args.threads, "job_cpu_limit_percent": args.cpu_percent,
               "arms": [], "disposition": "STARTING"}
    service = None
    try:
        sources = {scenario: fixture(root, scenario) for scenario in ("journals", "intentions_v2")}
        summary["fixtures"] = {key: value[1] for key, value in sources.items()}
        write_json(root / "status.json", summary)
        with QualificationJob(cpu_limit_percent=args.cpu_percent) as job:
            with isolated_ollama(job, root, port(), cpu_only=True) as (client, service, version):
                summary["ollama_version"] = version
                summary["model_digest"] = tag_digest(client, MODEL)
                with (root / "requests.jsonl").open("w", encoding="utf-8") as wire:
                    # Simulation.stop() cancels its provider permanently. Each
                    # disposable simulation therefore owns a fresh client, even
                    # though all clients use the same isolated Ollama process.
                    baseline = sample(CapturedOllama(client.port, wire, deadline,
                                                     threads=args.threads),
                                      sources["journals"][0], root / "preflight")
                    summary["preflight"] = baseline
                    times = baseline["latencies"]
                    expected = sorted(times)[len(times)//2] * 400
                    summary["estimated_400_decision_seconds"] = round(expected, 1)
                    summary["available_measurement_seconds"] = round(deadline - time.time() - 900, 1)
                    summary["preflight_utc"] = stamp()
                    summary["disposition"] = "PREFLIGHT_READY"
                    write_json(root / "status.json", summary)
                    if expected / 2 > summary["available_measurement_seconds"]:
                        raise RuntimeError("Preflight predicts that even the first four arms exceed the guarded window.")
                    gate = root / "proceed.flag"
                    wait_until = min(deadline - 900, time.time() + 180)
                    while not gate.is_file() and time.time() < wait_until:
                        time.sleep(1)
                    if not gate.is_file():
                        raise RuntimeError("Preflight was not reviewed before the guarded continuation cutoff.")
                    summary["disposition"] = "STARTING"
                    write_json(root / "status.json", summary)
                    for scenario, order in (("journals", FIRST), ("intentions_v2", SECOND)):
                        if scenario == "intentions_v2" and expected > deadline - time.time() - 900:
                            summary["disposition"] = "FIRST_FIXTURE_ONLY"
                            break
                        source, source_hash = sources[scenario]
                        for index, enabled in enumerate(order, 1):
                            if time.time() + 900 >= deadline:
                                raise TimeoutError("Restoration margin reached before the next arm.")
                            label = f"{scenario}-{index}-{'on' if enabled else 'off'}"
                            result = arm(CapturedOllama(client.port, wire, deadline,
                                                       threads=args.threads),
                                         source, source_hash, root / label, enabled, deadline)
                            summary["arms"].append({"name": label, "accepted": result["accepted"],
                                                    "wall_seconds": result["wall_seconds"],
                                                    "source_sha256": source_hash})
                            summary["last_complete_utc"] = stamp()
                            write_json(root / "status.json", summary)
                            models = client.request("/api/ps", timeout=3)["models"]
                            if any(item.get("size_vram") != 0 for item in models):
                                raise RuntimeError("The isolated model used GPU memory.")
                            if tag_digest(client, MODEL) != summary["model_digest"]:
                                raise RuntimeError("The installed model digest changed during the comparison.")
                        if scenario == "journals" and len(summary["arms"]) == 4:
                            observed = sum(item["wall_seconds"] for item in summary["arms"])
                            summary["first_fixture_seconds"] = observed
                            if observed + 900 > deadline - time.time():
                                summary["disposition"] = "FIRST_FIXTURE_ONLY"
                                break
                    if summary["disposition"] == "STARTING":
                        summary["disposition"] = "MEASURED" if len(summary["arms"]) == 8 else "PARTIAL"
    except BaseException as exc:
        summary["disposition"] = "BLOCKED"
        summary["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if service is not None:
            try:
                service.wait(timeout=15)
            except Exception:
                summary["service_exit"] = "unconfirmed"
        summary["ended_utc"] = stamp()
        write_json(root / "status.json", summary)
        seal(root)
        print(json.dumps({key: summary[key] for key in ("disposition", "arms", "preflight", "error")
                          if key in summary}, indent=2))


if __name__ == "__main__":
    main()
