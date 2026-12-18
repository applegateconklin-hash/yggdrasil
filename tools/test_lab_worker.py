"""One isolated Test Lab run; all actions come from the controlled simulation."""

import csv
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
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
from yggdrasil.simulation import Simulation
from yggdrasil.store import FileLease, Store
from yggdrasil.test_lab import validate_config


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
    temporary.replace(path)


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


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
    def __init__(self, listen_port, config, wire):
        super().__init__(listen_port, cpu_threads=config["cpu_threads"] if config["device"] == "cpu" else None)
        self.config, self.wire = config, wire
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

    def check(self):
        self.control.check_cancel()
        return super().check()


class Control:
    def __init__(self, root, status, cutoff):
        self.root, self.status, self.cutoff = root, status, cutoff
        self.started_wall = time.monotonic()
        self.last_sample = 0
        self.last_command = None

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
            if self.status.get("state") != "paused":
                self.update(state="paused")
            if time.time() >= self.cutoff:
                raise TimeoutError("The run deadline passed while paused.")
            time.sleep(.15)
            self.check_cancel()
        self.check_cancel()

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
        store.save(db, state)
    return source, digest(source)


def export_csv(trace_path, output):
    def safe(value):
        value = str(value)
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value
    with trace_path.open(encoding="utf-8") as source, output.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(("event_id", "tick", "kind", "summary", "details"))
        for line in source:
            row = json.loads(line)
            writer.writerow((row["event_id"], row["tick"], row["kind"], safe(row["summary"]),
                             safe(json.dumps(row["details"], ensure_ascii=False))))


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
        store.save(db, state)
        after = db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
    trace_path = folder / "actions.jsonl"
    started = time.monotonic()
    problem = None
    completed = None
    with closing(Store(world, create=False)) as store, trace_path.open("w", encoding="utf-8") as trace:
        sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True,
                         opportunities_enabled=arm["opportunities"], decision_guard=guard)
        start_tick = sim.tick()
        try:
            def on_action(row):
                append_bounded(trace, row, MAX_ACTION_TRACE_BYTES, "Action trace")
                count = on_action.count = on_action.count + 1
                elapsed = time.monotonic() - started
                remaining_actions = config["decisions"] - count + (len(config["arms"]) - index) * config["decisions"]
                control.update(state="running", current_arm=index, resident_activity=row["summary"],
                               completed=count, requested=config["decisions"],
                               wall_seconds=round(time.monotonic() - control.started_wall, 2),
                               simulated_seconds=round(sum(a.get("simulated_seconds") or 0 for a in control.status["arms"])
                                                       + sim.tick() - start_tick, 2),
                               inference_seconds=round(sim.controlled_inference_seconds, 2),
                               estimated_remaining_seconds=round(elapsed / count * remaining_actions, 1),
                               last_latency_seconds=getattr(provider, "last_latency_seconds", None),
                               tokens_per_second=getattr(provider, "tokens_per_second", None),
                               last_action={key: row[key] for key in ("event_id", "kind", "summary")})
            on_action.count = 0
            completed = run_until_actions(sim, target=config["decisions"], lab_target=True,
                                          wall_limit=max(1, control.cutoff - time.time()),
                                          simulated_limit=config["decisions"] * 3600,
                                          max_cycles=config["decisions"] * 3,
                                          before_cycle=lambda current: control.before_cycle(current, config["speed"]),
                                          on_action=on_action)
        except BaseException as exc:
            problem = exc
        finally:
            sim.stop()
    actual, traced, recovered = reconcile_action_trace(world, trace_path, after)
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
    lines = [f"# Test Lab: {config['name']}", "", f"State: {status['state']}",
             f"Fixture SHA-256: `{status.get('fixture_sha256', 'unavailable')}`",
             f"Device/model: {config['device']} / {config['model']}",
             f"Profile: context {config['context']}, output {config['tokens']}, temperature {config['temperature']}, "
             f"thinking {config['thinking']}, speed {config['speed']}", "",
             "| Arm | Qualified | Durable | Journals | Moves | Distinct passages | Environment interactions |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for arm in status.get("arms", []):
        metric = arm["measure"]
        lines.append(f"| {arm['arm']} | {arm['qualified']} | {arm['durable']} | "
                     f"{metric['kinds'].get('reflect', 0)} | {metric['kinds'].get('move', 0)} | "
                     f"{metric['distinct_local_passages']} | {metric['unique_environment_interactions']} |")
    lines.extend(("", "Mock inference is a functional fixture, not evidence of autonomous behavior."
                  if config["device"] == "mock" else
                  "A single comparison is diagnostic evidence, not production qualification.", ""))
    (root / "report.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    root = Path(sys.argv[1]).resolve()
    config = validate_config(json.loads((root / "config.json").read_text(encoding="utf-8")),
                             mock_enabled=os.environ.get("YGG_TEST_LAB_MOCK") == "1")
    if config["device"] == "gpu":
        raise ValueError("GPU Test Lab execution is disabled until worker-level clearance is approved.")
    lease = FileLease(root.parent.parent / "worker.lock")
    (root / "worker-ready").write_text("ready\n", encoding="ascii")
    status = {"state": "starting", "began_utc": datetime.now(timezone.utc).isoformat(),
              "config": config, "arms": [], "completed": 0, "requested": config["decisions"]}
    cutoff = time.time() + (600 if config["device"] == "mock" else 4 * 3600)
    control = Control(root, status, cutoff)
    source = None
    try:
        source, source_hash = prepare(root, config)
        control.update(fixture_sha256=source_hash)
        @contextmanager
        def inference_service():
            if config["device"] == "mock":
                yield None, None, "mock"
            else:
                if config["device"] == "gpu" and Ollama().request("/api/ps", timeout=3)["models"]:
                    raise RuntimeError("The primary Ollama endpoint has a loaded model.")
                if psutil.virtual_memory().available < 24 * 1024**3:
                    raise RuntimeError("Available RAM is below the 24 GiB safety floor.")
                with QualificationJob(cpu_limit_percent=25 if config["device"] == "cpu" else None) as job:
                    with isolated_ollama(job, root, port(), cpu_only=config["device"] == "cpu",
                                         model=config["model"]) as (client, service, version):
                        yield client, service, version
        with inference_service() as (client, service, version):
            model_digest = None
            if client is not None:
                tags = client.request("/api/tags", timeout=3)["models"]
                selected = next((item for item in tags if item.get("name") == config["model"]), None)
                if selected is None or not selected.get("digest"):
                    raise RuntimeError("The selected local model digest could not be verified.")
                model_digest = selected["digest"]
            control.update(state="running", ollama_version=version,
                           model_digest=model_digest,
                           owned_ollama_pid=service.pid if service else None)
            with LabGuard(cutoff, control, owned_process=service) as guard:
                for index, arm in enumerate(config["arms"], 1):
                    control.check_cancel()
                    with (root / f"arm-{index}-inference.jsonl").open("w", encoding="utf-8") as wire:
                        provider = FixtureInference(wire) if client is None else LabOllama(client.port, config, wire)
                        guard.add(provider)
                        result = run_arm(root, index, arm, source, source_hash, config, control, guard, provider)
                    shutil.move(root / f"arm-{index}-inference.jsonl",
                                root / f"arm-{index}" / "inference.jsonl")
                    status["arms"].append(result)
                    if index < len(config["arms"]):
                        control.update(state="running", completed=0, current_arm=index + 1)
                    if result["disposition"] != "COMPLETE":
                        if result["disposition"] == "CANCELLED":
                            raise LabStopped(result.get("error", "An arm was cancelled."))
                        raise RuntimeError(result.get("error", "An arm failed validation or missed its target."))
        status["state"] = "COMPLETE"
    except BaseException as exc:
        status["state"] = "CANCELLED" if isinstance(exc, LabStopped) else "BLOCKED"
        status["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        status["wall_seconds"] = round(time.monotonic() - control.started_wall, 3)
        status["simulated_seconds"] = round(sum(a.get("simulated_seconds") or 0 for a in status["arms"]), 3)
        status["ended_utc"] = datetime.now(timezone.utc).isoformat()
        if source and source.is_file():
            status["fixture_sha256"] = digest(source)
        write_json(root / "results.json", status)
        report(root, config, status)
        control.update(**status)
        seal(root)
    lease.close()
    return 0 if status["state"] == "COMPLETE" else 1


if __name__ == "__main__":
    raise SystemExit(main())
