"""One reserved, disposable GPU memory ablation; never touches an owner world."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time

from tools.mimir_accelerated import VirtualClock, run_until_actions
from tools.mimir_baseline import measure
from tools.mimir_cpu_opportunity import fixture, seal, stamp, write_json
from tools.mimir_gpu import tag_digest
from tools.mimir_qualify import MODEL, wire_response
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.release_switch_qualify import port
from yggdrasil.inference import Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


RESTORE_MARGIN_SECONDS = 120


def bounded_request_timeout(timeout, remaining):
    if remaining < 10:
        raise TimeoutError("The inference cutoff is too close for another request.")
    return min(timeout, remaining - 5)


class GuardedOllama(Ollama):
    def __init__(self, listen_port, wire, cutoff, primary):
        super().__init__(listen_port)
        self.wire, self.cutoff, self.primary = wire, cutoff, primary
        self.latencies = []

    def request(self, path, payload=None, timeout=3, inference=False):
        if path != "/api/chat":
            return super().request(path, payload, timeout, inference)
        remaining = self.cutoff - time.time()
        request_timeout = bounded_request_timeout(timeout, remaining)
        if self.primary.request("/api/ps", timeout=3)["models"]:
            raise RuntimeError("GPU window is ending or the primary Ollama endpoint became occupied.")
        expected = {"num_ctx": 4096, "num_predict": 640, "temperature": .65}
        if payload.get("model") != MODEL or payload.get("think") is not False or payload.get("options") != expected:
            raise RuntimeError("The matched inference profile changed.")
        started = time.perf_counter()
        record = {"utc": stamp(), "input": payload}
        try:
            reply = super().request(path, payload, request_timeout, inference)
            record["output"] = wire_response(reply, payload.get("format", {}))
            return reply
        except BaseException as exc:
            record["failure"] = type(exc).__name__
            raise
        finally:
            elapsed = time.perf_counter() - started
            self.latencies.append(elapsed)
            record["elapsed_seconds"] = round(elapsed, 3)
            self.wire.write(json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n")
            self.wire.flush()


def arm(provider, source, source_hash, directory, enabled, cutoff, *, target=50,
        max_cycles=None, wall_limit=None):
    remaining = cutoff - time.time()
    if remaining <= 0:
        raise TimeoutError("The arm cutoff has passed; no disposable decision was started.")
    directory.mkdir()
    clone = directory / "world.sqlite3"
    shutil.copy2(source, clone)
    if hashlib.sha256(clone.read_bytes()).hexdigest() != source_hash:
        raise RuntimeError("The arm did not start from the byte-identical sealed checkpoint.")
    with closing(Store(clone, create=False)) as store, store.transaction() as db:
        state = store.state(db)
        state["config"]["cognitive"] = {"memory": enabled}
        store.save(db, state)
        after = db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
    result, problem = None, None
    try:
        with closing(Store(clone, create=False)) as store, (directory / "actions.jsonl").open("w", encoding="utf-8") as trace:
            sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True,
                             opportunities_enabled=True)
            try:
                def record(row):
                    trace.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                    trace.flush()
                result = run_until_actions(sim, target=target,
                                           wall_limit=min(remaining, wall_limit or remaining),
                                           simulated_limit=7200, max_cycles=max_cycles, on_action=record)
            finally:
                sim.stop()
    except BaseException as exc:
        problem = exc
    if result is None:
        trace_path = directory / "actions.jsonl"
        if trace_path.exists():
            with trace_path.open(encoding="utf-8") as recorded:
                count = sum(1 for _ in recorded)
        else:
            count = 0
        result = {"accepted": count, "disposition": "PARTIAL",
                  "error": f"{type(problem).__name__}: {problem}"}
    else:
        result.pop("actions")
        result["disposition"] = "COMPLETE"
    result.update(memory_enabled=enabled, source_sha256=source_hash, measure=measure(clone, after=after))
    write_json(directory / "result.json", result)
    if problem is not None:
        raise problem
    return result


def preflight(provider, source, directory):
    directory.mkdir()
    clone = directory / "world.sqlite3"
    shutil.copy2(source, clone)
    with closing(Store(clone, create=False)) as store:
        sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True,
                         opportunities_enabled=True)
        try:
            for _ in range(3):
                sim.advance_to_ready()
                sim.controlled_decision()
        finally:
            sim.stop()
    return provider.latencies[:]


def forecast_pair_seconds(timings, decisions_per_arm=50):
    """Cold loading was paid during preflight; forecast from warm calls."""
    if len(timings) < 3 or decisions_per_arm <= 0:
        raise ValueError("A cold call and at least two warm samples are required.")
    return max(timings[1:]) * (2 * decisions_per_arm) * 1.5 + 180


def forecast_arm_seconds(timings, decisions=50):
    if len(timings) < 3 or decisions <= 0:
        raise ValueError("A cold call and at least two warm samples are required.")
    return max(timings[1:]) * decisions * 1.5 + 30


def dry_run_pairs(root, source, source_hash, provider_factory):
    """Four disposable mock arms; functional ordering evidence, not behavior."""
    providers = []
    results = []
    for pair, order in enumerate(((False, True), (True, False)), 1):
        for enabled in order:
            provider = provider_factory()
            if any(provider is prior for prior in providers):
                raise ValueError("Each world needs a fresh inference provider.")
            providers.append(provider)
            label = f"pair-{pair}-memory-{'on' if enabled else 'off'}"
            result = arm(provider, source, source_hash, root / label, enabled,
                         time.time() + 300)
            if result["accepted"] != 50 or result["disposition"] != "COMPLETE":
                raise RuntimeError("A dry-run arm did not complete exactly 50 accepted decisions.")
            results.append(result | {"pair": pair, "order": len(results) + 1,
                                     "provider_calls": len(provider.calls)})
    if hashlib.sha256(source.read_bytes()).hexdigest() != source_hash:
        raise RuntimeError("The sealed source changed during the dry run.")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cutoff-utc", required=True)
    args = parser.parse_args()
    cutoff = datetime.fromisoformat(args.cutoff_utc).timestamp()
    inference_cutoff = cutoff - RESTORE_MARGIN_SECONDS
    if datetime.fromisoformat(args.cutoff_utc).utcoffset() != timezone.utc.utcoffset(None):
        parser.error("Cutoff must be explicit UTC.")
    if not 0 < cutoff - time.time() <= 3600:
        parser.error("Only the current one-hour resource block is allowed.")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    checkout = Path(__file__).resolve().parents[1]
    if subprocess.run(["git", "status", "--porcelain"], cwd=checkout, capture_output=True,
                      text=True, check=True).stdout.strip():
        raise RuntimeError("Commit the sealed qualification source first.")
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=checkout, capture_output=True,
                              text=True, check=True).stdout.strip()
    summary = {"source_commit": revision, "began_utc": stamp(), "cutoff_utc": args.cutoff_utc,
               "arms": [], "disposition": "STARTING"}
    primary = Ollama()
    try:
        if primary.request("/api/ps", timeout=3)["models"]:
            raise RuntimeError("The primary Ollama endpoint is already occupied.")
        source, source_hash = fixture(root, "journals")
        summary["fixture_sha256"] = source_hash
        write_json(root / "status.json", summary)
        with QualificationJob(cpu_limit_percent=None) as job:
            with isolated_ollama(job, root, port(), cpu_only=False) as (client, service, version):
                summary.update(model=MODEL, digest=tag_digest(client, MODEL), ollama_version=version)
                with (root / "requests.jsonl").open("w", encoding="utf-8") as wire:
                    timings = preflight(GuardedOllama(client.port, wire, inference_cutoff, primary), source,
                                        root / "preflight")
                    summary["preflight_seconds"] = timings
                    residency = client.request("/api/ps", timeout=3)["models"]
                    if (len(residency) != 1 or residency[0].get("size_vram") != residency[0].get("size")
                            or residency[0].get("context_length") != 4096):
                        raise RuntimeError("Qwen did not achieve full GPU residency at the matched context.")
                    summary["gpu_residency"] = {key: residency[0][key]
                                                 for key in ("size", "size_vram", "context_length")}
                    # First call includes model load and is already paid. Bound
                    # subsequent decisions using the slower warm observation.
                    estimate = forecast_pair_seconds(timings)
                    summary["cold_load_and_first_decision_seconds"] = round(timings[0], 1)
                    summary["estimated_pair_seconds"] = round(estimate, 1)
                    write_json(root / "status.json", summary)
                    if time.time() + estimate > cutoff:
                        raise TimeoutError("Preflight predicts both 50-decision arms will not fit with cleanup margin.")
                    for enabled in (False, True):
                        arm_limit = forecast_arm_seconds(timings)
                        if time.time() + arm_limit > inference_cutoff:
                            raise TimeoutError("Insufficient time for another 50-decision arm and restoration margin.")
                        provider = GuardedOllama(client.port, wire, inference_cutoff, primary)
                        result = arm(provider, source, source_hash, root / ("memory-on" if enabled else "memory-off"),
                                     enabled, inference_cutoff, wall_limit=arm_limit)
                        summary["arms"].append(result)
                        write_json(root / "status.json", summary)
                if client.request("/api/ps", timeout=3)["models"]:
                    summary["residency"] = client.request("/api/ps", timeout=3)["models"]
        summary["disposition"] = "COMPLETE" if len(summary["arms"]) == 2 else "PARTIAL"
    except BaseException as exc:
        summary["disposition"] = "BLOCKED"
        summary["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        summary["ended_utc"] = stamp()
        write_json(root / "status.json", summary)
        seal(root)


if __name__ == "__main__":
    main()
