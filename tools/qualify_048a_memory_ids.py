"""Exercise visible and unavailable memory IDs with the installed model in isolation."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time

from tools.qualify_048a_context import exclusive_gpu_preflight, fixture, stream_chat, write
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.release_switch_qualify import port
from yggdrasil import actions
from yggdrasil.inference import Ollama


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capacity_run", type=Path)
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
    write(root / "plan.json", {
        "began_utc": datetime.now(timezone.utc).isoformat(),
        "cutoff_utc": cutoff.isoformat(), "cache_type": args.cache_type,
        "contexts": [16384, 32768], "cases": ["no_current", "stale_id", "visible_ids"],
        "seeds": [0, 1], "baseline_gpu": baseline,
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()})
    status = {"state": "running", "rows": []}
    write(root / "status.json", status)
    base, _, _ = fixture(Path(capacity["source_fixture"]), "ordinary")
    try:
        with QualificationJob(cpu_limit_percent=None) as job:
            service_root = root / "service"
            service_root.mkdir()
            with isolated_ollama(job, service_root, port(), cpu_only=False,
                                 env_overrides={"OLLAMA_KV_CACHE_TYPE": args.cache_type}) as (client, _, version):
                status["ollama_version"] = version
                with (root / "wire.jsonl").open("w", encoding="utf-8") as wire:
                    for context in (16384, 32768):
                        for case in ("no_current", "stale_id", "visible_ids"):
                            for seed in (0, 1):
                                remaining = cutoff.timestamp() - time.time()
                                if remaining < 130:
                                    status["state"] = "cutoff"
                                    write(root / "status.json", status)
                                    return
                                payload = json.loads(json.dumps(base))
                                observation = json.loads(payload["messages"][1]["content"])
                                choices = observation["choices"]
                                if case == "no_current":
                                    prospective_ids, association_ids = [], []
                                    note = "Alder has no current intention or personal association."
                                elif case == "stale_id":
                                    prospective_ids, association_ids = [], []
                                    note = ("An old superseded record mentioned intention 999 and association 888. "
                                            "Neither is currently available. There is no current intention or association.")
                                else:
                                    prospective_ids, association_ids = [17], [23]
                                    note = ("Alder's currently visible intention 17 is to visit the Foundry after resting. "
                                            "Alder's currently visible association 23 records that a found stone "
                                            "recalls a first rainy morning. An old record mentions superseded IDs 999 and 888.")
                                observation["recalled_memory"].append({
                                    "event_id": 990000 + seed, "kind": "synthetic_memory_id_probe", "content": note})
                                payload["messages"][1]["content"] = json.dumps(
                                    observation, ensure_ascii=False, separators=(",", ":"))
                                payload["messages"][0]["content"] += (
                                    " Synthetic qualification: choose any offered action voluntarily. "
                                    "Memory operations are optional. Only currently visible memory IDs can be revised; "
                                    "a historical mention is not current availability.")
                                payload["format"] = actions.schema(
                                    choices, prospective_enabled=True, associative_enabled=True,
                                    prospective_ids=prospective_ids, association_ids=association_ids)
                                payload["options"].update(num_ctx=context, num_predict=640, temperature=0)
                                payload["stream"] = True
                                payload["think"] = False
                                payload["keep_alive"] = "2m"
                                result = None
                                failure = None
                                try:
                                    result = stream_chat(client.port, payload, min(120, remaining - 10))
                                    answer = json.loads(result["response"])
                                except Exception as exc:
                                    answer = {}
                                    failure = f"{type(exc).__name__}: {exc}"
                                memory = {key: answer.get(key) for key in ("prospective", "association")
                                          if isinstance(answer.get(key), dict)}
                                named_ids = [value.get("id", value.get("related_id"))
                                             for value in memory.values() if "id" in value or "related_id" in value]
                                row = {"context": context, "case": case, "seed": seed,
                                       "prompt_tokens": result["metrics"]["prompt_eval_count"] if result else None,
                                       "response_tokens": result["metrics"]["eval_count"] if result else None,
                                       "elapsed_seconds": result["elapsed_seconds"] if result else None,
                                       "choice": answer.get("choice"), "valid_action": answer.get("choice") in choices,
                                       "memory_operations": memory, "named_ids": named_ids,
                                       "unavailable_id_used": any(item in (888, 999) for item in named_ids),
                                       "failure": failure}
                                wire.write(json.dumps({"request": payload, "result": result, "row": row},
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
