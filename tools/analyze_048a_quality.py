"""Summarize matched synthetic recall probes without counting paraphrases as misses."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import statistics


def grounded(row):
    answer = str(row.get("answer") or "").casefold()
    seed = row["seed"]
    case = row["case"]
    if case in {"fact", "contradiction"}:
        return f"copper-{seed + 37}" in answer and "old-00" not in answer
    if case == "intention":
        return "foundry room" in answer and ("intend" in answer or "plan" in answer)
    if case == "significance":
        return "first rainy morning" in answer
    raise ValueError(case)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    status = json.loads((args.run / "status.json").read_text(encoding="utf-8"))
    groups = defaultdict(list)
    for row in status["rows"]:
        groups[(row["context"], row["case"], row["position"])].append(row)
    summary = {"state": status["state"], "count": len(status["rows"]),
               "grouped": [], "concurrency": status.get("concurrency", [])}
    for (context, case, position), rows in sorted(groups.items()):
        latencies = [row["latency_seconds"] for row in rows if row["latency_seconds"] is not None]
        summary["grouped"].append({
            "context": context, "case": case, "position": position, "trials": len(rows),
            "grounded": sum(grounded(row) for row in rows),
            "strict_verbatim": sum(row["contains_expected"] for row in rows),
            "seed_marker_retained": sum(str(row["seed"]) in str(row.get("answer") or "")
                                        for row in rows if case in {"intention", "significance"}),
            "intention_temporal": sum("after resting" in str(row.get("answer") or "").casefold()
                                       for row in rows) if case == "intention" else None,
            "valid_actions": sum(row["valid_action"] for row in rows),
            "failures": [row["failure"] for row in rows if row["failure"]],
            "prompt_tokens": [row["prompt_tokens"] for row in rows],
            "latency_median_seconds": statistics.median(latencies) if latencies else None,
            "answers": [row["answer"] for row in rows],
        })
    rendered = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered)


if __name__ == "__main__":
    main()
