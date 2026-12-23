"""Compare isolated one-world and two-world decision queues at measured context use."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time

from tools.qualify_048a_context import (exclusive_gpu_preflight, fixture, gpu_memory,
                                        stream_chat, with_history, write)
from tools.qualify_048a_fixed_input import shared_gpu_memory
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.release_switch_qualify import port
from yggdrasil.inference import Ollama


def request(base, target_bytes, context, world, turn):
    payload = with_history(base, target_bytes)
    observation = json.loads(payload["messages"][1]["content"])
    observation["synthetic_world_turn"] = {
        "world": world, "event_id": 910000 + 100 * world + turn,
        "summary": f"Disposable world {world} advanced to decision {turn}."}
    payload["messages"][1]["content"] = json.dumps(
        observation, ensure_ascii=False, separators=(",", ":"))
    payload["options"].update(num_ctx=context, num_predict=640, temperature=0)
    payload["stream"] = True
    payload["think"] = False
    payload["keep_alive"] = "2m"
    return payload, set(observation["choices"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capacity_run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--contexts", default="8192,16384,32768")
    parser.add_argument("--rounds", type=int, default=4)
    args = parser.parse_args()
    capacity = json.loads((args.capacity_run / "plan.json").read_text(encoding="utf-8"))
    cutoff = datetime.fromisoformat(capacity["cutoff_utc"])
    contexts = [int(item) for item in args.contexts.split(",")]
    if cutoff.tzinfo is None or datetime.now(timezone.utc) >= cutoff:
        parser.error("The original authorized UTC cutoff has passed.")
    if not contexts or any(item not in (8192, 16384, 32768) for item in contexts):
        parser.error("Contexts must be a nonempty subset of 8192,16384,32768.")
    if not 2 <= args.rounds <= 8:
        parser.error("Rounds must be 2–8.")
    if Ollama().request("/api/ps", timeout=3)["models"]:
        raise RuntimeError("Primary Ollama is occupied; exclusive GPU not established.")
    baseline = exclusive_gpu_preflight()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    base, _, _ = fixture(Path(capacity["source_fixture"]), "ordinary")
    calibration = json.loads((args.capacity_run / "status.json").read_text(encoding="utf-8"))["calibration"]
    base_bytes = len(base["messages"][1]["content"].encode("utf-8"))
    base_tokens = calibration["samples"][0][1]
    rate = calibration["tokens_per_byte"]
    write(root / "plan.json", {
        "began_utc": datetime.now(timezone.utc).isoformat(), "cutoff_utc": cutoff.isoformat(),
        "contexts": contexts, "rounds": args.rounds, "cache_type": "q8_0",
        "baseline_gpu": baseline, "service_parallel_slots": 1,
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()})
    status = {"state": "running", "rows": []}
    write(root / "status.json", status)
    try:
        with QualificationJob(cpu_limit_percent=None) as job:
            service_root = root / "service"
            service_root.mkdir()
            with isolated_ollama(job, service_root, port(), cpu_only=False,
                                 env_overrides={"OLLAMA_KV_CACHE_TYPE": "q8_0",
                                                "OLLAMA_NUM_PARALLEL": "1"}) as (client, _, version):
                status["ollama_version"] = version
                with (root / "wire.jsonl").open("w", encoding="utf-8") as wire:
                    for context in contexts:
                        target_tokens = round(.5 * (context - 640))
                        target_bytes = base_bytes + max(0, round((target_tokens - base_tokens) / rate))
                        for mode in ("single", "paired"):
                            for turn in range(args.rounds):
                                remaining = cutoff.timestamp() - time.time()
                                if remaining < 150:
                                    status["state"] = "cutoff"
                                    write(root / "status.json", status)
                                    return
                                worlds = (0,) if mode == "single" else (0, 1)
                                requests = [request(base, target_bytes, context, world, turn)
                                            for world in worlds]
                                before = {"gpu": gpu_memory(), "shared_gpu_mib": shared_gpu_memory()}
                                began = time.perf_counter()
                                with ThreadPoolExecutor(max_workers=len(requests)) as pool:
                                    futures = [pool.submit(stream_chat, client.port, payload, min(120, remaining - 20))
                                               for payload, _ in requests]
                                    results = []
                                    for future in futures:
                                        try:
                                            results.append((future.result(), None))
                                        except Exception as exc:
                                            results.append((None, f"{type(exc).__name__}: {exc}"))
                                elapsed = time.perf_counter() - began
                                after = {"gpu": gpu_memory(), "shared_gpu_mib": shared_gpu_memory()}
                                loaded = client.request("/api/ps", timeout=5)["models"]
                                rows = []
                                for (payload, offered), (result, failure), world in zip(requests, results, worlds):
                                    try:
                                        choice = json.loads(result["response"]).get("choice") if result else None
                                    except (TypeError, ValueError):
                                        choice = None
                                    rows.append({
                                        "world": world, "prompt_tokens": result["metrics"]["prompt_eval_count"] if result else None,
                                        "response_tokens": result["metrics"]["eval_count"] if result else None,
                                        "latency_seconds": result["elapsed_seconds"] if result else None,
                                        "load_seconds": result["metrics"]["load_duration"] / 1e9 if result else None,
                                        "valid_action": choice in offered, "choice": choice, "failure": failure})
                                row = {"context": context, "mode": mode, "turn": turn,
                                       "pair_elapsed_seconds": elapsed, "before": before, "after": after,
                                       "loaded_model": loaded, "worlds": rows}
                                wire.write(json.dumps({"requests": [item[0] for item in requests],
                                                       "results": [item[0] for item in results], "row": row},
                                                      ensure_ascii=False) + "\n")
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
