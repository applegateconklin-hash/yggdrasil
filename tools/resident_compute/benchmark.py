"""Disposable, repeatable CPU-only computing measurements."""

import json
import math
import statistics
import sys
import tempfile
import time
from pathlib import Path

import psutil

from resident_compute import ExecutionAdapterV1, WasiRuntime


ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "resident_compute" / ".runtime"
ACTIVE = {"starting", "running", "waiting_for_input"}


def wait_for(adapter, execution_id, target=None):
    deadline = time.perf_counter() + 8
    while time.perf_counter() < deadline:
        state = adapter.inspect_execution(adapter.context(), execution_id)["state"]
        if target == state or (target is None and state not in ACTIVE):
            return state
        time.sleep(.005)
    raise RuntimeError("Benchmark execution exceeded deadline")


def run(output_path):
    runtime = WasiRuntime(None,
                          ASSETS / "python-wasi/python.wasm", ASSETS / "python-wasi/lib")
    if not runtime.available():
        raise RuntimeError("Bootstrap the pinned runtime first")
    with tempfile.TemporaryDirectory(prefix="ygg-compute-benchmark-") as directory:
        root = Path(directory)
        adapter = ExecutionAdapterV1.create_environment(root, "synthetic-install", "synthetic-world-A",
                                                        "synthetic-resident-A", runtime)
        second = None
        try:
            project = adapter.create_project(adapter.context(), "measure")["project_id"]
            adapter.write_file(adapter.context(), project, "main.py", "print(2 + 2)\n")
            execution_latencies = []
            for _ in range(10):
                started = time.perf_counter()
                eid = adapter.execute(adapter.context(), project, "main.py")["execution_id"]
                state = wait_for(adapter, eid)
                if state != "completed":
                    raise RuntimeError(f"Basic program failed: {state}")
                execution_latencies.append(round((time.perf_counter() - started) * 1000, 2))
            adapter.write_file(adapter.context(), project, "main.py",
                               "name = input('Name? ')\nprint('Hello', name)\n")
            launched = time.perf_counter()
            eid = adapter.execute(adapter.context(), project, "main.py")["execution_id"]
            wait_for(adapter, eid, "waiting_for_input")
            prompt_ms = round((time.perf_counter() - launched) * 1000, 2)
            process = psutil.Process(adapter.active[eid].process.pid)
            before_cpu = process.cpu_times()
            time.sleep(.5)
            after_cpu = process.cpu_times()
            idle_cpu_seconds = round((after_cpu.user + after_cpu.system) -
                                     (before_cpu.user + before_cpu.system), 4)
            peak_memory = process.memory_info().rss
            memory_info = process.memory_info()._asdict()
            peak_memory = memory_info.get("peak_wset", peak_memory)
            sent = time.perf_counter()
            adapter.supply_input(adapter.context(), eid, "Sol")
            wait_for(adapter, eid)
            response_ms = round((time.perf_counter() - sent) * 1000, 2)
            interactive_receipt = adapter.inspect_execution(adapter.context(), eid)
            lifecycle = interactive_receipt.get("usage", {}).get("lifecycle_timing_seconds", {})
            input_to_output = interactive_receipt.get("usage", {}).get("input_to_output_seconds")
            adapter.write_file(adapter.context(), project, "main.py", "input('Stop? ')\n")
            second = ExecutionAdapterV1.create_environment(root, "synthetic-install", "synthetic-world-B",
                                                            "synthetic-resident-B", runtime)
            other = second.create_project(second.context(), "measure")["project_id"]
            second.write_file(second.context(), other, "main.py", "input('Stop? ')\n")
            ea = adapter.execute(adapter.context(), project, "main.py")["execution_id"]
            eb = second.execute(second.context(), other, "main.py")["execution_id"]
            wait_for(adapter, ea, "waiting_for_input")
            wait_for(second, eb, "waiting_for_input")
            simultaneous_rss = (psutil.Process(adapter.active[ea].process.pid).memory_info().rss +
                                psutil.Process(second.active[eb].process.pid).memory_info().rss)
            cancelled = time.perf_counter()
            adapter.terminate(adapter.context(), ea)
            cancellation_ms = round((time.perf_counter() - cancelled) * 1000, 2)
            second.terminate(second.context(), eb)
            file_result = adapter.write_file(adapter.context(), project, "notes.txt", "evidence\n")
            revision = adapter.save_revision(adapter.context(), project, "benchmark")
            db_bytes = sum(path.stat().st_size for path in root.glob(adapter.meta["environment_id"] + ".sqlite3*"))
            env_id = adapter.meta["environment_id"]
            adapter.close_environment()
            recovering = time.perf_counter()
            adapter = ExecutionAdapterV1.open_environment(root, env_id, "synthetic-install",
                                                            "synthetic-world-A", "synthetic-resident-A", runtime)
            recovered_ms = round((time.perf_counter() - recovering) * 1000, 2)
            if adapter.read_file(adapter.context(), project, "notes.txt")["text"] != "evidence\n":
                raise RuntimeError("Persistent file recovery failed")
            report = {
                "schema": 1, "synthetic": True, "gpu_used": False, "model_used": False,
                "runtime": "CPython 3.13.15 WASI + embedded Wasmtime 46.0.3 quota host",
                "measurement": {
                    "first_fresh_interpreter_ms": execution_latencies[0],
                    "subsequent_fresh_interpreter_ms": execution_latencies[1:],
                    "basic_execution_samples_ms": execution_latencies,
                    "basic_execution_median_ms": round(statistics.median(execution_latencies), 2),
                    "basic_execution_p95_ms": sorted(execution_latencies)[math.ceil(.95 * len(execution_latencies)) - 1],
                    "basic_execution_max_ms": max(execution_latencies),
                    "prompt_ready_ms": prompt_ms, "interactive_response_to_exit_ms": response_ms,
                    "idle_cpu_seconds_over_0_5s": idle_cpu_seconds,
                    "observed_single_runtime_peak_or_sample_rss_bytes": peak_memory,
                    "two_waiting_runtime_rss_bytes": simultaneous_rss,
                    "cancellation_ms": cancellation_ms, "recovery_ms": recovered_ms,
                    "interactive_lifecycle_timing_seconds": lifecycle,
                    "guest_input_to_first_output_seconds": input_to_output,
                    "project_database_bytes_with_one_revision": db_bytes,
                    "single_file_payload_bytes": file_result["bytes"],
                },
                "limits": runtime.limits.__dict__, "revision_id": revision["revision_id"],
                "psutil_version": psutil.__version__,
            }
        finally:
            if second and not second.closed:
                second.destroy_disposable_environment()
            if not adapter.closed:
                adapter.destroy_disposable_environment()
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report["measurement"], indent=2, sort_keys=True))


if __name__ == "__main__":
    run(sys.argv[1])
