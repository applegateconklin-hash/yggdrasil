"""Summarize captured YGG-047 model calls and resident events without scoring compliance."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sqlite3
from statistics import mean, median


def rows(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def summarize(root):
    status = json.loads((root / "status.json").read_text(encoding="utf-8"))
    groups = defaultdict(lambda: {"trials": 0, "complete_trials": 0, "decisions": 0,
                                  "errors": [], "prompt_tokens": [], "response_tokens": [],
                                  "latency_seconds": [], "actions": Counter(),
                                  "journal_exposures": 0, "prospective_exposures": 0,
                                  "prospective_creations": 0, "prospective_revisions": 0,
                                  "revision_operations": Counter(),
                                  "retrieval_rows": 0, "included_retrievals": 0,
                                  "repeat_exposures": 0,
                                  "longest_same_action_streak": 0,
                                  "truncated_responses": 0})
    for result in status["results"]:
        key = (result["scenario"], result["arm"])
        group = groups[key]
        stem = f"{result['scenario']}-{result['trial']}-{result['arm']}"
        database = Path(result.get("database", root / f"{stem}.sqlite3"))
        trace_path = Path(result.get("trace", root / f"{stem}.jsonl"))
        wire_path = Path(result.get("wire", root / f"{stem}-wire.jsonl"))
        group["trials"] += 1
        group["complete_trials"] += bool(result.get("complete"))
        if result.get("failure"):
            group["errors"].append({"trial": result["trial"], "error": result["failure"]})
        elif not result.get("complete") and database.exists():
            with sqlite3.connect(database) as db:
                last_error = db.execute("SELECT kind,summary FROM events WHERE origin='system' "
                                        "AND kind IN ('rejected','inference_error','malformed') "
                                        "ORDER BY id DESC LIMIT 1").fetchone()
            group["errors"].append({"trial": result["trial"], "error":
                                     ": ".join(last_error) if last_error else "incomplete without system error"})
        if not trace_path.exists():
            continue
        trace = rows(trace_path)
        wire = rows(wire_path)
        group["decisions"] += len(trace)
        group["actions"].update(event["kind"] for event in trace)
        streak = 0
        prior = None
        for event in trace:
            streak = streak + 1 if event["kind"] == prior else 1
            prior = event["kind"]
            group["longest_same_action_streak"] = max(group["longest_same_action_streak"], streak)
        if trace:
            with sqlite3.connect(database) as db:
                first = trace[0]["id"]
                for operation, count in db.execute(
                    "SELECT operation,count(*) FROM prospective_revisions WHERE event_id>=? "
                    "GROUP BY operation", (first,)):
                    group["prospective_creations" if operation == "create" else "prospective_revisions"] += count
                    group["revision_operations"][operation] += count
                audit = db.execute("SELECT count(*),coalesce(sum(included),0) "
                                   "FROM prospective_retrievals WHERE event_id>=?", (first,)).fetchone()
                group["retrieval_rows"] += audit[0]
                group["included_retrievals"] += audit[1]
                group["repeat_exposures"] += db.execute(
                    "SELECT coalesce(sum(n-1),0) FROM (SELECT count(*) AS n "
                    "FROM prospective_retrievals WHERE event_id>=? AND included=1 "
                    "GROUP BY intention_id HAVING n>1)", (first,)).fetchone()[0]
        for event in trace:
            details = json.loads(event["details"])
            group["journal_exposures"] += "immediate_journal_source_event" in details
        for request in wire:
            if request.get("failure"):
                group["errors"].append({"trial": result["trial"], "error": request["failure"]})
            output = request.get("output", {})
            if type(output.get("prompt_eval_count")) is int:
                group["prompt_tokens"].append(output["prompt_eval_count"])
            if type(output.get("eval_count")) is int:
                group["response_tokens"].append(output["eval_count"])
            if type(request.get("elapsed_seconds")) in (int, float):
                group["latency_seconds"].append(request["elapsed_seconds"])
            group["truncated_responses"] += output.get("eval_count") == 640
            try:
                observation = json.loads(request["input"]["messages"][1]["content"])
            except (KeyError, IndexError, ValueError, TypeError):
                continue
            group["prospective_exposures"] += bool(observation.get("prospective_memory"))
    result = {"source_status": status["status"], "cutoff_utc": status["cutoff_utc"], "groups": {}}
    for (scenario, arm), group in sorted(groups.items()):
        action_total = sum(group["actions"].values())
        result["groups"][f"{scenario}/{arm}"] = {
            **{key: group[key] for key in ("trials", "complete_trials", "decisions", "errors",
                                             "journal_exposures", "prospective_exposures",
                                             "prospective_creations", "prospective_revisions",
                                             "retrieval_rows", "included_retrievals", "repeat_exposures",
                                             "truncated_responses", "longest_same_action_streak")},
            "actions": dict(group["actions"]),
            "revision_operations": dict(group["revision_operations"]),
            "action_diversity": len(group["actions"]),
            "top_action_share": (max(group["actions"].values()) / action_total
                                 if action_total else None),
            "reading_action_share": (sum(value for action, value in group["actions"].items()
                                         if action in {"read", "read_unread", "next_page"}) / action_total
                                     if action_total else None),
            "prompt_tokens_mean": mean(group["prompt_tokens"]) if group["prompt_tokens"] else None,
            "prompt_tokens_max": max(group["prompt_tokens"], default=None),
            "response_tokens_mean": mean(group["response_tokens"]) if group["response_tokens"] else None,
            "latency_seconds_median": median(group["latency_seconds"]) if group["latency_seconds"] else None,
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    report = summarize(args.directory)
    destination = args.directory / "analysis.json"
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(destination)


if __name__ == "__main__":
    main()
