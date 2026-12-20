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
ACTIVE = {"starting", "running", "waiting_for_input", "suspended"}


def wait_for(adapter, execution_id, target=None):
    deadline = time.perf_counter() + 8
    while time.perf_counter() < deadline:
        state = adapter.inspect_execution(adapter.context(), execution_id)["state"]
        if target == state or (target is None and state not in ACTIVE):
            return state
        time.sleep(.005)
    raise RuntimeError("Benchmark execution exceeded deadline")


def summarize(values):
    ordered=sorted(values)
    return {"count":len(ordered),"median_ms":round(statistics.median(ordered),2),
            "p95_ms":ordered[math.ceil(.95*len(ordered))-1],"max_ms":ordered[-1]}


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
            prompt_samples=[];input_to_exit_samples=[];input_to_output_samples=[]
            input_receipt_samples=[];status_receipt_samples=[];output_receipt_samples=[]
            idle_cpu_seconds=None;peak_memory=0;lifecycle={};lifecycle_samples=[]
            for sample in range(10):
                adapter.write_file(adapter.context(),project,"main.py","name = input('Name? ')\nprint('Hello', name)\n")
                launched=time.perf_counter();eid=adapter.execute(adapter.context(),project,"main.py")["execution_id"]
                wait_for(adapter,eid,"waiting_for_input");prompt_samples.append((time.perf_counter()-launched)*1000)
                process=psutil.Process(adapter.active[eid].process.pid)
                memory_info=process.memory_info()._asdict()
                peak_memory=max(peak_memory,memory_info.get("peak_wset",process.memory_info().rss))
                if sample==0:
                    before_cpu=process.cpu_times();time.sleep(.5);after_cpu=process.cpu_times()
                    idle_cpu_seconds=round((after_cpu.user+after_cpu.system)-(before_cpu.user+before_cpu.system),4)
                sent=time.perf_counter();adapter.supply_input(adapter.context(),eid,"Sol")
                input_receipt_samples.append((time.perf_counter()-sent)*1000)
                wait_for(adapter,eid);input_to_exit_samples.append((time.perf_counter()-sent)*1000)
                status_started=time.perf_counter();interactive_receipt=adapter.inspect_execution(adapter.context(),eid)
                status_receipt_samples.append((time.perf_counter()-status_started)*1000)
                usage=interactive_receipt.get("usage",{});lifecycle=usage.get("lifecycle_timing_seconds",{})
                lifecycle_samples.append(lifecycle)
                if usage.get("input_to_output_seconds") is not None:
                    input_to_output_samples.append(usage["input_to_output_seconds"]*1000)
                output_started=time.perf_counter();adapter.read_output(adapter.context(),eid,after=0,budget=4096)
                output_receipt_samples.append((time.perf_counter()-output_started)*1000)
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
            simultaneous_cancellation_ms=(time.perf_counter() - cancelled) * 1000
            second.terminate(second.context(), eb)
            cancel_samples=[]
            for _ in range(10):
                adapter.write_file(adapter.context(),project,"main.py","input('Stop? ')\n")
                cancel_id=adapter.execute(adapter.context(),project,"main.py")["execution_id"]
                wait_for(adapter,cancel_id,"waiting_for_input")
                cancelled=time.perf_counter();adapter.terminate(adapter.context(),cancel_id)
                cancel_samples.append((time.perf_counter()-cancelled)*1000)
            file_result = adapter.write_file(adapter.context(), project, "notes.txt", "evidence\n")
            revision_started=time.perf_counter();revision = adapter.save_revision(adapter.context(), project, "benchmark")
            revision_receipt_ms=(time.perf_counter()-revision_started)*1000
            db_bytes = sum(path.stat().st_size for path in root.glob(adapter.meta["environment_id"] + ".sqlite3*"))
            env_id = adapter.meta["environment_id"]
            adapter.close_environment()
            recovering = time.perf_counter()
            adapter = ExecutionAdapterV1.open_environment(root, env_id, "synthetic-install",
                                                            "synthetic-world-A", "synthetic-resident-A", runtime)
            recovered_ms = round((time.perf_counter() - recovering) * 1000, 2)
            if adapter.read_file(adapter.context(), project, "notes.txt")["text"] != "evidence\n":
                raise RuntimeError("Persistent file recovery failed")
            stages = sorted({stage for sample in lifecycle_samples for stage in sample})
            lifecycle_distributions = {
                stage: summarize([sample[stage] * 1000 for sample in lifecycle_samples if stage in sample])
                for stage in stages
            }
            ordered_stages = ["launch_requested", "worker_spawned", "job_assigned", "supervisor_ready",
                              "interpreter_ready", "first_stdout", "process_exit_observed", "cleanup_finished"]
            phase_distributions = {}
            for start_stage, end_stage in zip(ordered_stages, ordered_stages[1:]):
                durations = [(sample[end_stage] - sample[start_stage]) * 1000 for sample in lifecycle_samples
                             if start_stage in sample and end_stage in sample]
                if durations:
                    phase_distributions[f"{start_stage}_to_{end_stage}"] = summarize(durations)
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
                    "prompt_ready_ms": round(prompt_samples[0],2),
                    "prompt_ready_distribution":summarize(prompt_samples),
                    "input_to_exit_distribution":summarize(input_to_exit_samples),
                    "input_to_first_output_distribution":summarize(input_to_output_samples),
                    "cancellation_distribution":summarize(cancel_samples),
                    "simultaneous_cancellation_ms":round(simultaneous_cancellation_ms,2),
                    "supervisor_receipt_delivery":{
                        "input_action":summarize(input_receipt_samples),
                        "completion_status_action":summarize(status_receipt_samples),
                        "output_action":summarize(output_receipt_samples),
                        "revision_save_action_ms":round(revision_receipt_ms,2)},
                    "interactive_response_to_exit_ms": round(input_to_exit_samples[0],2),
                    "idle_cpu_seconds_over_0_5s": idle_cpu_seconds,
                    "observed_single_runtime_peak_or_sample_rss_bytes": peak_memory,
                    "two_waiting_runtime_rss_bytes": simultaneous_rss,
                    "cancellation_ms": round(cancel_samples[0],2), "recovery_ms": recovered_ms,
                    "interactive_lifecycle_timing_seconds": lifecycle,
                    "lifecycle_stage_distributions": lifecycle_distributions,
                    "lifecycle_phase_distributions": phase_distributions,
                    "guest_input_to_first_output_seconds": input_to_output_samples[0]/1000,
                    "environment_sqlite_bytes_after_benchmark_workload": db_bytes,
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
