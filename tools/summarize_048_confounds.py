"""Aggregate private YGG-048 A-H worlds without exporting resident-authored text."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import mean, median

from tools.analyze_048_live import READING, analyze_arm, lines, query


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[min(len(ordered) - 1, max(0, int((len(ordered) - 1) * fraction)))], 3)


def arm_metrics(root, result):
    row = analyze_arm(root, result)
    stem = f"{result['scenario']}-{result['trial']}-{result['arm']}"
    world = root / f"{stem}.sqlite3"
    seed = root / f"{result['scenario']}-{result['trial']}-seed.sqlite3"
    seed_last = query(seed, "SELECT coalesce(max(id),0) AS id FROM events")[0]["id"]
    events = query(world, "SELECT id,details FROM events WHERE id>?", (seed_last,))
    rejections = Counter()
    for event in events:
        try:
            details = json.loads(event["details"] or "{}")
        except (TypeError, ValueError):
            continue
        for rejection in details.get("optional_memory_rejections") or ():
            rejections[(rejection.get("field"), rejection.get("reason"))] += 1
    schema = query(world, "PRAGMA user_version")[0]["user_version"]
    intentions = (query(world, "SELECT count(*) AS n FROM prospective_intentions WHERE source_event>?",
                        (seed_last,))[0]["n"] if schema >= 19 else 0)
    wire = lines(root / f"{stem}-wire.jsonl")
    prompt = [item["output"]["prompt_eval_count"] for item in wire
              if isinstance((item.get("output") or {}).get("prompt_eval_count"), int)]
    response = [item["output"]["eval_count"] for item in wire
                if isinstance((item.get("output") or {}).get("eval_count"), int)]
    latency = [item["elapsed_seconds"] for item in wire
               if isinstance(item.get("elapsed_seconds"), (int, float))]
    return {"scenario": result["scenario"], "trial": result["trial"], "arm": result["arm"],
            "accepted_decisions": row["accepted_decisions"], "wire_requests": row["wire_requests"],
            "wire_failures": row["wire_failures"], "action_kinds": row["action_kinds"],
            "reading_decisions": sum(row["action_kinds"].get(kind, 0) for kind in READING),
            "associations_created": len(row["associations_created"]),
            "intentions_created": intentions,
            "association_exposures": row["association_exposures"],
            "visible_association_requests": row["visible_association_requests"],
            "visible_intention_requests": row["visible_intention_requests"],
            "immediate_journal_requests": row["immediate_journal_requests"],
            "association_operations": row["association_operations_attempted"],
            "prospective_operations": row["prospective_operations_attempted"],
            "optional_rejections": {f"{field}: {reason}": count
                                    for (field, reason), count in sorted(rejections.items())},
            "error_events": len(row["error_events"]),
            "responses_at_allowance": row["responses_at_allowance"],
            "observation_bytes_max": row["observation_bytes_max"],
            "prompt_tokens": prompt, "response_tokens": response, "latency_seconds": latency}


def aggregate(rows):
    kinds = Counter()
    association_ops = Counter()
    prospective_ops = Counter()
    rejections = Counter()
    for row in rows:
        kinds.update(row["action_kinds"])
        association_ops.update(row["association_operations"])
        prospective_ops.update(row["prospective_operations"])
        rejections.update(row["optional_rejections"])
    prompt = [value for row in rows for value in row["prompt_tokens"]]
    response = [value for row in rows for value in row["response_tokens"]]
    latency = [value for row in rows for value in row["latency_seconds"]]
    accepted = sum(row["accepted_decisions"] for row in rows)
    return {"arms": len(rows), "accepted_decisions": accepted,
            "wire_requests": sum(row["wire_requests"] for row in rows),
            "wire_failures": sum(row["wire_failures"] for row in rows),
            "reading_decisions": sum(row["reading_decisions"] for row in rows),
            "reading_share": round(sum(row["reading_decisions"] for row in rows) / accepted, 4) if accepted else None,
            "action_kinds": dict(sorted(kinds.items())), "distinct_action_kinds": len(kinds),
            "associations_created": sum(row["associations_created"] for row in rows),
            "intentions_created": sum(row["intentions_created"] for row in rows),
            "association_exposures": sum(row["association_exposures"] for row in rows),
            "visible_association_requests": sum(row["visible_association_requests"] for row in rows),
            "visible_intention_requests": sum(row["visible_intention_requests"] for row in rows),
            "immediate_journal_requests": sum(row["immediate_journal_requests"] for row in rows),
            "association_operations": dict(sorted(association_ops.items())),
            "prospective_operations": dict(sorted(prospective_ops.items())),
            "optional_rejections": dict(sorted(rejections.items())),
            "error_events": sum(row["error_events"] for row in rows),
            "responses_at_allowance": sum(row["responses_at_allowance"] for row in rows),
            "observation_bytes_max": max((row["observation_bytes_max"] or 0 for row in rows), default=0),
            "prompt_tokens_mean": round(mean(prompt), 2) if prompt else None,
            "prompt_tokens_max": max(prompt, default=None),
            "response_tokens_mean": round(mean(response), 2) if response else None,
            "response_tokens_max": max(response, default=None),
            "latency_seconds_median": round(median(latency), 3) if latency else None,
            "latency_seconds_p95": percentile(latency, .95),
            "latency_seconds_max": max(latency, default=None)}


def summarize(root):
    status = json.loads((root / "status.json").read_text(encoding="utf-8"))
    complete = [row for row in status["results"] if row.get("complete")]
    arms = [arm_metrics(root, row) for row in complete]
    groups = defaultdict(list)
    for row in arms:
        groups[(row["scenario"], row["arm"])].append(row)
    matched = defaultdict(dict)
    for row in arms:
        if row["scenario"] == "unscripted":
            matched[row["trial"]][row["arm"]] = row
    deltas = defaultdict(list)
    for seed in matched.values():
        baseline = seed.get("B_candidate_disabled")
        if baseline:
            for arm, row in seed.items():
                if arm != "B_candidate_disabled" and row["accepted_decisions"] and baseline["accepted_decisions"]:
                    delta = row["reading_decisions"] / row["accepted_decisions"] - baseline["reading_decisions"] / baseline["accepted_decisions"]
                    deltas[arm].append(delta)
    return {"source_commit": status["source_commit"], "status": status["status"],
            "began_utc": status["began_utc"], "cutoff_utc": status["cutoff_utc"],
            "expected_arms": len(status["scenarios"]) * status["trials"] * len(status["arms"]),
            "completed_arms": len(complete),
            "failed_arms": sum(bool(row.get("failure")) for row in status["results"]),
            "groups": {scenario: {arm: aggregate(group) for (s, arm), group in sorted(groups.items()) if s == scenario}
                       for scenario in status["scenarios"]},
            "unscripted_paired_reading_deltas_vs_B": {arm: {"seeds": len(values),
                "mean_percentage_points": round(100 * mean(values), 2),
                "per_seed_percentage_points": [round(100 * value, 2) for value in values]}
                for arm, values in sorted(deltas.items())}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    summary = summarize(args.root.resolve())
    payload = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(payload, encoding="utf-8")
    print(json.dumps({key: value for key, value in summary.items() if key != "groups"}, indent=2))


if __name__ == "__main__":
    main()
