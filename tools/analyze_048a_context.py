"""Summarize an isolated YGG-048A context sweep from exact wire metrics."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import statistics


def percentile(values, fraction):
    ordered = sorted(values)
    if not ordered:
        return None
    return ordered[min(len(ordered) - 1, max(0, int((len(ordered) - 1) * fraction + .999999)))]


def summarize(root):
    status = json.loads((root / "status.json").read_text(encoding="utf-8"))
    wire = [json.loads(line) for line in (root / "wire.jsonl").open(encoding="utf-8")]
    groups = defaultdict(list)
    for row, captured in zip(status["records"], wire):
        groups[(row["context"], row["kind"])].append((row, captured.get("result")))
    summaries = []
    for (context, kind), items in sorted(groups.items()):
        valid = [(row, result) for row, result in items if result]
        latency = [result["elapsed_seconds"] for _, result in valid]
        prompts = [result["metrics"]["prompt_eval_count"] for _, result in valid]
        first_tokens = [result["first_token_seconds"] for _, result in valid
                        if result["first_token_seconds"] is not None]
        prompt_speeds = [m["prompt_eval_count"] / (m["prompt_eval_duration"] / 1e9)
                         for _, result in valid if (m := result["metrics"])["prompt_eval_duration"]]
        generation_speeds = [m["eval_count"] / (m["eval_duration"] / 1e9)
                             for _, result in valid if (m := result["metrics"])["eval_duration"]]
        cold = [result["elapsed_seconds"] for _, result in valid
                if (result["metrics"].get("load_duration") or 0) > 500_000_000]
        warm = [result["elapsed_seconds"] for _, result in valid
                if (result["metrics"].get("load_duration") or 0) <= 500_000_000]
        summaries.append({
            "context": context, "kind": kind, "requests": len(items),
            "failures": [row["failure"] for row, _ in items if row["failure"]],
            "prompt_tokens_min": min(prompts) if prompts else None,
            "prompt_tokens_max": max(prompts) if prompts else None,
            "response_tokens_max": max((result["metrics"]["eval_count"] for _, result in valid), default=None),
            "response_allowance_reached": sum(row["response_at_allowance"] for row, _ in items),
            "non_stop_completion": sum(row["completion_reason"] not in (None, "stop") for row, _ in items),
            "latency_median_seconds": statistics.median(latency) if latency else None,
            "latency_p95_seconds": percentile(latency, .95),
            "latency_max_seconds": max(latency) if latency else None,
            "ttft_median_seconds": statistics.median(first_tokens) if first_tokens else None,
            "prompt_tokens_per_second_median": statistics.median(prompt_speeds) if prompt_speeds else None,
            "generation_tokens_per_second_median": statistics.median(generation_speeds) if generation_speeds else None,
            "cold_latency_median_seconds": statistics.median(cold) if cold else None,
            "warm_latency_median_seconds": statistics.median(warm) if warm else None,
            "peak_gpu_used_mib": max((sample["used_mib"] for row, _ in items
                                      for sample in row["samples"]), default=None),
            "peak_service_tree_rss_gib": round(max((sample["service_tree_rss"] or 0 for row, _ in items
                                                    for sample in row["samples"]), default=0) / 2**30, 3),
            "min_host_available_gib": round(min((sample["host_available_bytes"] for row, _ in items
                                                 for sample in row["samples"]), default=0) / 2**30, 3),
            "fully_gpu_resident": all(row["loaded_model"] and row["loaded_model"]["size_vram"] ==
                                      row["loaded_model"]["size"] for row, _ in items),
            "accepted_context": all(row["loaded_model"] and row["loaded_model"]["context_length"] == context
                                    for row, _ in items),
        })
    log = (root / "service" / "ollama.log").read_text(encoding="utf-8", errors="replace")
    matches = re.findall(r"llama_kv_cache: size =\s+([\d.]+) MiB.*?\(\s*(\d+) cells,\s+(\d+) layers.*?"
                         r"K \(([^)]+)\).*?V \(([^)]+)\)", log)
    caches = [{"mib": float(size), "cells": int(cells), "layers": int(layers),
               "key_type": key, "value_type": value} for size, cells, layers, key, value in matches]
    return {"state": status["state"], "began_utc": status["began_utc"],
            "cutoff_utc": status["cutoff_utc"], "baseline_gpu": status["baseline_gpu"],
            "request_count": len(wire), "record_count": len(status["records"]),
            "summaries": summaries, "cache_allocations": caches}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = summarize(args.run)
    if args.output:
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    else:
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
