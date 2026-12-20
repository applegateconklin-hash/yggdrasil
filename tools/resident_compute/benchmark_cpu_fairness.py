"""Bounded CPU fairness probe with three disposable CPython-WASI residents."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from resident_compute.adapter import ExecutionAdapterV1
from resident_compute.admission import HostAdmission
from resident_compute.runtime import Limits, WasiRuntime

ASSETS = ROOT / "resident_compute" / ".runtime" / "python-wasi"
CPU_SOURCE = ("import hashlib\nprint('cpu-ready', flush=True)\ninput('start> ')\n"
              "data = b'x' * 1048576\nwhile True:\n    hashlib.sha256(data).digest()\n")
INTERACTIVE_SOURCE = ("print('ready', flush=True)\n"
                      "value = input('baseline> ')\nprint('echo:' + value, flush=True)\n"
                      "value = input('turn> ')\nprint('echo:' + value, flush=True)\n")


def wait_state(adapter, execution_id, expected, timeout=12):
    until = time.monotonic() + timeout
    last = None
    while time.monotonic() < until:
        last = adapter.inspect_execution(adapter.context(), execution_id)
        if last["state"] in expected:
            return last
        time.sleep(.02)
    raise TimeoutError(f"Execution did not reach {expected}: {last and last['state']}")


def wait_output(adapter, execution_id, marker, timeout=12):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        result = adapter.read_output(adapter.context(), execution_id)
        if marker in "".join(item["text"] for item in result["events"]):
            return
        time.sleep(.02)
    raise TimeoutError(f"Execution did not print {marker!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--competition-wait-seconds", type=float, default=.1)
    parser.add_argument("--cpu-yield-ms", type=float, default=0,
                        help="Sleep after each 16 MiB hash in the extended-window probe")
    parser.add_argument("--output", type=Path, default=ROOT / "evidence" / "046-06c" / "cpu-fairness.json")
    args = parser.parse_args()
    if not .1 <= args.competition_wait_seconds <= 12 or not 0 <= args.cpu_yield_ms <= 50:
        raise ValueError("Competition wait must be 0.1–12 seconds and CPU yield 0–50 ms")
    cpu_hash_megabytes = 1
    cpu_source = CPU_SOURCE
    if args.cpu_yield_ms:
        cpu_hash_megabytes = 16
        cpu_source = ("import hashlib, time\nprint('cpu-ready', flush=True)\ninput('start> ')\n"
                      f"data = b'x' * {cpu_hash_megabytes * 1048576}\nwhile True:\n"
                      f"    hashlib.sha256(data).digest()\n    time.sleep({args.cpu_yield_ms / 1000!r})\n")
    source = WasiRuntime(None, ASSETS / "python.wasm", ASSETS / "lib")
    if not source.available():
        raise RuntimeError("Pinned CPython-WASI runtime is unavailable")
    limits = Limits(wall_seconds=15, session_seconds=25, idle_seconds=12,
                    fuel=20_000_000_000, concurrent_programs=1)
    with tempfile.TemporaryDirectory(prefix="ygg-046-06c-fairness-") as temporary:
        root = Path(temporary)
        ledger = HostAdmission(root / "admission.sqlite3", host_programs=3,
                               per_world=3, per_resident=1)
        environments = []
        try:
            for index, body in enumerate((cpu_source, cpu_source, INTERACTIVE_SOURCE)):
                resident = f"synthetic-resident-{index}"
                runtime = WasiRuntime(None, ASSETS / "python.wasm", ASSETS / "lib", limits)
                adapter = ExecutionAdapterV1.create_environment(
                    root / resident, "synthetic-installation", "synthetic-world", resident,
                    runtime=runtime, limits=limits)
                adapter.configure_admission(ledger, runtime_incarnation=f"fairness-{index}")
                project = adapter.create_project(adapter.context(), f"job-{index}")["project_id"]
                adapter.write_file(adapter.context(), project, "main.py", body)
                environments.append((adapter, project))
            interactive, _ = environments[2]
            started = time.perf_counter()
            interactive_execution = interactive.execute(interactive.context(), environments[2][1],
                                                        "main.py")["execution_id"]
            wait_state(interactive, interactive_execution, {"waiting_for_input"})
            ready_seconds = time.perf_counter() - started
            baseline_started = time.perf_counter()
            interactive.supply_input(interactive.context(), interactive_execution, "baseline")
            wait_output(interactive, interactive_execution, "echo:baseline")
            baseline_seconds = time.perf_counter() - baseline_started
            wait_state(interactive, interactive_execution, {"waiting_for_input"})
            executions = [adapter.execute(adapter.context(), project, "main.py")["execution_id"]
                          for adapter, project in environments[:2]] + [interactive_execution]
            for index in range(2):
                wait_output(environments[index][0], executions[index], "cpu-ready")
                wait_state(environments[index][0], executions[index], {"waiting_for_input"})
            assert ledger.snapshot()["host_active"] == 3
            for index in range(2):
                adapter, _ = environments[index]
                adapter.supply_input(adapter.context(), executions[index], "start")
            for index in range(2):
                wait_state(environments[index][0], executions[index], {"running"})
            time.sleep(args.competition_wait_seconds)
            cpu_pre_input = [environments[index][0].inspect_execution(
                environments[index][0].context(), executions[index]) for index in range(2)]
            competing_states = [item["state"] for item in cpu_pre_input]
            if any(state in {"completed", "execution_timeout", "runtime_error", "failed"}
                   for state in competing_states):
                cpu_usage = [environments[index][0].resource_usage(
                    environments[index][0].context(), executions[index])["usage"] for index in range(2)]
                failure = {"contract": "YGG-046-06C-CPU-FAIRNESS-1", "synthetic": True,
                           "result": "invalid_precondition", "reason": "CPU workload ended before input",
                           "cpu_states_at_input": competing_states, "cpu_usage_at_input": cpu_usage,
                           "host_active_at_failure": ledger.snapshot()["host_active"],
                           "competition_wait_seconds": args.competition_wait_seconds,
                           "cpu_yield_ms": args.cpu_yield_ms,
                           "cpu_hash_megabytes": cpu_hash_megabytes,
                           "model_inference": False, "gpu": False}
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(json.dumps(failure, indent=2) + "\n", encoding="utf-8")
                raise AssertionError(f"CPU workload ended before input; diagnostic saved to {args.output}")
            cpu_usage_before = [environments[index][0].resource_usage(
                environments[index][0].context(), executions[index])["usage"] for index in range(2)]
            before = time.perf_counter()
            supply_started = time.perf_counter()
            interactive.supply_input(interactive.context(), executions[2], "hello")
            supply_seconds = time.perf_counter() - supply_started
            output_wait_started = time.perf_counter()
            wait_output(interactive, executions[2], "echo:hello")
            output_wait_seconds = time.perf_counter() - output_wait_started
            interaction_seconds = time.perf_counter() - before
            finished = wait_state(interactive, executions[2], {"completed", "runtime_error", "failed"})
            output = interactive.read_output(interactive.context(), executions[2])
            output_text = "".join(item["text"] for item in output["events"])
            if finished["state"] != "completed" or "echo:hello" not in output_text:
                raise AssertionError("Interactive resident did not complete while CPU guests competed")
            cpu_observations_after = [environments[index][0].inspect_execution(
                environments[index][0].context(), executions[index]) for index in range(2)]
            cpu_samples = []
            for index in range(2):
                adapter, _ = environments[index]
                adapter.terminate(adapter.context(), executions[index])
                state = wait_state(adapter, executions[index],
                                   {"user_cancelled", "cancelled", "execution_timeout",
                                    "completed", "runtime_error", "failed"})
                cpu_samples.append({"resident": index, "state": state["state"],
                                    "process_cpu_seconds": state["usage"].get("process_cpu_seconds"),
                                    "elapsed_seconds": state["usage"].get("elapsed_seconds")})
            report = {"contract": "YGG-046-06C-CPU-FAIRNESS-1", "synthetic": True,
                      "runtime": "pinned CPython-WASI", "cpu_programs": 2,
                      "interactive_programs": 1, "host_slots": 3,
                      "interactive_prompt_seconds_before_competition": round(ready_seconds, 4),
                      "interactive_baseline_turn_seconds": round(baseline_seconds, 6),
                      "interactive_turn_seconds_with_competition": round(interaction_seconds, 6),
                      "cpu_states_at_input": competing_states,
                      "cpu_process_seconds_before_input": [item.get("process_cpu_seconds")
                                                            for item in cpu_usage_before],
                      "cpu_states_after_interactive_turn": [item["state"]
                                                             for item in cpu_observations_after],
                      "cpu_process_seconds_after_interactive_turn": [
                          item["usage"].get("process_cpu_seconds") for item in cpu_observations_after],
                      "competition_wait_seconds": args.competition_wait_seconds,
                      "cpu_yield_ms": args.cpu_yield_ms,
                      "cpu_hash_megabytes": cpu_hash_megabytes,
                      "input_submission_seconds": round(supply_seconds, 6),
                      "output_observation_wait_seconds": round(output_wait_seconds, 6),
                      "cpu_programs_usage": cpu_samples,
                      "host_active_after_shutdown": ledger.snapshot()["host_active"],
                      "model_inference": False, "gpu": False}
            destination = args.output
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(report))
        finally:
            for adapter, _ in environments:
                adapter.destroy_disposable_environment()


if __name__ == "__main__":
    main()
