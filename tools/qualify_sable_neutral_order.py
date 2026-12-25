"""Disposable model qualification for the opt-in neutral action-order candidate."""

import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import time
from pathlib import Path

from tools.qualify_sable_reading_choices import (CapturingOllama, bounded_request_timeout,
                                                  fixture, ordered_schema, write_private)
from yggdrasil.simulation import SYSTEM


def context_without_presentation_order(value):
    """Canonicalize only the action-card order inside opportunity projection."""
    if isinstance(value, dict):
        result = {key: context_without_presentation_order(item) for key, item in value.items()}
        if isinstance(value.get("opportunities"), dict):
            for key in ("here", "routes"):
                cards = result["opportunities"].get(key)
                if isinstance(cards, list):
                    result["opportunities"][key] = sorted(cards, key=lambda item: item.get("action", ""))
        return result
    if isinstance(value, list):
        return [context_without_presentation_order(item) for item in value]
    return value


def run(snapshot, output, *, execute, repeats, cutoff, advance_action=None,
        model_seed_offset=0, presentation_seed_offset=10_000, place_override=None):
    output = Path(output)
    if "data/qualification" not in output.resolve().as_posix().lower():
        raise ValueError("Private output must be under data/qualification")
    output.mkdir(parents=True, exist_ok=True)
    private = output / "private-requests.jsonl"
    if private.exists():
        raise FileExistsError("Refusing to append to an existing candidate run")
    baseline_config, baseline_choices, baseline_variants = fixture(
        snapshot, advance_action, place_override=place_override)
    baseline_doc = baseline_variants["observation_normal__decoder_normal"]["observation"]
    profile = {"model": baseline_config["model"], "context": baseline_config["context"],
               "output_tokens": baseline_config["tokens"], "temperature": 0.65,
               "thinking": bool(baseline_config.get("thinking", False))}
    model = CapturingOllama() if execute else None
    counts = Counter()
    summary = {"format": "sable-neutral-order-candidate-v1",
               "snapshot_sha256": hashlib.sha256(Path(snapshot).read_bytes()).hexdigest(),
        "state_variant": {"derived_action": advance_action, "place_override": place_override},
               "profile": profile, "candidate": "deterministic SHA-256 order by presentation seed, resident ID and world tick",
               "model_seed_offset": model_seed_offset,
               "presentation_seed_offset": presentation_seed_offset,
               "trials_executed": bool(execute), "scheduled": repeats, "accepted": 0,
               "invalid_responses": 0, "inference_errors": 0, "actions": {}}
    for index in range(repeats):
        model_seed = model_seed_offset + index + 1
        presentation_seed = presentation_seed_offset + index + 1
        config, choices, variants = fixture(snapshot, advance_action, presentation_seed,
                                            place_override=place_override)
        if config != baseline_config or set(choices) != set(baseline_choices):
            raise ValueError("Candidate changed matched configuration or offered action set")
        cell = variants["observation_normal__decoder_normal"]
        doc = cell["observation"]
        if (context_without_presentation_order({k: v for k, v in doc.items() if k != "choices"})
                != context_without_presentation_order({k: v for k, v in baseline_doc.items() if k != "choices"})
                or doc["choices"] != baseline_doc["choices"]):
            raise ValueError("Candidate changed action wording or non-presentation context")
        offered = list(doc["choices"])
        if len(offered) != len(baseline_choices) or set(offered) != set(baseline_choices):
            raise ValueError("Candidate omitted or duplicated an offered action")
        observation = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
        output_schema = ordered_schema(doc["choices"], offered)
        item = {"seed": model_seed, "presentation_seed": presentation_seed,
                "condition": "candidate_neutral_order", "observation_order": offered,
                "decoder_enum_order": offered, "observation": doc,
                "output_schema": output_schema, "attempts": []}
        if execute:
            attempt = {"attempt": 1, "system": SYSTEM}
            item["attempts"].append(attempt)
            model.attempt_record = attempt
            started = time.perf_counter()
            try:
                config = dict(config)
                config["timeout"] = bounded_request_timeout(config["timeout"], cutoff)
                proposal, metrics = model.complete(
                    SYSTEM, observation, output_schema, {**config, "seed": model_seed})
                choice = proposal.get("choice") if isinstance(proposal, dict) else None
                attempt.update({"response": proposal, "metrics": metrics,
                                "latency_ms": round((time.perf_counter() - started) * 1000, 1),
                                "valid": choice in baseline_choices})
                if choice in baseline_choices:
                    counts[choice.partition(":")[0]] += 1
                    summary["accepted"] += 1
                else:
                    summary["invalid_responses"] += 1
            except Exception as exc:
                attempt.update({"error_type": type(exc).__name__, "error": str(exc),
                                "latency_ms": round((time.perf_counter() - started) * 1000, 1)})
                summary["inference_errors"] += 1
            finally:
                model.attempt_record = None
        write_private(private, item)
    summary["actions"] = dict(counts)
    summary["legal_action_count"] = len(baseline_choices)
    (output / "public-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--repeats", type=int, default=8)
    parser.add_argument("--cutoff", required=True,
                        help="absolute UTC cutoff in ISO-8601 form")
    parser.add_argument("--derive-by-action")
    parser.add_argument("--place", choices=("home", "library", "crossroads", "garden",
                                                "workshop", "arrival", "north-wood", "west-wood",
                                                "wildflowers", "river-bridge", "east-bank", "lookout",
                                                "west-clearing"))
    parser.add_argument("--model-seed-offset", type=int, default=0)
    parser.add_argument("--presentation-seed-offset", type=int, default=10_000)
    args = parser.parse_args()
    cutoff = datetime.fromisoformat(args.cutoff.replace("Z", "+00:00")).timestamp()
    print(json.dumps(run(args.snapshot, args.output, execute=args.execute,
                         repeats=args.repeats, cutoff=cutoff,
                         advance_action=args.derive_by_action,
                         model_seed_offset=args.model_seed_offset,
                         presentation_seed_offset=args.presentation_seed_offset,
                         place_override=args.place), indent=2))
