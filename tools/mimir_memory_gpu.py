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
from tools.mimir_blind_review import digest as review_digest, prepare as prepare_blind_review
from tools.mimir_baseline import measure
from tools.mimir_cpu_opportunity import fixture, seal, stamp, write_json
from tools.mimir_gpu import tag_digest
from tools.mimir_qualify import MODEL, wire_response
from tools.mimir_wire_audit import (FORMAT as WIRE_FORMAT, audit as audit_wire,
                                    encoded as wire_encoded, file_hash as wire_hash,
                                    fixture_offers, sha as wire_sha)
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.release_switch_qualify import port
from yggdrasil.inference import Ollama
from yggdrasil.actions import schema
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import SYSTEM, Simulation
from yggdrasil.store import Store


RESTORE_MARGIN_SECONDS = 120
TARGET_ACTIONS = 200
EXPECTED_DIGEST = "aaee06c39dcf2437cde036998d960e1fc1494b8191be7cc9657d01e509097813"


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
        self.precommit_checks = []
        self.commit_observations = []
        self.late_commit_events = []
        self.late_commit_pairs = []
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

    def admit(self, decision_id=None):
        self.check()
        self.admissions.append({"decision_id": decision_id,
                                "seconds_from_cutoff": time.monotonic() - self.deadline})

    def precommit(self, decision_id=None):
        self.check()
        self.precommit_checks.append({"decision_id": decision_id,
                                      "seconds_from_cutoff": time.monotonic() - self.deadline})

    def committed(self, event_id, decision_id=None):
        observed = time.monotonic()
        late = observed >= self.deadline
        self.commit_observations.append({"event_id": event_id, "decision_id": decision_id,
                                         "seconds_from_cutoff": round(observed - self.deadline, 6),
                                         "late": late})
        if late:
            self.late_commit_events.append(event_id)
            self.late_commit_pairs.append((event_id, decision_id))
            raise TimeoutError("A disposable action committed after the qualification cutoff.")

    def __exit__(self, *_):
        self.finished.set()
        self.thread.join(timeout=5)


def bounded_request_timeout(timeout, remaining):
    if remaining < 10:
        raise TimeoutError("The inference cutoff is too close for another request.")
    return min(timeout, remaining - 5)


class GuardedOllama(Ollama):
    def __init__(self, listen_port, wire, cutoff, primary, *, audit_wire=None,
                 arm_name=None, fixture_hash=None, max_requests=400):
        super().__init__(listen_port)
        self.wire, self.cutoff, self.primary = wire, cutoff, primary
        self.audit_wire, self.arm_name, self.fixture_hash = audit_wire, arm_name, fixture_hash
        self.max_requests = max_requests
        self.request_count = 0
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
        if self.request_count >= self.max_requests:
            raise RuntimeError("The bounded arm request cap was reached.")
        self.request_count += 1
        expected = {"num_ctx": 4096, "num_predict": 640, "temperature": .65}
        if payload.get("model") != MODEL or payload.get("think") is not False or payload.get("options") != expected:
            raise RuntimeError("The matched inference profile changed.")
        started = time.perf_counter()
        record = {"utc": stamp(), "input": payload,
                  "arm": self.arm_name, "ordinal": self.request_count,
                  "phase": "preflight" if self.arm_name == "preflight" else "decision",
                  "fixture_sha256": self.fixture_hash}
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
            if self.audit_wire is not None:
                audit_row = {key: record[key] for key in ("arm", "ordinal", "phase", "input")}
                if self.arm_name != "preflight":
                    audit_row["fixture_sha256"] = self.fixture_hash
                self.audit_wire.write(json.dumps(audit_row, ensure_ascii=False,
                                                 separators=(",", ":")) + "\n")
                self.audit_wire.flush()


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
        if (traced != actual[:len(traced)] or
                len({event for event, _ in actual}) != len(actual) or
                len({decision for _, decision in actual}) != len(actual) or
                any(not isinstance(decision, str) or not decision for _, decision in actual)):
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


def sealed_journals_fixture(root):
    source, _ = fixture(root, "journals")
    with closing(Store(source, create=False)) as store, store.transaction() as db:
        state = store.state(db)
        state["config"]["qualification_synthetic"] = True
        store.save(db, state)
    return source, wire_hash(source)


def seal_wire_review(root, source, source_hash):
    """Validate complete, attributed request envelopes without model access."""
    review = root / "wire-review-inputs"
    review.mkdir()
    shutil.copy2(source, review / "fixture.sqlite3")
    if wire_hash(review / "fixture.sqlite3") != source_hash:
        raise RuntimeError("Wire review fixture copy differs from the sealed start.")
    identity, config, choices = fixture_offers(review / "fixture.sqlite3")
    profile = {"model": config["model"], "think": False,
               "options": {"num_ctx": config["context"], "num_predict": config["tokens"],
                           "temperature": .65},
               "system_sha256": wire_sha(SYSTEM.encode("utf-8")),
               "first_choice_map_sha256": wire_sha(wire_encoded(choices)),
               "first_schema_sha256": wire_sha(wire_encoded(schema(choices))),
               "identity": {"name": identity["name"],
                            "description": identity["description"][:600]},
               "stream": False, "keep_alive": "15s" if config.get("quiet") else "2m"}
    manifest = {"format": WIRE_FORMAT, "synthetic": True,
                "fixture": {"database": "fixture.sqlite3", "sha256": source_hash},
                "profile": profile, "arms": []}
    for name in ("memory-off", "memory-on"):
        copied = review / f"{name}.jsonl"
        shutil.copy2(root / f"{name}-wire-audit.jsonl", copied)
        manifest["arms"].append({"arm": name, "wire": copied.name,
                                 "sha256": wire_hash(copied), "fixture_sha256": source_hash})
    preflight_wire = root / "preflight-wire-audit.jsonl"
    if preflight_wire.exists():
        copied = review / "preflight.jsonl"
        shutil.copy2(preflight_wire, copied)
        manifest["preflight"] = {"wire": copied.name, "sha256": wire_hash(copied)}
    path = review / "manifest.json"
    write_json(path, manifest)
    return audit_wire(path)


def seal_blind_review(root, source, source_hash, arm_results):
    """Prepare review-only journal packets linked to original artifact versions."""
    review = root / "blind-review-inputs"
    review.mkdir()
    shutil.copy2(source, review / "fixture.sqlite3")
    if review_digest(review / "fixture.sqlite3") != source_hash:
        raise RuntimeError("Blinded review fixture copy differs from the sealed start.")
    manifest = {"format": "yggdrasil-synthetic-review-v1", "synthetic": True,
                "seed": 27, "fixture": {"database": "fixture.sqlite3", "sha256": source_hash},
                "arms": []}
    for result in arm_results:
        name = "memory-on" if result["memory_enabled"] else "memory-off"
        folder = review / name
        folder.mkdir()
        world = folder / "world.sqlite3"
        trace = folder / "actions.jsonl"
        shutil.copy2(root / name / "world.sqlite3", world)
        shutil.copy2(root / name / "actions.jsonl", trace)
        with closing(Store(world, create=False)) as store:
            through = store.db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
        manifest["arms"].append({"side": name, "database": f"{name}/world.sqlite3",
                                 "database_sha256": review_digest(world),
                                 "actions": f"{name}/actions.jsonl",
                                 "actions_sha256": review_digest(trace),
                                 "after_event": result["after_event"],
                                 "through_event": through})
    path = review / "manifest.json"
    write_json(path, manifest)
    return prepare_blind_review(path, root / "blind-review-packet")


def arm(provider, source, source_hash, directory, enabled, cutoff, *, target=50,
        max_cycles=None, wall_limit=None, commit_guard=None):
    if commit_guard is None:
        with AbsoluteDeadline(cutoff) as local_guard:
            return arm(provider, source, source_hash, directory, enabled, cutoff,
                       target=target, max_cycles=max_cycles, wall_limit=wall_limit,
                       commit_guard=local_guard)
    remaining = cutoff - time.time()
    if remaining <= 0:
        raise TimeoutError("The arm cutoff has passed; no disposable decision was started.")
    directory.mkdir()
    clone = directory / "world.sqlite3"
    shutil.copy2(source, clone)
    if hashlib.sha256(clone.read_bytes()).hexdigest() != source_hash:
        raise RuntimeError("The arm did not start from the byte-identical sealed checkpoint.")
    start_clone_hash = wire_hash(clone)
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
                                           simulated_limit=86400, max_cycles=max_cycles or target * 2,
                                           on_action=record)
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
        result = {"recorded_before_reconciliation": count, "disposition": "BLOCKED",
                  "error": f"{type(problem).__name__}: {problem}"}
    else:
        result.pop("actions")
        result["disposition"] = "COMPLETE"
    actual, traced, recovered = reconcile_action_trace(clone, directory / "actions.jsonl", after)
    measured = measure(clone, after=after)
    actual_pairs = set(actual)
    ids = {decision for _, decision in actual}
    admissions = [item for item in commit_guard.admissions if item["decision_id"] in ids]
    precommits = [item for item in commit_guard.precommit_checks if item["decision_id"] in ids]
    observations = [item for item in commit_guard.commit_observations
                    if (item["event_id"], item["decision_id"]) in actual_pairs]
    admitted = {item["decision_id"] for item in admissions if item["seconds_from_cutoff"] < 0}
    prechecked = {item["decision_id"] for item in precommits if item["seconds_from_cutoff"] < 0}
    observed = {(item["event_id"], item["decision_id"])
                for item in observations if not item["late"] and item["seconds_from_cutoff"] < 0}
    qualified = sum(1 for event_id, decision_id in actual
                    if decision_id in admitted and decision_id in prechecked and
                    (event_id, decision_id) in observed)
    identity_match = (actual == traced and measured["actions"] == len(actual) and
                      len(ids) == len(actual) and len({event for event, _ in actual}) == len(actual))
    attempts = getattr(provider, "request_count", None)
    if attempts is None and isinstance(getattr(provider, "calls", None), list):
        attempts = len(provider.calls)
    in_flight = bool(getattr(provider, "generating", False))
    result["accepted"] = qualified
    result.update(memory_enabled=enabled, source_sha256=source_hash,
                  start_clone_sha256=start_clone_hash, after_event=after,
                  measure=measured,
                  committed_actions=len(actual), qualified_actions=qualified,
                  unqualified_durable_actions=len(actual) - qualified,
                  attempted_requests=attempts, in_flight_at_seal=in_flight,
                  cancellations=int(commit_guard.cancelled.is_set()),
                  invalid_or_rejected=measured["failure_counts"],
                  trace_actions=len(traced),
                  recovered_trace_actions=recovered,
                  accounting_match=identity_match,
                  report_seconds_from_cutoff=(round(time.monotonic() - commit_guard.deadline, 6)
                                              if commit_guard is not None else None),
                  admissions=admissions, precommit_checks=precommits,
                  commit_observations=observations,
                  late_commit_events=[event for event, decision in commit_guard.late_commit_pairs
                                      if (event, decision) in actual_pairs])
    if (not identity_match or qualified != len(actual) or len(actual) > target or
            in_flight or (attempts is not None and attempts > target * 2) or
            (problem is None and qualified != target)):
        result["disposition"] = "BLOCKED"
        problem = RuntimeError("Unqualified, mismatched or excess durable resident actions.")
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
    parser.add_argument("--pair-order", choices=("off-on",), default="off-on")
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
               "inference_cutoff_utc": datetime.fromtimestamp(inference_cutoff, timezone.utc).isoformat(),
               "restoration_margin_seconds": RESTORE_MARGIN_SECONDS,
               "target_qualified_per_arm": TARGET_ACTIONS,
               "pair_order": args.pair_order, "arms": [], "disposition": "STARTING"}
    primary = Ollama()
    service = None
    try:
        if primary.request("/api/ps", timeout=3)["models"]:
            raise RuntimeError("The primary Ollama endpoint is already occupied.")
        require_probe_margin(inference_cutoff)
        source, source_hash = sealed_journals_fixture(root)
        summary["fixture_sha256"] = source_hash
        write_json(root / "status.json", summary)
        with QualificationJob(cpu_limit_percent=None) as job:
            with isolated_ollama(job, root, port(), cpu_only=False) as (client, service, version):
                require_probe_margin(inference_cutoff)
                digest = tag_digest(client, MODEL)
                if digest != EXPECTED_DIGEST:
                    raise RuntimeError("Installed Qwen digest differs from the frozen production profile.")
                summary.update(model=MODEL, digest=digest, ollama_version=version)
                with (root / "requests.jsonl").open("w", encoding="utf-8") as wire, \
                        AbsoluteDeadline(inference_cutoff, owned_process=service) as deadline:
                    with (root / "preflight-wire-audit.jsonl").open("w", encoding="utf-8") as pre_wire:
                        timings = preflight(deadline.add(GuardedOllama(
                            client.port, wire, inference_cutoff, primary, audit_wire=pre_wire,
                            arm_name="preflight", fixture_hash=source_hash, max_requests=3)),
                            source, root / "preflight", commit_guard=deadline)
                    deadline.check()
                    summary["preflight_seconds"] = timings
                    residency = client.request("/api/ps", timeout=3)["models"]
                    if (len(residency) != 1 or residency[0].get("size_vram") != residency[0].get("size")
                            or residency[0].get("context_length") != 4096):
                        raise RuntimeError("Qwen did not achieve full GPU residency at the matched context.")
                    summary["gpu_residency"] = {key: residency[0][key]
                                                 for key in ("size", "size_vram", "context_length")}
                    summary["profile_receipt"] = {
                        "source_commit": revision, "fixture_sha256": source_hash,
                        "model": MODEL, "digest": digest, "ollama_version": version,
                        "think": False, "context": 4096, "output": 640,
                        "temperature": .65, "gpu_residency": summary["gpu_residency"],
                        "owned_ollama_pid": service.pid}
                    # First call includes model load and is already paid. Bound
                    # subsequent decisions using the slower warm observation.
                    estimate = forecast_pair_seconds(timings, TARGET_ACTIONS)
                    summary["cold_load_and_first_decision_seconds"] = round(timings[0], 1)
                    summary["estimated_pair_seconds"] = round(estimate, 1)
                    write_json(root / "status.json", summary)
                    if time.time() + estimate > inference_cutoff:
                        raise TimeoutError("Preflight predicts both 200-decision arms will not fit with cleanup margin.")
                    for enabled in pair_order(args.pair_order):
                        deadline.check()
                        arm_limit = forecast_arm_seconds(timings, TARGET_ACTIONS)
                        if time.monotonic() + arm_limit > deadline.deadline:
                            raise TimeoutError("Insufficient time for another 200-decision arm and restoration margin.")
                        name = "memory-on" if enabled else "memory-off"
                        with (root / f"{name}-wire-audit.jsonl").open("w", encoding="utf-8") as arm_wire:
                            provider = deadline.add(GuardedOllama(
                                client.port, wire, inference_cutoff, primary,
                                audit_wire=arm_wire, arm_name=name, fixture_hash=source_hash))
                            result = arm(provider, source, source_hash, root / name,
                                         enabled, inference_cutoff, target=TARGET_ACTIONS,
                                         wall_limit=arm_limit, commit_guard=deadline)
                        deadline.check()
                        result["request_count"] = provider.request_count
                        summary["arms"].append(result)
                        write_json(root / "status.json", summary)
                    summary["wire_review"] = seal_wire_review(root, source, source_hash)
                    summary["blind_review"] = seal_blind_review(root, source, source_hash,
                                                                 summary["arms"])
                    deadline.check()
                if client.request("/api/ps", timeout=3)["models"]:
                    summary["residency"] = client.request("/api/ps", timeout=3)["models"]
        if service is None:
            raise RuntimeError("The owned Ollama process was not registered.")
        service.wait(timeout=5)
        summary["release_receipt"] = {"owned_ollama_pid": service.pid,
                                      "exit_code": service.returncode,
                                      "seconds_before_resource_boundary": round(cutoff - time.time(), 3)}
        if time.time() >= cutoff:
            raise TimeoutError("The owned inference process was not released before the resource boundary.")
        summary["disposition"] = "COMPLETE" if len(summary["arms"]) == 2 else "BLOCKED"
    except BaseException as exc:
        summary["disposition"] = "BLOCKED"
        summary["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if service is not None and "release_receipt" not in summary:
            summary["release_receipt"] = {"owned_ollama_pid": service.pid,
                                          "exit_code": service.poll(),
                                          "seconds_before_resource_boundary": round(cutoff - time.time(), 3)}
        summary["ended_utc"] = stamp()
        write_json(root / "status.json", summary)
        seal(root)


if __name__ == "__main__":
    main()
