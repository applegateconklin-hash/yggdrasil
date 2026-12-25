"""One isolated Test Lab run; all actions come from the controlled simulation."""

import csv
from contextlib import closing, contextmanager, nullcontext
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

import psutil

from tools.mimir_accelerated import VirtualClock, run_until_actions
from tools.mimir_baseline import measure
from tools.mimir_cpu_opportunity import seal
from tools.mimir_memory_gpu import AbsoluteDeadline, reconcile_action_trace
from tools.mimir_qualify import setup_fixture, wire_response
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.release_switch_qualify import port
from yggdrasil.inference import Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil.actions import schema, journal_allowance
from yggdrasil.reading_events import display as reading_display
from yggdrasil.simulation import SYSTEM, Simulation
from yggdrasil.store import FileLease, Store
from yggdrasil.test_lab import validate_config
from yggdrasil.test_lab_clearance import (config_hash, gpu_snapshot, stable_gpu_baseline,
                                           utc_value, verify_local_start_receipt)
from tools.sable_neutral_bundle_runner import execute_bundle, validate_approved_bundle


class LabStopped(RuntimeError):
    pass


MAX_INFERENCE_TRACE_BYTES = 256 * 1024 * 1024
MAX_ACTION_TRACE_BYTES = 64 * 1024 * 1024


def append_bounded(wire, row, limit, label):
    wire.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    wire.flush()
    if wire.tell() > limit:
        raise RuntimeError(f"{label} exceeded its {limit} byte limit; partial evidence was retained.")


def write_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for attempt in range(5):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            # Windows scanners and readers can briefly hold the destination
            # without delete sharing. Keep this retry bounded and local.
            time.sleep(.025 * (2 ** attempt))


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verified_sable_bundle(test_lab_root, bundle_id):
    root = Path(test_lab_root).resolve(strict=True)
    bundles = root / "sable-bundles"
    bundle = bundles / bundle_id
    if bundles.is_symlink() or bundle.is_symlink() or bundle.resolve(strict=True).parent != bundles.resolve(strict=True):
        raise ValueError("The sealed Sable bundle path is redirected or outside Test Lab storage.")
    summary, rows = validate_approved_bundle(bundle)
    identity = hashlib.sha256((bundle / "public-summary.json").read_bytes() + b"\0" +
                              (bundle / "private-matched-requests.jsonl").read_bytes()).hexdigest()
    if identity != bundle_id or len(rows) != 96:
        raise ValueError("The sealed Sable bundle identity or request count changed after Start.")
    return bundle, summary, rows


def resources():
    result = {"cpu_percent": psutil.cpu_percent(interval=None),
              "ram_percent": psutil.virtual_memory().percent}
    try:
        output = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total",
                                 "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=2,
                                check=True, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0).stdout.splitlines()[0]
        gpu, used, total = (int(part.strip()) for part in output.split(","))
        result.update(gpu_percent=gpu, vram_used_mib=used, vram_total_mib=total)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        result.update(gpu_percent=None, vram_used_mib=None, vram_total_mib=None)
    return result


class FixtureInference:
    """Deterministic model fixture for functionality tests, never behavioral evidence."""

    def __init__(self, wire):
        self.wire = wire
        self.calls = 0
        self.stopped = False
        self.test_gate = Path(os.environ["YGG_TEST_LAB_FIXTURE_GATE"]) if os.environ.get(
            "YGG_TEST_LAB_FIXTURE_GATE") else None

    def complete(self, system, observation, schema, config):
        if self.stopped:
            raise LabStopped("Fixture inference stopped.")
        self.calls += 1
        if self.calls == 2 and self.test_gate is not None:
            self.test_gate.with_suffix(".ready").write_text("ready\n", encoding="ascii")
            deadline = time.monotonic() + 8
            while not self.test_gate.with_suffix(".release").is_file():
                if time.monotonic() >= deadline:
                    raise TimeoutError("The deterministic fixture gate was not released.")
                time.sleep(.01)
        choices = json.loads(observation)["choices"]
        if "awaken" in choices:
            action = {"choice": "awaken", "title": "Mock resident", "body": "A disposable test fixture."}
        else:
            action = {"choice": "idle"}
        append_bounded(self.wire, {"ordinal": self.calls, "model": "mock:fixture", "mock": True,
                                   "observation_sha256": hashlib.sha256(observation.encode()).hexdigest(),
                                   "choice": action, "prompt_eval_count": 0, "eval_count": 0},
                       MAX_INFERENCE_TRACE_BYTES, "Inference trace")
        return action, {"prompt_eval_count": 0, "eval_count": 0}

    def cancel(self):
        self.stopped = True


class LabOllama(Ollama):
    def __init__(self, listen_port, config, wire, *, allow_seeded_requests=False):
        super().__init__(listen_port, cpu_threads=config["cpu_threads"] if config["device"] == "cpu" else None)
        self.config, self.wire = config, wire
        # Seeded requests are disabled for ordinary Test Lab runs. The sealed
        # Sable paired runner may opt in, then independently compares the exact
        # /api/chat payload against each hash-verified prepared request.
        self.allow_seeded_requests = bool(allow_seeded_requests)
        self.last_chat_payload = None
        self.calls = 0
        self.last_latency_seconds = None
        self.tokens_per_second = None
        self.thinking_values = None

    def request(self, path, payload=None, timeout=3, inference=False):
        if path == "/api/show":
            reply = super().request(path, payload, timeout, inference)
            self.thinking_values = (reply.get("thinking") or {}).get("values", [])
            return reply
        if path != "/api/chat":
            return super().request(path, payload, timeout, inference)
        thinking = self.config["thinking"]
        if thinking is not False and thinking not in (self.thinking_values or []):
            raise ValueError("The installed model does not support the selected thinking mode.")
        payload = dict(payload)
        payload["think"] = thinking
        payload["options"] = dict(payload["options"], temperature=self.config["temperature"])
        if self.config["device"] == "gpu":
            expected = {"num_ctx": self.config["context"], "num_predict": self.config["tokens"],
                        "temperature": self.config["temperature"]}
            if self.allow_seeded_requests:
                seed = payload.get("options", {}).get("seed")
                if type(seed) is not int:
                    raise RuntimeError("The sealed paired request did not include its recorded integer model seed.")
                expected["seed"] = seed
            if (payload.get("model") != self.config["model"] or payload.get("stream") is not False
                    or payload.get("think") != thinking or payload.get("options") != expected
                    or ("seed" in payload and not self.allow_seeded_requests)):
                raise RuntimeError("The actual GPU inference request differs from the saved model profile.")
        self.last_chat_payload = payload
        self.calls += 1
        row = {"ordinal": self.calls, "utc": datetime.now(timezone.utc).isoformat(),
               "input": payload}
        started = time.perf_counter()
        try:
            reply = super().request(path, payload, timeout, inference)
            row["output"] = wire_response(reply, payload.get("format", {}))
            return reply
        except BaseException as exc:
            row["failure"] = type(exc).__name__
            raise
        finally:
            row["elapsed_seconds"] = round(time.perf_counter() - started, 3)
            self.last_latency_seconds = row["elapsed_seconds"]
            if "output" in row and row["elapsed_seconds"]:
                self.tokens_per_second = round(row["output"].get("eval_count", 0) /
                                               row["elapsed_seconds"], 2)
            append_bounded(self.wire, row, MAX_INFERENCE_TRACE_BYTES, "Inference trace")


class LabGuard(AbsoluteDeadline):
    def __init__(self, cutoff, control, *, owned_process=None):
        super().__init__(cutoff, owned_process=owned_process)
        self.control = control
        self.resource_failure = None

    def abort_resource(self, reason):
        if self.resource_failure is not None:
            return
        self.resource_failure = reason
        self.cancelled.set()
        with self.lock:
            providers = tuple(self.providers)
        for provider in providers:
            try:
                provider.cancel()
            except Exception as exc:
                self.cleanup_errors.append(f"provider cancel: {type(exc).__name__}")
        if self.owned_process is not None and self.owned_process.poll() is None:
            try:
                self.owned_process.terminate()
            except Exception as exc:
                self.cleanup_errors.append(f"owned process: {type(exc).__name__}")

    def check(self):
        if self.resource_failure is not None:
            raise RuntimeError("GPU resource conflict: " + self.resource_failure)
        self.control.check_cancel()
        return super().check()


class GpuMonitor:
    def __init__(self, root, service, guard, baseline_pids=(), baseline_names=None,
                 baseline_created=None):
        self.root, self.service, self.guard = root, service, guard
        self.baseline_pids = frozenset(baseline_pids)
        self.baseline_names = baseline_names or {}
        self.baseline_created = baseline_created or {}
        self.finished = threading.Event()
        self.thread = threading.Thread(target=self.watch, name="test-lab-gpu-monitor", daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def watch(self):
        with (self.root / "resources.jsonl").open("w", encoding="utf-8") as wire:
            while not self.finished.is_set():
                try:
                    sample = gpu_snapshot(owned_pid=self.service.pid,
                                          baseline_pids=self.baseline_pids,
                                          baseline_names=self.baseline_names,
                                          baseline_created=self.baseline_created)
                    sample["utc"] = datetime.now(timezone.utc).isoformat()
                    append_bounded(wire, sample, 8 * 1024 * 1024, "Resource trace")
                except BaseException as exc:
                    self.guard.abort_resource(f"{type(exc).__name__}: {exc}")
                    return
                self.finished.wait(3)

    def __exit__(self, *_):
        self.finished.set()
        self.thread.join(timeout=10)


class Control:
    def __init__(self, root, status, cutoff):
        self.root, self.status, self.cutoff = root, status, cutoff
        self.started_wall = time.monotonic()
        self.last_sample = 0
        self.last_command = None
        self.guard = None

    def command(self):
        try:
            value = json.loads((self.root / "control.json").read_text(encoding="utf-8"))["command"]
        except (OSError, ValueError, KeyError):
            value = None
        if value != self.last_command:
            self.last_command = value
            if value == "resume":
                self.status["state"] = "running"
                write_json(self.root / "status.json", self.status)
        return value

    def check_cancel(self):
        if self.command() == "cancel":
            raise LabStopped("The owner cancelled the experiment.")

    def wait_if_paused(self):
        self.check_cancel()
        while self.command() == "pause":
            if self.guard is not None:
                self.guard.check()
            if self.status.get("state") != "paused":
                self.update(state="paused")
            if time.time() >= self.cutoff:
                raise TimeoutError("The run deadline passed while paused.")
            time.sleep(.15)
            self.check_cancel()
        self.check_cancel()
        if self.guard is not None:
            self.guard.check()

    def before_cycle(self, sim, speed):
        self.wait_if_paused()
        if time.time() >= self.cutoff:
            raise TimeoutError("The run deadline passed before the next decision.")
        if speed == "normal":
            with sim.store.lock:
                state = sim.world(sim.store.db)
            remaining = max(sim.next_due - sim.clock(), state["activity"]["until"] - state["tick"], 0)
            until = time.monotonic() + remaining
            while time.monotonic() < until:
                self.check_cancel()
                if self.guard is not None:
                    self.guard.check()
                if self.command() == "pause":
                    still_due = max(0, until - time.monotonic())
                    self.wait_if_paused()
                    until = time.monotonic() + still_due
                if time.time() >= self.cutoff:
                    raise TimeoutError("The normal-speed run exceeded its deadline.")
                time.sleep(min(.15, max(0, until - time.monotonic())))
            self.wait_if_paused()
            if time.time() >= self.cutoff:
                raise TimeoutError("The normal-speed run exceeded its deadline.")

    def update(self, **fields):
        self.status.update(fields)
        if time.monotonic() - self.last_sample >= 5:
            self.status["resources"] = resources()
            self.last_sample = time.monotonic()
        write_json(self.root / "status.json", self.status)


def prepare(root, config):
    source = root / "fixture.sqlite3"
    if config["fixture"].startswith("saved:"):
        previous = root.parent / config["fixture"].removeprefix("saved:")
        prior_file = previous / "fixture.sqlite3"
        prior_status = json.loads((previous / "status.json").read_text(encoding="utf-8"))
        if prior_status.get("state") != "COMPLETE" or not prior_file.is_file():
            raise RuntimeError("The saved disposable fixture is unavailable.")
        if digest(prior_file) != prior_status.get("fixture_sha256"):
            raise RuntimeError("The saved disposable fixture failed its SHA-256 check.")
        shutil.copy2(prior_file, source)
    elif config["fixture"] == "fresh":
        with closing(Store(source, terrain_seed=404)) as store:
            pass
    else:
        setup_fixture(source, config["fixture"])
    with closing(Store(source, create=False)) as store, store.transaction() as db:
        state = store.state(db)
        state["config"].update(model=config["model"], context=config["context"],
                               tokens=config["tokens"], timeout=240, retries=1, paused=False)
        if config["fixture"] == "fresh":
            from yggdrasil.welcome import startup_parameters
            state["config"]["welcome_letter"] = True
            db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
                       (json.dumps(startup_parameters(True, "home_terminal")),))
        store.save(db, state)
    return source, digest(source)


def export_csv(trace_path, output):
    def safe(value):
        value = str(value)
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
    with trace_path.open(encoding="utf-8") as source, output.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(("event_id", "utc", "tick", "kind", "summary", "details", "display",
                         "correspondence_mode", "mail_available", "mail_unread", "resident_place"))
        for line in source:
            row = json.loads(line)
            offer = row.get("correspondence_offer") or {}
            writer.writerow((row["event_id"], row.get("utc", ""), row["tick"], row["kind"], safe(row["summary"]),
                             safe(json.dumps(row["details"], ensure_ascii=False)),
                             safe(reading_display(row["kind"], row["summary"], row["details"])),
                             offer.get("correspondence_mode", ""), offer.get("mail_available", ""),
                             offer.get("mail_unread", ""), offer.get("place", "")))


def materialize_sable_actions(root):
    """Create run-scoped action views from the durable sealed execution trace."""
    source = root / "sable-evidence" / "private-execution.jsonl"
    names = {"existing_order": (1, "Existing order"), "neutral_order": (2, "Neutral order")}
    files = {}
    counts = {condition: 0 for condition in names}
    try:
        with source.open(encoding="utf-8") as incoming:
            for line in incoming:
                if not line.strip():
                    continue
                attempt = json.loads(line)
                condition = attempt.get("condition")
                if condition not in names:
                    continue
                index, label = names[condition]
                folder = root / f"arm-{index}"
                folder.mkdir(exist_ok=True)
                handle = files.get(condition)
                if handle is None:
                    handle = (folder / "actions.jsonl").open("w", encoding="utf-8")
                    files[condition] = handle
                choice = (attempt.get("response") or {}).get("choice")
                valid = attempt.get("valid") is True
                prefix = choice.partition(":")[0] if isinstance(choice, str) and valid else "invalid_model_response"
                row = {"event_id": counts[condition] + 1,
                       "utc": attempt.get("ended_utc") or attempt.get("started_utc"),
                       "tick": None, "kind": prefix,
                       "summary": choice if valid else "Invalid model response",
                       "details": {"condition": label, "scenario": attempt.get("scenario"),
                                   "pair": (attempt.get("repeat", -1) + 1),
                                   "model_seed": attempt.get("model_seed"),
                                   "valid": valid, "latency_ms": attempt.get("latency_ms"),
                                   "request_sha256": attempt.get("request_sha256")}}
                handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
                handle.flush()
                counts[condition] += 1
    finally:
        for handle in files.values():
            handle.close()
    for condition, (index, _) in names.items():
        folder = root / f"arm-{index}"
        if (folder / "actions.jsonl").is_file():
            export_csv(folder / "actions.jsonl", folder / "actions.csv")
    return counts


def required_gpu_seconds(measured_probe_seconds, requested_decisions):
    if measured_probe_seconds <= 0 or not 1 <= requested_decisions <= 2000:
        raise ValueError("A measured positive latency and bounded decision count are required.")
    return round(max(1.88, measured_probe_seconds) * 1.5 * requested_decisions, 2)


def verify_gpu_residency(client, config, model_digest, root, stage):
    response = client.request("/api/ps", timeout=3)
    models = response.get("models") if isinstance(response, dict) else None
    if not isinstance(models, list) or len(models) != 1 or not isinstance(models[0], dict):
        raise RuntimeError("Owned Ollama did not report exactly one resident model.")
    resident = models[0]
    size = resident.get("size")
    if (resident.get("model", resident.get("name")) != config["model"]
            or resident.get("digest") != model_digest
            or type(size) is not int or size <= 0 or type(resident.get("size_vram")) is not int
            or resident["size_vram"] != size or type(resident.get("context_length")) is not int
            or resident["context_length"] != config["context"]):
        raise RuntimeError("Owned Ollama model, digest, context or full GPU residency differs from the saved profile.")
    record = {"stage": stage, "utc": datetime.now(timezone.utc).isoformat(),
              "model": config["model"], "digest": model_digest, "size": size,
              "size_vram": resident["size_vram"], "context_length": resident["context_length"]}
    with (root / "residency.jsonl").open("a", encoding="utf-8") as wire:
        append_bounded(wire, record, 1024 * 1024, "GPU residency trace")
    return record


def preload_gpu_model(client, config, root):
    """Load the configured local model before asking /api/ps about residency.

    An empty Ollama generate request loads weights without making a resident
    decision. The saved context and generation options are supplied so the
    subsequent /api/ps check inspects the configuration this run will use.
    """
    request = {"model": config["model"], "stream": False, "keep_alive": "2m",
               "options": {"num_ctx": config["context"], "num_predict": config["tokens"],
                           "temperature": config["temperature"]}}
    started = time.perf_counter()
    response = client.request("/api/generate", request, timeout=300, inference=True)
    if not isinstance(response, dict) or response.get("done") is not True:
        raise RuntimeError("Owned Ollama did not confirm that the configured model loaded.")
    if response.get("model") not in (None, config["model"]):
        raise RuntimeError("Owned Ollama loaded a different model than the saved profile.")
    record = {"utc": datetime.now(timezone.utc).isoformat(), "model": config["model"],
              "options": request["options"], "elapsed_seconds": round(time.perf_counter() - started, 3),
              "load_duration_ns": response.get("load_duration")}
    write_json(root / "model-load.json", record)
    return record


def gpu_release_receipt(clearance, *, stopped, lease_released, error=None, now=None,
                        synthetic=False):
    when = time.time() if now is None else now
    remaining = (None if synthetic or not clearance or "end_utc" not in clearance else
                 utc_value(clearance["end_utc"]).timestamp() - when)
    return {"owned_process_stopped": stopped, "host_lease_released": lease_released,
            "error": error, "seconds_before_window_end": round(remaining, 3)
            if remaining is not None else None,
            "within_approved_window": remaining > 0 if remaining is not None else None,
            "mode": ("single_use_owner_receipt" if clearance and
                     clearance.get("authorization") == "local_authenticated_admin_start" else
                     "legacy_clearance" if clearance else "unauthorized"),
            "utc": datetime.fromtimestamp(when, timezone.utc).isoformat()}


def measured_gpu_forecast(root, source, config, listen_port, cutoff):
    """Sample the exact first-arm observation on a throwaway copy without committing its choice."""
    probe_world = root / "preflight.sqlite3"
    shutil.copy2(source, probe_world)
    with closing(Store(probe_world, create=False)) as store, store.transaction() as db:
        state = store.state(db)
        state["config"]["cognitive"] = config["arms"][0]["cognitive"]
        store.save(db, state)
    try:
        with closing(Store(probe_world, create=False)) as store, (root / "preflight-inference.jsonl").open(
                "w", encoding="utf-8") as wire:
            provider = LabOllama(listen_port, config, wire)
            sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True,
                             opportunities_enabled=config["arms"][0]["opportunities"])
            try:
                sim.advance_to_ready()
                with sim.condition, store.transaction() as db:
                    state = sim.world(db)
                    model_config, choices, observation, *_ = sim.prepare_decision(db, state)
                provider.complete(SYSTEM, observation, schema(choices), model_config)
                latency = provider.last_latency_seconds
            finally:
                sim.busy = False
                sim.stop()
        if latency is None or latency <= 0:
            raise RuntimeError("The model preflight returned no measurable inference latency.")
        # 1.88 s/action is the prior 400-decision matched GPU observation.
        # A 50% margin covers this single probe's short fresh-awakening answer.
        total = len(config["arms"]) * config["decisions"]
        forecast = required_gpu_seconds(latency, total)
        result = {"measured_probe_seconds": latency, "historical_floor_seconds": 1.88,
                  "margin_factor": 1.5, "requested_decisions": total,
                  "forecast_seconds": forecast, "remaining_before_cutoff_seconds": round(cutoff - time.time(), 2),
                  "probe_choice_not_committed": True}
        write_json(root / "forecast.json", result)
        if forecast > cutoff - time.time():
            raise TimeoutError("Measured GPU forecast cannot finish with the 120-second restoration margin.")
        return result
    finally:
        probe_world.unlink(missing_ok=True)
        probe_world.with_suffix(".sqlite3.lock").unlink(missing_ok=True)


def run_arm(root, index, arm, source, source_hash, config, control, guard, provider):
    folder = root / f"arm-{index}"
    folder.mkdir()
    world = folder / "world.sqlite3"
    shutil.copy2(source, world)
    if digest(world) != source_hash:
        raise RuntimeError("The arm did not start from the identical sealed fixture.")
    with closing(Store(world, create=False)) as store, store.transaction() as db:
        state = store.state(db)
        state["config"]["cognitive"] = arm["cognitive"]
        state["config"]["behavior"] = {"version": 1, "journal_limit": arm.get("journal_limit")}
        state["config"]["correspondence"] = arm["correspondence"]
        if config["fixture"] == "fresh":
            from yggdrasil.welcome import startup_parameters
            db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
                       (json.dumps(startup_parameters(True, arm["correspondence"])),))
        store.save(db, state)
        after = db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
    trace_path = folder / "actions.jsonl"
    started = time.monotonic()
    problem = None
    completed = None
    blocked_journal_opportunities = []
    pending_policy = {}
    final_policy = None
    correspondence = {"available_decisions": 0, "messages_sent": 0, "replies_read": 0,
                      "first_contact_decision": None, "decisions_before_first_contact": None,
                      "locations": [], "refusals": []}
    with closing(Store(world, create=False)) as store, trace_path.open("w", encoding="utf-8") as trace:
        sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True,
                         opportunities_enabled=arm["opportunities"], decision_guard=guard)
        start_tick = sim.tick()
        try:
            def on_action(row):
                row["display"] = reading_display(row["kind"], row["summary"], row["details"])
                row["correspondence_offer"] = {key: pending_policy.get(key) for key in
                                               ("correspondence_mode", "mail_available", "mail_unread", "place")}
                if pending_policy.get("mail_available"):
                    correspondence["available_decisions"] += 1
                if row["kind"] in {"mail_send", "mail_reply", "mail_read"}:
                    correspondence["locations"].append({"event_id": row["event_id"], "kind": row["kind"],
                                                         "place": row["details"].get("place")})
                    if row["kind"] == "mail_read":
                        correspondence["replies_read"] += 1
                    else:
                        correspondence["messages_sent"] += 1
                        if correspondence["first_contact_decision"] is None:
                            correspondence["first_contact_decision"] = on_action.count + 1
                            correspondence["decisions_before_first_contact"] = on_action.count
                if pending_policy.get("remaining") == 0:
                    blocked_journal_opportunities.append({"world_tick": pending_policy["world_tick"],
                        "next_tick": pending_policy["next_tick"], "selected_action": row["kind"],
                        "event_id": row["event_id"]})
                row["journal_policy"] = pending_policy.copy()
                append_bounded(trace, row, MAX_ACTION_TRACE_BYTES, "Action trace")
                count = on_action.count = on_action.count + 1
                elapsed = time.monotonic() - started
                remaining_actions = config["decisions"] - count + (len(config["arms"]) - index) * config["decisions"]
                control.update(state="running", current_arm=index, resident_activity=row["display"],
                               completed=count, requested=config["decisions"],
                               wall_seconds=round(time.monotonic() - control.started_wall, 2),
                               simulated_seconds=round(sum(a.get("simulated_seconds") or 0 for a in control.status["arms"])
                                                       + sim.tick() - start_tick, 2),
                               inference_seconds=round(sim.controlled_inference_seconds, 2),
                               estimated_remaining_seconds=round(elapsed / count * remaining_actions, 1),
                               last_latency_seconds=getattr(provider, "last_latency_seconds", None),
                               tokens_per_second=getattr(provider, "tokens_per_second", None),
                               last_action={key: row[key] for key in ("event_id", "kind", "summary", "display")},
                               journal_policy=pending_policy.copy(),
                               blocked_journal_opportunities=len(blocked_journal_opportunities))
                if config["device"] == "gpu" and not control.status.get("synthetic_gpu_mock_transport"):
                    total_done = sum(a["qualified"] for a in control.status["arms"]) + count
                    remaining = len(config["arms"]) * config["decisions"] - total_done
                    if total_done >= 10 and remaining:
                        forecast = round(max(1.88, (time.monotonic() - control.started_wall) / total_done)
                                         * 1.25 * remaining, 2)
                        control.update(forecast_remaining_seconds=forecast)
            on_action.count = 0
            def before_cycle(current):
                control.before_cycle(current, config["speed"])
                with current.store.lock:
                    current_state = current.store.state(current.store.db)
                    identity = current_state["identity"]
                    usage = (journal_allowance(current.store.db, current_state, identity["id"])
                             if identity else {"limit": arm.get("journal_limit"), "used": 0,
                                               "remaining": None, "next_tick": None})
                    pending_policy.clear()
                    pending_policy.update(usage, world_tick=current_state["tick"])
                    from yggdrasil import mail
                    pending_policy.update(correspondence_mode=mail.mode(current_state),
                                          mail_available=bool(identity and mail.available(current_state)),
                                          mail_unread=mail.unread(current.store.db, identity["id"]) if identity else 0,
                                          place=current_state["place"])
            completed = run_until_actions(sim, target=config["decisions"], lab_target=True,
                                          wall_limit=max(1, control.cutoff - time.time()),
                                          simulated_limit=config["decisions"] * 3600,
                                          max_cycles=config["decisions"] * 3,
                                          before_cycle=before_cycle,
                                          on_action=on_action)
        except BaseException as exc:
            problem = exc
        finally:
            with store.lock:
                current_state = store.state(store.db)
                identity = current_state["identity"]
                if identity:
                    final_policy = journal_allowance(store.db, current_state, identity["id"])
            sim.stop()
    actual, traced, recovered = reconcile_action_trace(world, trace_path, after)
    with closing(Store(world, create=False)) as inspected:
        for row in inspected.db.execute("SELECT summary,details FROM events WHERE id>? AND kind='rejected'", (after,)):
            details = json.loads(row["details"])
            if str(details.get("selected_action") or "").partition(":")[0] in {"mail_send", "mail_read", "mail_reply"}:
                correspondence["refusals"].append({"action": details["selected_action"], "reason": row["summary"]})
    pair_set = set(actual)
    admitted = {row["decision_id"] for row in guard.admissions if row["seconds_from_cutoff"] < 0}
    precommits = {row["decision_id"] for row in guard.precommit_checks if row["seconds_from_cutoff"] < 0}
    observed = {(row["event_id"], row["decision_id"]) for row in guard.commit_observations
                if not row["late"] and row["seconds_from_cutoff"] < 0}
    qualified = sum(1 for event, decision in actual if decision in admitted and decision in precommits
                    and (event, decision) in observed)
    valid = (actual == traced and len(pair_set) == len(actual) and len(actual) == qualified and
             len({decision for _, decision in actual}) == len(actual) and
             len(actual) <= config["decisions"])
    outcome = {
        "arm": arm["name"], "index": index, "config": arm, "fixture_sha256": source_hash,
        "durable": len(actual), "qualified": qualified, "trace_actions": len(traced),
        "recovered_trace_actions": recovered, "attempted_requests": provider.calls,
        "unqualified_durable": len(actual) - qualified, "accounting_match": valid,
        "late_events": [event for event, decision in guard.late_commit_pairs if (event, decision) in pair_set],
        "measure": measure(world, after=after),
        "journal_policy": final_policy, "blocked_journal_opportunities": blocked_journal_opportunities,
        "correspondence": correspondence,
        "wall_seconds": round(time.monotonic() - started, 3),
        "simulated_seconds": completed["simulated_seconds"] if completed else round(sim.tick() - start_tick, 3),
        "disposition": "COMPLETE" if problem is None and valid and qualified == config["decisions"] else "BLOCKED",
    }
    if problem is not None:
        outcome["error"] = f"{type(problem).__name__}: {problem}"
        if isinstance(problem, LabStopped):
            outcome["disposition"] = "CANCELLED"
    write_json(folder / "result.json", outcome)
    export_csv(trace_path, folder / "actions.csv")
    return outcome


def report(root, config, status):
    if "sable_bundle_id" in config:
        result = status.get("sable_result") or {}
        lines = [f"# Test Lab: {config['name']}", "", f"State: {status['state']}",
                 "Experiment: sealed matched Sable neutral-action-order requests",
                 f"Bundle ID: `{config['sable_bundle_id']}`",
                 f"Window end (UTC): `{config.get('sable_window_end_utc', 'unavailable')}`",
                 f"Device/model: {config['device']} / {config['model']}",
                 f"Profile: context {config['context']}, output {config['tokens']}, "
                 f"temperature {config['temperature']}, thinking {config['thinking']}",
                 "Prepared observations are evaluated directly; no world simulation time is advanced.", "",
                 "| Presentation condition | Responses | Valid choices | Invalid responses | Total reading |",
                 "| --- | ---: | ---: | ---: | ---: |"]
        for condition, label in (("existing_order", "Existing order"), ("neutral_order", "Neutral order")):
            item = result.get("actions", {}).get(condition, {})
            categories = item.get("categories", {})
            lines.append(f"| {label} | {item.get('accepted', 0) + item.get('invalid', 0)} | "
                         f"{item.get('accepted', 0)} | {item.get('invalid', 0)} | "
                         f"{item.get('total_reading', 0)} |")
        effects = result.get("paired_category_effects", {}).get("overall", {})
        lines.extend(("", "Paired risk difference is neutral order minus existing order, in percentage points.",
                      "| Category | Difference (pp) | 95% percentile interval (pp) |", "| --- | ---: | ---: |"))
        for category, effect in effects.items():
            difference = effect.get("risk_difference_percentage_points")
            interval = effect.get("percentile_95_ci_percentage_points")
            lines.append(f"| {category} | {difference if difference is not None else 'Unavailable'} | "
                         f"{interval if interval is not None else 'Unavailable'} |")
        lines.extend(("", f"Accepted {result.get('accepted', 0)} / 96 requests; "
                      f"complete pairs {result.get('paired_category_effects', {}).get('complete_pairs', 0)}; "
                      f"seed clusters {result.get('paired_category_effects', {}).get('seed_cluster_count', 0)}.",
                      "Observed choices are model outputs for sealed disposable observations; they are not executed world actions.",
                      "No candidate is installed or activated by this run.", ""))
        (root / "report.md").write_text("\n".join(lines), encoding="utf-8")
        return
    lines = [f"# Test Lab: {config['name']}", "", f"State: {status['state']}",
             f"Fixture SHA-256: `{status.get('fixture_sha256', 'unavailable')}`",
             f"Device/model: {config['device']} / {config['model']}",
             f"Profile: context {config['context']}, output {config['tokens']}, temperature {config['temperature']}, "
             f"thinking {config['thinking']}, speed {config['speed']}", "",
             "| Arm | Correspondence | Available decisions | Sent | Replies read | First contact decision | Refusals | Qualified | Journals | Moves |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for arm in status.get("arms", []):
        metric = arm["measure"]
        policy = arm.get("journal_policy") or {}
        contact = arm.get("correspondence") or {}
        lines.append(f"| {arm['arm']} | {arm['config'].get('correspondence', 'home_terminal')} | "
                     f"{contact.get('available_decisions', 0)} | {contact.get('messages_sent', 0)} | "
                     f"{contact.get('replies_read', 0)} | {contact.get('first_contact_decision') or 'None'} | "
                     f"{len(contact.get('refusals', []))} | {arm['qualified']} | "
                     f"{metric['kinds'].get('reflect', 0)} | {metric['kinds'].get('move', 0)} |")
    lines.extend(("", "| Arm | Journal limit/hour | Used | Blocked journal offers | Durable | Distinct passages | Environment interactions |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"))
    for arm in status.get("arms", []):
        policy = arm.get("journal_policy") or {}
        metric = arm["measure"]
        lines.append(f"| {arm['arm']} | {policy.get('limit') if policy.get('limit') is not None else 'Unlimited'} | "
                     f"{policy.get('used', 'Unavailable')} | {len(arm.get('blocked_journal_opportunities', []))} | "
                     f"{arm['durable']} | {metric['distinct_local_passages']} | "
                     f"{metric['unique_environment_interactions']} |")
    lines.extend(("", "Mock inference is a functional fixture, not evidence of autonomous behavior."
                  if config["device"] == "mock" or status.get("synthetic_gpu_mock_transport") else
                  "A single comparison is diagnostic evidence, not production qualification.", ""))
    (root / "report.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    root = Path(sys.argv[1]).resolve()
    configured_root = os.environ.get("YGG_TEST_LAB_ROOT")
    if configured_root is not None and Path(configured_root).resolve() != root.parent.parent.resolve():
        raise ValueError("Test Lab worker root does not match the backend-configured root.")
    synthetic_gpu = (os.environ.get("YGG_TEST_LAB_SYNTHETIC_GPU") == "1" and
                     os.environ.get("YGG_TEST_LAB_MOCK") == "1")
    config = validate_config(json.loads((root / "config.json").read_text(encoding="utf-8")),
                             mock_enabled=os.environ.get("YGG_TEST_LAB_MOCK") == "1")
    launch_path = root / "launch.json"
    if not launch_path.is_file():
        raise ValueError("Test Lab worker must be launched by the backend for this exact run and configuration.")
    launch = json.loads(launch_path.read_text(encoding="utf-8"))
    token = os.environ.get("YGG_TEST_LAB_LAUNCH_TOKEN", "")
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    expected_config_hash = hashlib.sha256(json.dumps(
        config, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    if (not token or not secrets.compare_digest(token_hash, launch.get("token_sha256", ""))
            or launch.get("run_id") != root.name or launch.get("config_sha256") != expected_config_hash):
        raise ValueError("Test Lab worker must be launched by the backend for this exact run and configuration.")
    gpu_lease = None
    gpu_baseline = None
    clearance = None
    sealed_sable = "sable_bundle_id" in config
    status = {"state": "starting", "began_utc": datetime.now(timezone.utc).isoformat(),
              "config": config, "arms": [], "completed": 0,
              "requested": 96 if sealed_sable else config["decisions"],
              "experiment_kind": "sable_neutral_action_order" if sealed_sable else "simulation"}
    if synthetic_gpu:
        status["synthetic_gpu_mock_transport"] = True
    cutoff = time.time() + (600 if config["device"] == "mock" else 4 * 3600)
    if sealed_sable:
        cutoff = min(cutoff, utc_value(config["sable_window_end_utc"]).timestamp())
    control = Control(root, status, cutoff)
    lease = None
    try:
        if config["device"] == "gpu":
            clearance_path = root / "clearance.json"
            if not clearance_path.is_file():
                raise ValueError("Single-use local GPU owner receipt is missing; Start through the local Administrator session.")
            clearance = json.loads(clearance_path.read_text(encoding="utf-8"))
            verify_local_start_receipt(Path(os.environ["YGG_TEST_LAB_ROOT"]), clearance,
                                       config=config, config_id=launch.get("config_id"),
                                       run_id=launch.get("run_id"), request_id=launch.get("request_id"))
            if sealed_sable:
                verified_sable_bundle(Path(os.environ["YGG_TEST_LAB_ROOT"]), config["sable_bundle_id"])
            with (root / "gpu-started").open("x", encoding="ascii") as started:
                started.write("single-use owner receipt\n")
            gpu_lease = FileLease(Path(tempfile.gettempdir()) / "brokkr-yggdrasil-gpu.lock")
            if not synthetic_gpu:
                gpu_baseline = stable_gpu_baseline()
                write_json(root / "gpu_baseline.json", gpu_baseline)
        lease = FileLease(root.parent.parent / "worker.lock")
        worker_process = psutil.Process(os.getpid())
        owner_path = root.parent.parent / "worker-owner.json"
        write_json(owner_path, {"run_id": root.name, "pid": os.getpid(),
                                "created_at": worker_process.create_time()})
        (root / "worker-ready").write_text("ready\n", encoding="ascii")
    except BaseException as exc:
        status.update(state="BLOCKED", error=f"{type(exc).__name__}: {exc}",
                      ended_utc=datetime.now(timezone.utc).isoformat())
        if lease is not None:
            lease.close()
        if gpu_lease is not None:
            gpu_lease.close()
        if config["device"] == "gpu":
            status["gpu_release"] = gpu_release_receipt(
                clearance, stopped=True, lease_released=True, synthetic=synthetic_gpu)
            write_json(root / "release.json", status["gpu_release"])
        write_json(root / "status.json", status)
        write_json(root / "results.json", status)
        report(root, config, status)
        seal(root)
        return 1
    source = None
    owned_service = None
    try:
        project = Path(__file__).resolve().parents[1]
        source_files = [Path(__file__), *(project / "yggdrasil" / name for name in (
            "simulation.py", "test_lab.py", "test_lab_clearance.py", "inference.py",
            "actions.py", "cognitive.py")), project / "tools" / "sable_neutral_bundle_runner.py",
            Path(__file__).resolve().parent / "mimir_accelerated.py", project / "web" / "test-lab.js",
            project / "web" / "test-lab-standalone.js", project / "web" / "test-lab-console.js"]
        write_json(root / "source_receipt.json", {str(path.relative_to(Path(__file__).resolve().parents[1])):
                                                   digest(path) for path in source_files})
        control.update(config_sha256=config_hash(config), source_sha256=digest(Path(__file__)))
        control.update(gpu_start_mode="single_use_owner_receipt" if config["device"] == "gpu" else None)
        if sealed_sable:
            bundle_path, bundle_summary, bundle_rows = verified_sable_bundle(
                Path(os.environ["YGG_TEST_LAB_ROOT"]), config["sable_bundle_id"])
            source = None
            source_hash = bundle_summary["source_snapshot_sha256"]
        else:
            source, source_hash = prepare(root, config)
        control.update(fixture_sha256=source_hash)
        @contextmanager
        def inference_service():
            if config["device"] == "mock" or synthetic_gpu:
                yield None, None, "mock"
            else:
                if psutil.virtual_memory().available < 24 * 1024**3:
                    raise RuntimeError("Available RAM is below the 24 GiB safety floor.")
                with QualificationJob(cpu_limit_percent=25 if config["device"] == "cpu" else None) as job:
                    with isolated_ollama(job, root, port(), cpu_only=config["device"] == "cpu",
                                         model=config["model"]) as (client, service, version):
                        nonlocal owned_service
                        owned_service = service
                        yield client, service, version
        with inference_service() as (client, service, version):
            model_digest = None
            if client is not None:
                tags = client.request("/api/tags", timeout=3)["models"]
                selected = next((item for item in tags if item.get("name") == config["model"]), None)
                if selected is None or not selected.get("digest"):
                    raise RuntimeError("The selected local model digest could not be verified.")
                model_digest = selected["digest"]
            write_json(root / "profile.json", {"model": config["model"], "model_digest": model_digest,
                                               "ollama_version": version, "context": config["context"],
                                               "tokens": config["tokens"], "temperature": config["temperature"],
                                               "thinking": config["thinking"], "device": config["device"],
                                               "synthetic_gpu_mock_transport": synthetic_gpu})
            control.update(state="running", ollama_version=version,
                           model_digest=model_digest,
                           owned_ollama_pid=service.pid if service else None)
            with LabGuard(cutoff, control, owned_process=service) as guard, (
                    GpuMonitor(root, service, guard, gpu_baseline["compute_pids"],
                               gpu_baseline["compute_names"], gpu_baseline["compute_created"])
                    if config["device"] == "gpu" and not synthetic_gpu else nullcontext()):
                control.guard = guard
                if config["device"] == "gpu" and not synthetic_gpu:
                    guard.add(client)
                    control.update(activity="Loading configured local model")
                    control.update(model_load=preload_gpu_model(client, config, root))
                    guard.check()
                    control.update(gpu_residency=verify_gpu_residency(
                        client, config, model_digest, root, "preflight"))
                if sealed_sable:
                    if client is None:
                        raise RuntimeError("Sealed Sable execution requires the verified local Ollama service.")
                    condition_names = {"existing_order": "Existing order", "neutral_order": "Neutral order"}
                    progress = {condition: {"responses": 0, "accepted": 0, "invalid": 0}
                                for condition in condition_names}
                    with (root / "sable-inference.jsonl").open("w", encoding="utf-8") as wire:
                        provider = LabOllama(client.port, config, wire, allow_seeded_requests=True)
                        guard.add(provider)

                        def sable_progress(ordinal, total, row, attempt):
                            condition = row["condition"]
                            item = progress[condition]
                            item["responses"] += 1
                            if attempt.get("valid"):
                                item["accepted"] += 1
                            elif "valid" in attempt:
                                item["invalid"] += 1
                            action = (attempt.get("response") or {}).get("choice")
                            control.update(state="running", current_arm=1 if condition == "existing_order" else 2,
                                           completed=sum(value["accepted"] for value in progress.values()),
                                           requested=96, response_count=ordinal, sable_progress=progress,
                                           resident_activity=(f"Sealed request · {row['scenario']} state · "
                                                              f"pair {row['repeat'] + 1}/8 · {condition_names[condition]}"),
                                           last_latency_seconds=provider.last_latency_seconds,
                                           tokens_per_second=provider.tokens_per_second,
                                           last_action=({"summary": action, "choice": action,
                                                         "scenario": row["scenario"],
                                                         "condition": condition} if action else None))

                        result = execute_bundle(
                            bundle_path, root / "sable-evidence", provider=provider, guard=guard,
                            cutoff_epoch=cutoff, permitted_output_root=root,
                            before_request=control.wait_if_paused, on_progress=sable_progress,
                            require_approved=True)
                    materialized_counts = materialize_sable_actions(root)
                    status["sable_result"] = result
                    status["sable_materialized_responses"] = materialized_counts
                    status["sable_progress"] = progress
                    status["sable_bundle_sha256"] = config["sable_bundle_id"]
                    status["completed"] = result["accepted"]
                    status["response_count"] = result["accepted"] + result["invalid_responses"]
                    status["requested"] = 96
                    for index, condition in enumerate(("existing_order", "neutral_order"), 1):
                        actions = result["actions"][condition]
                        arm = {"arm": condition_names[condition], "index": index,
                               "config": config["arms"][index - 1],
                               "qualified": actions["accepted"],
                               "durable": actions["accepted"] + actions["invalid"],
                               "wall_seconds": None, "simulated_seconds": None,
                               "actions": actions, "measure": {},
                               "disposition": ("COMPLETE" if actions["accepted"] + actions["invalid"] == 48
                                               else "BLOCKED")}
                        status["arms"].append(arm)
                    control.update(arms=status["arms"], current_arm=None,
                                   resident_activity="Sealed paired action-order run finished",
                                   sable_result=result, sable_progress=progress,
                                   response_count=status["response_count"])
                    if result["state"] != "COMPLETE":
                        raise RuntimeError(result.get("error", "The sealed Sable comparison did not complete."))
                else:
                    for index, arm in enumerate(config["arms"], 1):
                        control.check_cancel()
                        guard.check()
                        if config["device"] == "gpu" and not synthetic_gpu:
                            present = next((item for item in client.request("/api/tags", timeout=3)["models"]
                                            if item.get("name") == config["model"]), None)
                            if present is None or present.get("digest") != model_digest:
                                raise RuntimeError("The installed model digest changed during the GPU comparison.")
                            control.update(gpu_residency=verify_gpu_residency(
                                client, config, model_digest, root, f"arm-{index}-start"))
                        with (root / f"arm-{index}-inference.jsonl").open("w", encoding="utf-8") as wire:
                            provider = FixtureInference(wire) if client is None else LabOllama(client.port, config, wire)
                            guard.add(provider)
                            result = run_arm(root, index, arm, source, source_hash, config, control, guard, provider)
                        shutil.move(root / f"arm-{index}-inference.jsonl",
                                    root / f"arm-{index}" / "inference.jsonl")
                        status["arms"].append(result)
                        guard.check()
                        if config["device"] == "gpu" and not synthetic_gpu:
                            control.update(gpu_residency=verify_gpu_residency(
                                client, config, model_digest, root, f"arm-{index}-end"))
                        if index < len(config["arms"]):
                            control.update(state="running", completed=0, current_arm=index + 1)
                        if result["disposition"] != "COMPLETE":
                            if result["disposition"] == "CANCELLED":
                                raise LabStopped(result.get("error", "An arm was cancelled."))
                            raise RuntimeError(result.get("error", "An arm failed validation or missed its target."))
                guard.check()
                if config["device"] == "gpu" and not synthetic_gpu:
                    control.update(gpu_residency=verify_gpu_residency(
                        client, config, model_digest, root, "final"))
        status["state"] = "COMPLETE"
    except BaseException as exc:
        status["state"] = "CANCELLED" if isinstance(exc, LabStopped) else "BLOCKED"
        status["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if gpu_lease is not None:
            release_error = None
            lease_released = False
            try:
                if owned_service is not None:
                    until = time.monotonic() + 2
                    while owned_service.poll() is None and time.monotonic() < until:
                        time.sleep(.05)
                    if owned_service.poll() is None:
                        owned_service.terminate()
                        owned_service.wait(timeout=2)
            except (OSError, subprocess.SubprocessError) as exc:
                release_error = f"{type(exc).__name__}: {exc}"
                status["state"] = "BLOCKED"
                status["error"] = "Owned GPU process release failed: " + release_error
            finally:
                try:
                    gpu_lease.close()
                    lease_released = True
                except OSError as exc:
                    release_error = f"{type(exc).__name__}: {exc}"
            stopped = owned_service is None or owned_service.poll() is not None
            status["gpu_release"] = gpu_release_receipt(
                clearance, stopped=stopped, lease_released=lease_released,
                error=release_error, synthetic=synthetic_gpu)
            if not stopped or not lease_released:
                status["state"] = "BLOCKED"
                status["error"] = "GPU process release or shared lease release could not be verified."
            write_json(root / "release.json", status["gpu_release"])
        status["wall_seconds"] = round(time.monotonic() - control.started_wall, 3)
        status["simulated_seconds"] = round(sum(a.get("simulated_seconds") or 0 for a in status["arms"]), 3)
        status["ended_utc"] = datetime.now(timezone.utc).isoformat()
        if source and source.is_file():
            status["fixture_sha256"] = digest(source)
        write_json(root / "results.json", status)
        report(root, config, status)
        control.update(**status)
        seal(root)
        try:
            owner = json.loads(owner_path.read_text(encoding="utf-8"))
            if owner.get("run_id") == root.name and owner.get("pid") == os.getpid():
                owner_path.unlink()
        except (OSError, ValueError, TypeError):
            pass
    lease.close()
    return 0 if status["state"] == "COMPLETE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
