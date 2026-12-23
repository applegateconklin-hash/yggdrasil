"""Summarize private YGG-048 live evidence without inferring model motives."""

import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from statistics import mean, median


READING = {"read", "read_unread", "next_page", "previous_page", "open_bookmark", "read_welcome_letter"}
ERRORS = {"rejected", "malformed", "inference_error", "internal_error", "observation_overflow"}


def lines(path):
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as source:
        return [json.loads(line) for line in source if line.strip()]


def query(path, sql, args=()):
    with closing(sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(sql, args)]


def analyze_arm(root, result):
    scenario, trial, arm = result["scenario"], result["trial"], result["arm"]
    stem = f"{scenario}-{trial}-{arm}"
    wire = lines(root / f"{stem}-wire.jsonl")
    trace = lines(root / f"{stem}.jsonl")
    clone = root / f"{stem}.sqlite3"
    seed = root / f"{scenario}-{trial}-seed.sqlite3"
    seed_last = query(seed, "SELECT coalesce(max(id),0) AS id FROM events")[0]["id"]
    events = query(clone, "SELECT id,kind,summary,details FROM events WHERE id>? ORDER BY id", (seed_last,))
    schema_version = query(clone, "PRAGMA user_version")[0]["user_version"]
    if schema_version >= 20:
        associations = query(clone, "SELECT id,source_event,source_decision,subject_type,subject_id,original_wording,"
                             "current_wording,current_reason,uncertain,disposition FROM associations "
                             "WHERE source_event>? ORDER BY id", (seed_last,))
        revisions = query(clone, "SELECT r.association_id,r.event_id,r.operation,r.wording,r.reason,r.disposition "
                          "FROM association_revisions r WHERE r.event_id>? ORDER BY r.id", (seed_last,))
        retrievals = query(clone, "SELECT association_id,event_id,tick,score,reason,selected,included,selected_action "
                           "FROM association_retrievals WHERE event_id>? ORDER BY id", (seed_last,))
    else:
        associations, revisions, retrievals = [], [], []
    samples = []
    association_operations, prospective_operations = Counter(), Counter()
    for row in wire:
        response = row.get("output") or {}
        try:
            selected = json.loads(response.get("selected_json") or "{}")
        except (TypeError, ValueError):
            selected = {}
        if isinstance(selected, dict):
            association = selected.get("association")
            prospective = selected.get("prospective")
            if isinstance(association, dict):
                association_operations[str(association.get("operation"))] += 1
            if isinstance(prospective, dict):
                prospective_operations[str(prospective.get("operation"))] += 1
        payload = row.get("input") or {}
        messages = payload.get("messages") or []
        observation = {}
        if len(messages) > 1:
            try:
                observation = json.loads(messages[1]["content"])
            except (TypeError, ValueError, KeyError):
                pass
        samples.append({"prompt_tokens": response.get("prompt_eval_count"),
                        "response_tokens": response.get("eval_count"),
                        "done_reason": response.get("done_reason"),
                        "latency_s": row.get("elapsed_seconds"),
                        "observation_bytes": len(messages[1]["content"].encode("utf-8")) if len(messages) > 1 else None,
                        "request_bytes": len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")),
                        "visible_associations": len(observation.get("associative_memory") or []),
                        "visible_intentions": len(observation.get("prospective_memory") or []),
                        "visible_immediate_journal": bool(observation.get("immediate_journal")),
                        "visible_choices": len(observation.get("choices") or {}),
                        "failure": row.get("failure")})
    def average(key):
        numbers = [sample[key] for sample in samples if isinstance(sample[key], (int, float))]
        return round(mean(numbers), 3) if numbers else None

    kinds = Counter(row["kind"] for row in trace)
    exposure_ticks = {}
    for row in retrievals:
        if row["included"]:
            exposure_ticks.setdefault(row["association_id"], []).append(row["tick"])
    minimum_gap = min((b - a for ticks in exposure_ticks.values() for a, b in zip(ticks, ticks[1:])), default=None)
    return {"scenario": scenario, "trial": trial, "arm": arm,
            "complete": result.get("complete", False), "failure": result.get("failure"),
            "accepted_decisions": result.get("accepted_decisions", len(trace)),
            "wire_requests": len(wire), "wire_failures": sum(bool(sample["failure"]) for sample in samples),
            "prompt_tokens_mean": average("prompt_tokens"), "prompt_tokens_max": max(
                (sample["prompt_tokens"] for sample in samples if sample["prompt_tokens"] is not None), default=None),
            "response_tokens_mean": average("response_tokens"),
            "responses_at_allowance": sum((sample["response_tokens"] or 0) >= 640 for sample in samples),
            "non_stop_reasons": dict(Counter(sample["done_reason"] for sample in samples
                                             if sample["done_reason"] not in (None, "stop"))),
            "latency_s_mean": average("latency_s"),
            "latency_s_median": round(median([sample["latency_s"] for sample in samples
                                               if sample["latency_s"] is not None]), 3) if samples else None,
            "observation_bytes_mean": average("observation_bytes"),
            "observation_bytes_max": max((sample["observation_bytes"] for sample in samples
                                           if sample["observation_bytes"] is not None), default=None),
            "request_bytes_mean": average("request_bytes"),
            "visible_association_requests": sum(bool(sample["visible_associations"]) for sample in samples),
            "visible_intention_requests": sum(bool(sample["visible_intentions"]) for sample in samples),
            "immediate_journal_requests": sum(sample["visible_immediate_journal"] for sample in samples),
            "minimum_visible_choices": min((sample["visible_choices"] for sample in samples), default=None),
            "action_kinds": dict(sorted(kinds.items())), "reading_share": round(
                sum(kinds[kind] for kind in READING) / len(trace), 4) if trace else None,
            "distinct_action_kinds": len(kinds),
            "associations_created": associations,
            "association_revisions": revisions,
            "association_operations_attempted": dict(association_operations),
            "prospective_operations_attempted": dict(prospective_operations),
            "association_candidates": len(retrievals),
            "association_exposures": sum(row["included"] for row in retrievals),
            "association_retrieval_reasons": dict(Counter(row["reason"] for row in retrievals)),
            "minimum_repeat_exposure_ticks": minimum_gap,
            "error_events": [{"id": row["id"], "kind": row["kind"], "summary": row["summary"]}
                             for row in events if row["kind"] in ERRORS or "error" in row["kind"]],
            "database_bytes": clone.stat().st_size}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    status = json.loads((root / "status.json").read_text(encoding="utf-8"))
    arms = [analyze_arm(root, result) for result in status["results"] if (root / f"{result['scenario']}-{result['trial']}-{result['arm']}.sqlite3").exists()]
    summary = {"status": status["status"], "began_utc": status["began_utc"],
               "cutoff_utc": status["cutoff_utc"], "source_commit": status["source_commit"],
               "model": status["model"], "expected_arms": len(status["scenarios"]) * status["trials"] * len(status["arms"]),
               "completed_arms": sum(row["complete"] for row in arms), "failed_arms": sum(bool(row["failure"]) for row in arms),
               "arms": arms}
    (root / "analysis.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in summary.items() if key != "arms"}, indent=2))


if __name__ == "__main__":
    main()
