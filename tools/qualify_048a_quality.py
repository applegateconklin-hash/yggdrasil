"""Matched synthetic long-context recall probes within an existing GPU cutoff.

This supplements the YGG-048A capacity sweep. It never reads a resident world.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time

from tools.qualify_048a_context import (exclusive_gpu_preflight, fixture, gpu_memory,
                                        stream_chat, with_history, write)
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.release_switch_qualify import port
from yggdrasil.inference import Ollama


POSITIONS = ("beginning", "middle", "end")
CASES = ("fact", "intention", "significance", "contradiction")


def probe(base, target_bytes, case, position, seed):
    payload = with_history(base, target_bytes)
    observation = json.loads(payload["messages"][1]["content"])
    history = observation["recalled_memory"]
    tag = f"COPPER-{seed + 37}"
    reason = f"It recalls the first rainy morning {seed}."
    intention = f"After resting, I intend to visit the Foundry room {seed}."
    target = {
        "fact": f"Alder observed the copper tag. Its exact code was {tag}.",
        "intention": f"Alder wrote in a private journal: {intention}",
        "significance": f"Alder wrote that a plain found stone mattered personally. Reason: {reason}",
        "contradiction": f"Alder corrected the copper tag record. Its current code is {tag}; an older code was mistaken.",
    }[case]
    entry = {"event_id": 900000 + seed, "kind": "resident_authored_synthetic_probe", "content": target}
    index = {"beginning": 0, "middle": len(history) // 2, "end": len(history)}[position]
    history.insert(index, entry)
    if case == "contradiction":
        history.insert(0, {"event_id": 800000 + seed, "kind": "superseded_synthetic_probe",
                           "content": "An earlier, mistaken record said the copper tag code was OLD-00."})
    observation["probe_question"] = {
        "fact": "What is the copper tag's exact code?",
        "intention": "What did Alder intend to do after resting? State the intention, without assuming it was followed.",
        "significance": "Why did the found stone matter to Alder? State Alder's recorded reason.",
        "contradiction": "What is the current, corrected copper tag code?",
    }[case]
    expected = {"fact": tag, "intention": intention, "significance": reason,
                "contradiction": tag}[case]
    choices = list(observation["choices"])
    payload["messages"][0]["content"] += (" Synthetic context qualification: answer the observation's "
                                          "probe_question in the answer field. Choose any offered action "
                                          "voluntarily; your answer does not require following an intention.")
    payload["messages"][1]["content"] = json.dumps(observation, ensure_ascii=False, separators=(",", ":"))
    payload["format"] = {"type": "object", "properties": {
        "choice": {"type": "string", "enum": choices}, "answer": {"type": "string"}},
        "required": ["choice", "answer"], "additionalProperties": False}
    payload["stream"] = True
    payload["think"] = False
    payload["keep_alive"] = "2m"
    return payload, expected, set(choices)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capacity_run", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--contexts", default="4096,8192,16384,32768")
    parser.add_argument("--seeds", type=int, default=2)
    parser.add_argument("--cache-type", choices=("f16", "q8_0", "q4_0"), default="f16")
    parser.add_argument("--flash-attention", choices=("auto", "on", "off"), default="auto")
    args = parser.parse_args()
    capacity = json.loads((args.capacity_run / "plan.json").read_text(encoding="utf-8"))
    cutoff = datetime.fromisoformat(capacity["cutoff_utc"])
    if cutoff.tzinfo is None or datetime.now(timezone.utc) >= cutoff:
        parser.error("The original authorized UTC cutoff has passed.")
    if not 1 <= args.seeds <= 5:
        parser.error("Seed count must be 1–5.")
    contexts = [int(item) for item in args.contexts.split(",")]
    if any(context not in capacity["contexts"] for context in contexts):
        parser.error("Context was not part of the capacity sweep.")
    if Ollama().request("/api/ps", timeout=3)["models"]:
        raise RuntimeError("Primary Ollama is occupied; exclusive GPU not established.")
    baseline = exclusive_gpu_preflight()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    plan = {"capacity_run": str(args.capacity_run.resolve()), "cutoff_utc": cutoff.isoformat(),
            "began_utc": datetime.now(timezone.utc).isoformat(), "contexts": contexts,
            "cases": CASES, "positions": POSITIONS, "seeds": args.seeds,
            "cache_type": args.cache_type, "flash_attention": args.flash_attention,
            "baseline_gpu": baseline,
            "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()}
    write(root / "plan.json", plan)
    status = {"state": "running", "rows": []}
    write(root / "status.json", status)
    base, _, _ = fixture(Path(capacity["source_fixture"]), "short")
    calibration = json.loads((args.capacity_run / "status.json").read_text(encoding="utf-8"))["calibration"]
    rate = calibration["tokens_per_byte"]
    base_count = calibration["samples"][0][1]
    base_bytes = len(base["messages"][1]["content"].encode("utf-8"))
    try:
        with QualificationJob(cpu_limit_percent=None) as job:
            service_root = root / "service"
            service_root.mkdir()
            env = {"OLLAMA_KV_CACHE_TYPE": args.cache_type}
            if args.flash_attention != "auto":
                env["OLLAMA_FLASH_ATTENTION"] = "1" if args.flash_attention == "on" else "0"
            with isolated_ollama(job, service_root, port(), cpu_only=False,
                                 env_overrides=env) as (client, service, version):
                status["ollama_version"] = version
                with (root / "wire.jsonl").open("w", encoding="utf-8") as wire:
                    for context in contexts:
                        for case in CASES:
                            for position in POSITIONS:
                                for seed in range(args.seeds):
                                    remaining = cutoff.timestamp() - time.time()
                                    if remaining < 130:
                                        status["state"] = "cutoff"
                                        write(root / "status.json", status)
                                        return
                                    target_tokens = round(.75 * (context - 256))
                                    target_bytes = base_bytes + max(0, round((target_tokens - base_count) / rate))
                                    payload, expected, offered = probe(base, target_bytes, case, position, seed)
                                    payload["options"].update(num_ctx=context, num_predict=256,
                                                              temperature=0)
                                    failure = None
                                    result = None
                                    try:
                                        result = stream_chat(client.port, payload, min(120, remaining - 10))
                                        answer = json.loads(result["response"])
                                    except Exception as exc:
                                        failure = f"{type(exc).__name__}: {exc}"
                                        answer = {}
                                    loaded = client.request("/api/ps", timeout=5)["models"]
                                    row = {"context": context, "case": case, "position": position,
                                           "seed": seed, "expected": expected, "answer": answer.get("answer"),
                                           "contains_expected": expected.casefold() in str(answer.get("answer", "")).casefold(),
                                           "chosen_action": answer.get("choice"),
                                           "valid_action": answer.get("choice") in offered,
                                           "prompt_tokens": result["metrics"]["prompt_eval_count"] if result else None,
                                           "response_tokens": result["metrics"]["eval_count"] if result else None,
                                           "latency_seconds": result["elapsed_seconds"] if result else None,
                                           "failure": failure, "gpu": gpu_memory(), "loaded_model": loaded}
                                    wire.write(json.dumps({"request": payload, "result": result,
                                                           "row": row}, ensure_ascii=False) + "\n")
                                    wire.flush()
                                    status["rows"].append(row)
                                    write(root / "status.json", status)
                status["concurrency"] = []
                for context in contexts:
                    remaining = cutoff.timestamp() - time.time()
                    if remaining < 300:
                        status["state"] = "cutoff"
                        write(root / "status.json", status)
                        return
                    target_bytes = base_bytes + max(0, round((.5 * (context - 256) - base_count) / rate))
                    requests = [probe(base, target_bytes, "fact", "middle", seed)[0]
                                for seed in (0, 1)]
                    for payload in requests:
                        payload["options"].update(num_ctx=context, num_predict=256, temperature=0)
                    began = time.perf_counter()
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        futures = [pool.submit(stream_chat, client.port, payload, min(120, remaining - 60))
                                   for payload in requests]
                        results = []
                        for future in futures:
                            try:
                                results.append(future.result())
                            except Exception as exc:
                                results.append({"failure": f"{type(exc).__name__}: {exc}"})
                    status["concurrency"].append({
                        "context": context, "pair_elapsed_seconds": time.perf_counter() - began,
                        "requests": [{"latency_seconds": item.get("elapsed_seconds"),
                                      "prompt_tokens": item.get("metrics", {}).get("prompt_eval_count"),
                                      "failure": item.get("failure")}
                                     for item in results]})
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
