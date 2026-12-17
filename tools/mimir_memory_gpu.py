"""One reserved, disposable GPU memory ablation; never touches an owner world."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import threading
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


def pair_order(value):
    """One explicit matched pair; the launcher never appends another arm."""
    if value == "off-on":
        return (False, True)
    if value == "on-off":
        return (True, False)
    raise ValueError("Specify off-on or on-off for one matched pair.")


def validate_hour_cutoff(value, now=None):
    selected = datetime.fromisoformat(value)
    if selected.utcoffset() != timezone.utc.utcoffset(None) or any(
            (selected.minute, selected.second, selected.microsecond)):
        raise ValueError("Cutoff must be an explicit UTC clock-hour boundary.")
    cutoff = selected.timestamp()
    if not 0 < cutoff - (time.time() if now is None else now) <= 3600:
        raise ValueError("Only the current one-hour resource block is allowed.")
    return cutoff


def require_probe_margin(inference_cutoff, now=None):
    """Recheck after the primary resource probe, before any model child starts."""
    if inference_cutoff - (time.time() if now is None else now) < 180:
        raise TimeoutError("Resource probe left insufficient time for an arm and restoration.")


class AbsoluteDeadline:
    """Independent monotonic cutoff for owned qualification work only."""

    def __init__(self, cutoff_wall, *, owned_process=None):
        self.deadline = time.monotonic() + max(0, cutoff_wall - time.time())
        self.owned_process = owned_process
        self.cancelled = threading.Event()
        self.finished = threading.Event()
        self.providers = []
        self.cleanup_errors = []
        self.admissions = []
        self.commit_observations = []
        self.late_commit_events = []
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self._watch, name="qualification-deadline", daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def add(self, provider):
        with self.lock:
            if self.cancelled.is_set():
                provider.cancel()
                raise TimeoutError("Qualification deadline already passed.")
            self.providers.append(provider)
        return provider

    def _watch(self):
        if self.finished.wait(max(0, self.deadline - time.monotonic())):
            return
        self.cancelled.set()
        with self.lock:
            providers = tuple(self.providers)
        for provider in providers:
            try:
                provider.cancel()
            except Exception as exc:
                self.cleanup_errors.append(f"provider cancel: {type(exc).__name__}")
        process = self.owned_process
        if process is not None and process.poll() is None:
            try:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
            except Exception as exc:
                self.cleanup_errors.append(f"owned process: {type(exc).__name__}")

    def check(self):
        if self.cleanup_errors:
            raise RuntimeError("Qualification deadline cleanup failed: " + ", ".join(self.cleanup_errors))
        if self.cancelled.is_set() or time.monotonic() >= self.deadline:
            raise TimeoutError("Qualification absolute deadline passed.")

    def admit(self):
        self.check()
        self.admissions.append(time.monotonic() - self.deadline)

    def committed(self, event_id):
        observed = time.monotonic()
        late = observed >= self.deadline
        self.commit_observations.append({"event_id": event_id,
                                         "seconds_from_cutoff": round(observed - self.deadline, 6),
                                         "late": late})
        if late:
            self.late_commit_events.append(event_id)
            raise TimeoutError("A disposable action committed after the qualification cutoff.")

    def __exit__(self, *_):
        self.finished.set()
        self.thread.join(timeout=5)


def bounded_request_timeout(timeout, remaining):
    if remaining < 10:
        raise TimeoutError("The inference cutoff is too close for another request.")
    return min(timeout, remaining - 5)


class GuardedOllama(Ollama):
    def __init__(self, listen_port, wire, cutoff, primary):
        super().__init__(listen_port)
        self.wire, self.cutoff, self.primary = wire, cutoff, primary
        self.deadline = time.monotonic() + max(0, cutoff - time.time())
        self.latencies = []

    def complete(self, system, observation, schema, config):
        result = super().complete(system, observation, schema, config)
        if time.monotonic() >= self.deadline:
            raise TimeoutError("The absolute inference cutoff passed before committing an action.")
        return result

    def request(self, path, payload=None, timeout=3, inference=False):
        if path != "/api/chat":
            return super().request(path, payload, timeout, inference)
        remaining = self.deadline - time.monotonic()
        request_timeout = bounded_request_timeout(timeout, remaining)
        if self.primary.request("/api/ps", timeout=3)["models"]:
            raise RuntimeError("GPU window is ending or the primary Ollama endpoint became occupied.")
        if time.monotonic() >= self.deadline:
            raise TimeoutError("The inference cutoff passed during the resource recheck.")
        expected = {"num_ctx": 4096, "num_predict": 640, "temperature": .65}
        if payload.get("model") != MODEL or payload.get("think") is not False or payload.get("options") != expected:
            raise RuntimeError("The matched inference profile changed.")
        started = time.perf_counter()
        record = {"utc": stamp(), "input": payload}
        try:
            reply = super().request(path, payload, request_timeout, inference)
            if time.monotonic() >= self.deadline:
                raise TimeoutError("The absolute inference cutoff passed before accepting the response.")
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


def reconcile_action_trace(clone, trace_path, after):
    """Preserve committed rows if the driver was cut off before trace emission."""
    with closing(Store(clone, create=False)) as committed:
        rows = committed.db.execute(
            "SELECT id,tick,kind,summary,details FROM events "
            "WHERE origin='inhabitant' AND id>? ORDER BY id", (after,)).fetchall()
        actual = [(row["id"], json.loads(row["details"]).get("decision")) for row in rows]
        with trace_path.open(encoding="utf-8") as recorded:
            traced = [(row["event_id"], row["details"].get("decision"))
                      for row in (json.loads(line) for line in recorded)]
        if traced != actual[:len(traced)]:
            return actual, traced, 0
        missing = rows[len(traced):]
        if missing:
            with trace_path.open("a", encoding="utf-8") as recorded:
                for row in missing:
                    recorded.write(json.dumps({
                        "event_id": row["id"], "tick": row["tick"], "kind": row["kind"],
                        "summary": row["summary"], "details": json.loads(row["details"]),
                        "recovered_after_cutoff": True,
                    }, ensure_ascii=False, separators=(",", ":")) + "\n")
        with trace_path.open(encoding="utf-8") as recorded:
            reconciled = [(row["event_id"], row["details"].get("decision"))
                          for row in (json.loads(line) for line in recorded)]
        return actual, reconciled, len(missing)


def arm(provider, source, source_hash, directory, enabled, cutoff, *, target=50,
        max_cycles=None, wall_limit=None, commit_guard=None):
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
                             opportunities_enabled=True, decision_guard=commit_guard)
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
    actual, traced, recovered = reconcile_action_trace(clone, directory / "actions.jsonl", after)
    measured = measure(clone, after=after)
    result["accepted"] = len(actual)
    result.update(memory_enabled=enabled, source_sha256=source_hash, measure=measured,
                  committed_actions=len(actual), trace_actions=len(traced),
                  recovered_trace_actions=recovered,
                  accounting_match=actual == traced and measured["actions"] == len(actual),
                  report_seconds_from_cutoff=(round(time.monotonic() - commit_guard.deadline, 6)
                                              if commit_guard is not None else None),
                  admission_seconds_from_cutoff=(commit_guard.admissions[:] if commit_guard is not None else []),
                  commit_observations=(commit_guard.commit_observations[:] if commit_guard is not None else []),
                  late_commit_events=(commit_guard.late_commit_events[:] if commit_guard is not None else []))
    if not result["accounting_match"] or result["late_commit_events"]:
        result["disposition"] = "BLOCKED"
        problem = RuntimeError("Committed/trace identities differ or a late commit was observed.")
    write_json(directory / "result.json", result)
    if problem is not None:
        raise problem
    return result


def preflight(provider, source, directory, *, commit_guard=None):
    directory.mkdir()
    clone = directory / "world.sqlite3"
    shutil.copy2(source, clone)
    with closing(Store(clone, create=False)) as store:
        sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True,
                         opportunities_enabled=True, decision_guard=commit_guard)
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


def dry_run_pairs(root, source, source_hash, provider_factory, orders=("off-on", "on-off")):
    """Four disposable mock arms; functional ordering evidence, not behavior."""
    providers = []
    results = []
    for pair, selected in enumerate(orders, 1):
        for enabled in pair_order(selected):
            provider = provider_factory()
            if any(provider is prior for prior in providers):
                raise ValueError("Each world needs a fresh inference provider.")
            providers.append(provider)
            label = f"pair-{pair}-memory-{'on' if enabled else 'off'}"
            result = arm(provider, source, source_hash, root / label, enabled,
                         time.time() + 300)
            if result["accepted"] != 50 or result["disposition"] != "COMPLETE":
                raise RuntimeError("A dry-run arm did not complete exactly 50 accepted decisions.")
            results.append(result | {"pair": pair, "pair_order": selected,
                                     "order": len(results) + 1,
                                     "provider_calls": len(provider.calls)})
    if hashlib.sha256(source.read_bytes()).hexdigest() != source_hash:
        raise RuntimeError("The sealed source changed during the dry run.")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cutoff-utc", required=True)
    parser.add_argument("--pair-order", choices=("off-on", "on-off"), required=True)
    args = parser.parse_args()
    try:
        cutoff = validate_hour_cutoff(args.cutoff_utc)
    except ValueError as exc:
        parser.error(str(exc))
    inference_cutoff = cutoff - RESTORE_MARGIN_SECONDS
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    checkout = Path(__file__).resolve().parents[1]
    if subprocess.run(["git", "status", "--porcelain"], cwd=checkout, capture_output=True,
                      text=True, check=True).stdout.strip():
        raise RuntimeError("Commit the sealed qualification source first.")
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=checkout, capture_output=True,
                              text=True, check=True).stdout.strip()
    summary = {"source_commit": revision, "began_utc": stamp(), "cutoff_utc": args.cutoff_utc,
               "pair_order": args.pair_order, "arms": [], "disposition": "STARTING"}
    primary = Ollama()
    try:
        if primary.request("/api/ps", timeout=3)["models"]:
            raise RuntimeError("The primary Ollama endpoint is already occupied.")
        require_probe_margin(inference_cutoff)
        source, source_hash = fixture(root, "journals")
        summary["fixture_sha256"] = source_hash
        write_json(root / "status.json", summary)
        with QualificationJob(cpu_limit_percent=None) as job:
            with isolated_ollama(job, root, port(), cpu_only=False) as (client, service, version):
                summary.update(model=MODEL, digest=tag_digest(client, MODEL), ollama_version=version)
                with (root / "requests.jsonl").open("w", encoding="utf-8") as wire, \
                        AbsoluteDeadline(inference_cutoff, owned_process=service) as deadline:
                    timings = preflight(deadline.add(GuardedOllama(client.port, wire, inference_cutoff, primary)), source,
                                        root / "preflight", commit_guard=deadline)
                    deadline.check()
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
                    if time.time() + estimate > inference_cutoff:
                        raise TimeoutError("Preflight predicts both 50-decision arms will not fit with cleanup margin.")
                    for enabled in pair_order(args.pair_order):
                        deadline.check()
                        arm_limit = forecast_arm_seconds(timings)
                        if time.monotonic() + arm_limit > deadline.deadline:
                            raise TimeoutError("Insufficient time for another 50-decision arm and restoration margin.")
                        provider = deadline.add(GuardedOllama(client.port, wire, inference_cutoff, primary))
                        result = arm(provider, source, source_hash, root / ("memory-on" if enabled else "memory-off"),
                                     enabled, inference_cutoff, wall_limit=arm_limit, commit_guard=deadline)
                        deadline.check()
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
