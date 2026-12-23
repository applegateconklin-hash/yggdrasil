"""Count exact model tokens and action validity for populated synthetic offers."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time

from tools.qualify_048a_context import exclusive_gpu_preflight, stream_chat, write
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.release_switch_qualify import port
from yggdrasil.inference import Ollama


CASES = ((54, 4096), (100, 4096), (250, 8192), (500, 16384),
         (1000, 16384), (500, 32768), (1000, 32768))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capacity_run", type=Path)
    parser.add_argument("offer_run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache-type", choices=("f16", "q8_0", "q4_0"), default="q8_0")
    args = parser.parse_args()
    capacity = json.loads((args.capacity_run / "plan.json").read_text(encoding="utf-8"))
    cutoff = datetime.fromisoformat(capacity["cutoff_utc"])
    if cutoff.tzinfo is None or datetime.now(timezone.utc) >= cutoff:
        parser.error("The original authorized UTC cutoff has passed.")
    if Ollama().request("/api/ps", timeout=3)["models"]:
        raise RuntimeError("Primary Ollama is occupied; exclusive GPU not established.")
    baseline = exclusive_gpu_preflight()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    plan = {"began_utc": datetime.now(timezone.utc).isoformat(), "cutoff_utc": cutoff.isoformat(),
            "capacity_run": str(args.capacity_run.resolve()),
            "offer_run": str(args.offer_run.resolve()), "cases": CASES, "baseline_gpu": baseline,
            "cache_type": args.cache_type,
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
                    for count, context in CASES:
                        remaining = cutoff.timestamp() - time.time()
                        if remaining < 150:
                            status["state"] = "cutoff"
                            write(root / "status.json", status)
                            return
                        source = args.offer_run / f"prompt-{count}-context-{context}.json"
                        payload = json.loads(source.read_text(encoding="utf-8"))
                        offered = set(json.loads(payload["messages"][1]["content"])["choices"])
                        result = None
                        failure = None
                        try:
                            result = stream_chat(client.port, payload, min(120, remaining - 20))
                            choice = json.loads(result["response"]).get("choice")
                        except Exception as exc:
                            failure = f"{type(exc).__name__}: {exc}"
                            choice = None
                        loaded = client.request("/api/ps", timeout=5)["models"]
                        row = {"offers": count, "context": context,
                               "actual_prompt_tokens": result["metrics"]["prompt_eval_count"] if result else None,
                               "response_tokens": result["metrics"]["eval_count"] if result else None,
                               "elapsed_seconds": result["elapsed_seconds"] if result else None,
                               "valid_action": choice in offered,
                               "selected_action": choice,
                               "failure": failure, "loaded_model": loaded}
                        wire.write(json.dumps({"request": payload, "result": result,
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
