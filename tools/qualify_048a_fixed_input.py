"""Measure the same synthetic decision prompt at several configured contexts."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import threading
import time

from tools.qualify_048a_context import (exclusive_gpu_preflight, fixture, gpu_memory,
                                        stream_chat, write)
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.release_switch_qualify import port
from yggdrasil.inference import Ollama


def shared_gpu_memory():
    script = ("$c=(Get-Counter '\\GPU Adapter Memory(*)\\Shared Usage').CounterSamples; "
              "$c|Where-Object {$_.Status -eq 0}|Sort-Object CookedValue -Descending|"
              "Select-Object -First 1 -ExpandProperty CookedValue")
    try:
        raw = subprocess.check_output(["powershell.exe", "-NoProfile", "-NonInteractive",
                                       "-Command", script], text=True, timeout=8).strip()
        return round(float(raw) / 2**20, 1)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def sample_during(stop, samples):
    while not stop.is_set():
        samples.append({"at": time.time(), "gpu": gpu_memory(),
                        "shared_gpu_mib": shared_gpu_memory()})
        stop.wait(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capacity_run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--contexts", default="4096,8192,16384,32768,65536")
    parser.add_argument("--cache-type", choices=("f16", "q8_0", "q4_0"), default="q8_0")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--variant", choices=("identical", "incremental"), default="identical")
    args = parser.parse_args()
    capacity = json.loads((args.capacity_run / "plan.json").read_text(encoding="utf-8"))
    cutoff = datetime.fromisoformat(capacity["cutoff_utc"])
    if cutoff.tzinfo is None or datetime.now(timezone.utc) >= cutoff:
        parser.error("The original authorized UTC cutoff has passed.")
    contexts = [int(item) for item in args.contexts.split(",")]
    if not contexts or any(item not in capacity["contexts"] for item in contexts):
        parser.error("Context was not part of the capacity sweep.")
    if not 1 <= args.repeats <= 5:
        parser.error("Repeat count must be 1–5.")
    if Ollama().request("/api/ps", timeout=3)["models"]:
        raise RuntimeError("Primary Ollama is occupied; exclusive GPU not established.")
    baseline = exclusive_gpu_preflight()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    payload, _, fixture_name = fixture(Path(capacity["source_fixture"]), "ordinary")
    payload["stream"] = True
    payload["keep_alive"] = "2m"
    payload["options"].update(num_predict=640, temperature=0)
    plan = {"began_utc": datetime.now(timezone.utc).isoformat(),
            "cutoff_utc": cutoff.isoformat(), "contexts": contexts,
            "cache_type": args.cache_type, "repeats": args.repeats,
            "variant": args.variant,
            "fixture": fixture_name, "baseline_gpu": baseline,
            "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()}
    write(root / "plan.json", plan)
    status = {"state": "running", "rows": []}
    write(root / "status.json", status)
    try:
        with QualificationJob(cpu_limit_percent=None) as job:
            service_root = root / "service"
            service_root.mkdir()
            with isolated_ollama(job, service_root, port(), cpu_only=False,
                                 env_overrides={"OLLAMA_KV_CACHE_TYPE": args.cache_type}) as (client, service, version):
                status["ollama_version"] = version
                with (root / "wire.jsonl").open("w", encoding="utf-8") as wire:
                    for context in contexts:
                        for repeat in range(args.repeats):
                            remaining = cutoff.timestamp() - time.time()
                            if remaining < 130:
                                status["state"] = "cutoff"
                                write(root / "status.json", status)
                                return
                            request = json.loads(json.dumps(payload))
                            request["options"]["num_ctx"] = context
                            if args.variant == "incremental":
                                observation = json.loads(request["messages"][1]["content"])
                                observation["synthetic_turn_marker"] = {
                                    "event_id": 900000 + repeat,
                                    "summary": f"An ordinary synthetic turn {repeat} just completed."}
                                request["messages"][1]["content"] = json.dumps(
                                    observation, ensure_ascii=False, separators=(",", ":"))
                            before = {"gpu": gpu_memory(), "shared_gpu_mib": shared_gpu_memory()}
                            samples = []
                            stop = threading.Event()
                            monitor = threading.Thread(target=sample_during,
                                                       args=(stop, samples), daemon=True)
                            monitor.start()
                            result, failure = None, None
                            try:
                                result = stream_chat(client.port, request, min(120, remaining - 10))
                            except Exception as exc:
                                failure = f"{type(exc).__name__}: {exc}"
                            finally:
                                stop.set()
                                monitor.join(timeout=10)
                            after = {"gpu": gpu_memory(), "shared_gpu_mib": shared_gpu_memory()}
                            loaded = client.request("/api/ps", timeout=5)["models"]
                            offered = set(json.loads(request["messages"][1]["content"])["choices"])
                            try:
                                choice = json.loads(result["response"]).get("choice") if result else None
                            except (TypeError, ValueError):
                                choice = None
                            row = {"context": context, "repeat": repeat,
                                   "prompt_tokens": result["metrics"]["prompt_eval_count"] if result else None,
                                   "response_tokens": result["metrics"]["eval_count"] if result else None,
                                   "prompt_seconds": (result["metrics"]["prompt_eval_duration"] / 1e9
                                                      if result else None),
                                   "load_seconds": (result["metrics"]["load_duration"] / 1e9
                                                    if result else None),
                                   "elapsed_seconds": result["elapsed_seconds"] if result else None,
                                   "first_token_seconds": result["first_token_seconds"] if result else None,
                                   "before": before, "during": samples, "after": after,
                                   "loaded_model": loaded, "chosen_action": choice,
                                   "valid_action": choice in offered,
                                   "failure": failure}
                            wire.write(json.dumps({"request": request, "result": result,
                                                   "row": row}, ensure_ascii=False) + "\n")
                            wire.flush()
                            status["rows"].append(row)
                            write(root / "status.json", status)
                status["state"] = "complete"
                write(root / "status.json", status)
    except BaseException as exc:
        status["state"] = "failed"
        status["failure"] = f"{type(exc).__name__}: {exc}"
        write(root / "status.json", status)
        raise


if __name__ == "__main__":
    main()
