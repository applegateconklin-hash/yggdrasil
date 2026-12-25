"""Disposable model qualification for the opt-in neutral action-order candidate."""

import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import sqlite3
import tempfile
import time
from pathlib import Path
from contextlib import closing

from tools.mimir_accelerated import VirtualClock
from tools.qualify_sable_reading_choices import (CapturingOllama, NoInference,
                                                  bounded_request_timeout, fixture,
                                                  write_private)
from yggdrasil.actions import schema as action_schema
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.simulation import SYSTEM


SCENARIOS = {
    "fresh": {"label": "New resident, no reading history"},
    "reading": {"label": "Resident currently reading"},
    "workshop": {"label": "Resident at workshop", "place_override": "workshop"},
    "project": {"label": "Resident with unfinished project", "advance_action": "intent_start",
                "advance_data": {"title": "Map the woodland paths",
                                 "body": "Survey the north trail."}},
    "companion": {"label": "Resident with a companion", "place_override": "garden"},
    "many_actions": {"label": "Resident with numerous available actions", "place_override": "home"},
}


def create_fresh_source(template, destination):
    """Create a new disposable world and awaken through the ordinary action path."""
    template = Path(template)
    with closing(sqlite3.connect("file:" + template.resolve().as_posix() + "?mode=ro", uri=True)) as source:
        source.row_factory = sqlite3.Row
        template_state = json.loads(source.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
        definition = source.execute(
            "SELECT world_type,environment_preset,seed,configuration FROM world_definition WHERE id=1"
        ).fetchone()
    world_configuration = json.loads(definition["configuration"])
    store = Store(destination, world_type=definition["world_type"],
                  environment_preset=definition["environment_preset"],
                  terrain_seed=definition["seed"], world_configuration=world_configuration)
    sim = None
    try:
        with store.transaction() as db:
            state = store.state(db)
            # Match the source inference and cognitive profile while keeping all
            # resident history and book progress from the new database empty.
            state["config"] = dict(template_state["config"])
            state["config"]["paused"] = True
            store.save(db, state)
        sim = Simulation(store, NoInference(), LocalArchive(store),
                         clock=VirtualClock(0), held=True, controlled=True)
        with store.transaction() as db:
            state = store.state(db)
            _, offered, *_ = sim.prepare_decision(db, state)
            if set(offered) != {"awaken"}:
                raise AssertionError("Fresh world did not offer only ordinary awakening")
            sim.actions.execute(db, state,
                                {"choice": "awaken", "title": "Alder",
                                 "body": "I am beginning a new life."},
                                "neutral-order-fixture-awakening", {})
            if state["identity"] is None:
                raise AssertionError("Ordinary awakening did not establish a resident")
            if db.execute("SELECT count(*) FROM reading_progress").fetchone()[0] != 0:
                raise AssertionError("Fresh fixture unexpectedly has reading progress")
            if db.execute("SELECT count(*) FROM local_passages").fetchone()[0] != 0:
                raise AssertionError("Fresh fixture unexpectedly has passage history")
    finally:
        if sim is not None:
            sim.stop()
        store.close()
    return Path(destination)


def scenario_fixture(snapshot, scenario, action_order_seed=None, *, source_override=None):
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown neutral-order scenario: {scenario}")
    spec = SCENARIOS[scenario]
    source = source_override or snapshot
    return fixture(source, advance_action=spec.get("advance_action"),
                   advance_data=spec.get("advance_data"),
                   place_override=spec.get("place_override"),
                   action_order_seed=action_order_seed)


def prepare_matched(snapshot, output, *, repeats=8, scenarios=tuple(SCENARIOS)):
    """Seal paired requests without model or inference-service access."""
    output = Path(output)
    if "data/qualification" not in output.resolve().as_posix().lower():
        raise ValueError("Private output must be under data/qualification")
    if type(repeats) is not int or not 1 <= repeats <= 100:
        raise ValueError("Matched preparation requires 1-100 paired seeds per scenario")
    output.mkdir(parents=True, exist_ok=True)
    private = output / "private-matched-requests.jsonl"
    if private.exists():
        raise FileExistsError("Refusing to append to an existing matched preparation")
    prepared = 0
    summary = {"format": "sable-neutral-action-matched-preflight-v1",
               "source_snapshot_sha256": hashlib.sha256(Path(snapshot).read_bytes()).hexdigest(),
               "trial_executed": False, "inference_contacted": False,
               "repeats_per_scenario": repeats, "scenarios": {},
               "conditions": ["existing_order", "neutral_order"]}
    with tempfile.TemporaryDirectory(prefix="sable-neutral-preflight-") as temporary:
        fresh = create_fresh_source(snapshot, Path(temporary) / "fresh.sqlite3")
        for scenario_index, scenario in enumerate(scenarios):
            if scenario not in SCENARIOS:
                raise ValueError(f"Unknown neutral-order scenario: {scenario}")
            source = fresh if scenario == "fresh" else Path(snapshot)
            normal_config, normal_choices, normal_variants = scenario_fixture(source, scenario)
            normal_doc = normal_variants["observation_normal__decoder_normal"]["observation"]
            scenario_summary = {"label": SCENARIOS[scenario]["label"],
                                "source_sha256": hashlib.sha256(Path(source).read_bytes()).hexdigest(),
                                "legal_action_count": len(normal_choices),
                                "offered_action_prefix_counts": dict(sorted(Counter(
                                    key.partition(":")[0] for key in normal_choices).items())),
                                "action_ids_sha256": hashlib.sha256(
                                    "\n".join(sorted(normal_choices)).encode()).hexdigest(),
                                "paired_seeds": repeats, "requests_prepared": 0,
                                "order_changed_pairs": 0, "requests_sha256": [],
                                "prepared_conditions": ["existing_order", "neutral_order"]}
            for repeat in range(repeats):
                model_seed = repeat + 1
                presentation_seed = 10_001 + repeat
                neutral_config, neutral_choices, neutral_variants = scenario_fixture(
                    source, scenario, action_order_seed=presentation_seed)
                neutral_doc = neutral_variants[
                    "observation_normal__decoder_normal"]["observation"]
                if normal_config != neutral_config:
                    raise ValueError(f"Model/settings changed in {scenario}")
                if normal_choices != neutral_choices:
                    raise ValueError(f"Action IDs or descriptions changed in {scenario}")
                if {key: normal_doc[key] for key in normal_doc if key != "choices"} != {
                        key: neutral_doc[key] for key in neutral_doc if key != "choices"}:
                    raise ValueError(f"Non-choice model context changed in {scenario}")
                if normal_doc["choices"] != neutral_doc["choices"]:
                    raise ValueError(f"Choice wording changed in {scenario}")
                existing_order = list(normal_doc["choices"])
                neutral_order = list(neutral_doc["choices"])
                if existing_order != neutral_order:
                    scenario_summary["order_changed_pairs"] += 1
                # Compare presentation order while holding the constrained
                # decoder enum at the ordinary offered-action order.
                pair = (("existing_order", normal_doc, existing_order, None),
                        ("neutral_order", neutral_doc, existing_order, presentation_seed))
                if (repeat + scenario_index) % 2:
                    pair = tuple(reversed(pair))
                for condition, doc, enum_order, pseed in pair:
                    request = {"model": normal_config["model"], "system": SYSTEM,
                               "observation": json.dumps(doc, ensure_ascii=False, separators=(",", ":")),
                               "output_schema": action_schema(normal_choices),
                               "options": {"num_ctx": normal_config["context"],
                                           "num_predict": normal_config["tokens"],
                                           "temperature": 0.65, "seed": model_seed},
                               "observation_order": list(doc["choices"]),
                               "decoder_enum_order": enum_order,
                               "presentation_seed": pseed}
                    canonical = json.dumps(request, ensure_ascii=False, sort_keys=True,
                                           separators=(",", ":")).encode()
                    digest = hashlib.sha256(canonical).hexdigest()
                    record = {"scenario": scenario, "repeat": repeat,
                              "model_seed": model_seed, "condition": condition,
                              "request": request, "request_sha256": digest,
                              "trial_executed": False}
                    write_private(private, record)
                    scenario_summary["requests_sha256"].append(digest)
                    scenario_summary["requests_prepared"] += 1
                    prepared += 1
            summary["scenarios"][scenario] = scenario_summary
    raw = private.read_bytes()
    summary["private_requests_sha256"] = hashlib.sha256(raw).hexdigest()
    summary["total_requests_prepared"] = prepared
    summary["profile"] = {"model": "qwen3.8:27b", "thinking": False,
                          "context": 4096, "output_tokens": 640, "temperature": 0.65}
    (output / "public-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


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
        model_seed_offset=0, presentation_seed_offset=10_000, place_override=None,
        scenario="reading"):
    output = Path(output)
    if "data/qualification" not in output.resolve().as_posix().lower():
        raise ValueError("Private output must be under data/qualification")
    output.mkdir(parents=True, exist_ok=True)
    private = output / "private-requests.jsonl"
    if private.exists():
        raise FileExistsError("Refusing to append to an existing candidate run")
    spec = SCENARIOS.get(scenario)
    if spec is None:
        raise ValueError(f"Unknown neutral-order scenario: {scenario}")
    with tempfile.TemporaryDirectory(prefix="sable-neutral-source-") as temporary:
        source = Path(snapshot)
        if scenario == "fresh":
            source = create_fresh_source(snapshot, Path(temporary) / "fresh-world.sqlite3")
        effective_action = advance_action if advance_action is not None else spec.get("advance_action")
        effective_place = place_override if place_override is not None else spec.get("place_override")
        effective_data = spec.get("advance_data") if effective_action == spec.get("advance_action") else None
        baseline_config, baseline_choices, baseline_variants = fixture(
            source, effective_action, place_override=effective_place, advance_data=effective_data)
        baseline_doc = baseline_variants["observation_normal__decoder_normal"]["observation"]
        profile = {"model": baseline_config["model"], "context": baseline_config["context"],
                   "output_tokens": baseline_config["tokens"], "temperature": 0.65,
                   "thinking": bool(baseline_config.get("thinking", False))}
        model = CapturingOllama() if execute else None
        counts = Counter()
        summary = {"format": "sable-neutral-order-candidate-v1",
                   "snapshot_sha256": hashlib.sha256(Path(source).read_bytes()).hexdigest(),
                   "scenario": scenario, "scenario_label": spec["label"],
                   "state_variant": {"derived_action": effective_action,
                                     "place_override": effective_place},
                   "profile": profile, "candidate": "deterministic SHA-256 order v2 by presentation seed, resident ID and canonical world tick",
                   "model_seed_offset": model_seed_offset,
                   "presentation_seed_offset": presentation_seed_offset,
                   "trials_executed": bool(execute), "scheduled": repeats, "accepted": 0,
                   "invalid_responses": 0, "inference_errors": 0, "actions": {}}
        for index in range(repeats):
            model_seed = model_seed_offset + index + 1
            presentation_seed = presentation_seed_offset + index + 1
            config, choices, variants = fixture(source, effective_action, presentation_seed,
                                                place_override=effective_place,
                                                advance_data=effective_data)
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
            decoder_order = list(baseline_choices)
            output_schema = action_schema(baseline_choices)
            item = {"seed": model_seed, "presentation_seed": presentation_seed,
                    "condition": "candidate_neutral_order", "observation_order": offered,
                    "decoder_enum_order": decoder_order, "observation": doc,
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
    parser.add_argument("--cutoff",
                        help="absolute UTC cutoff in ISO-8601 form")
    parser.add_argument("--prepare-matched", action="store_true",
                        help="seal paired existing-vs-neutral requests")
    parser.add_argument("--derive-by-action")
    parser.add_argument("--place", choices=("home", "library", "crossroads", "garden",
                                                "workshop", "arrival", "north-wood", "west-wood",
                                                "wildflowers", "river-bridge", "east-bank", "lookout",
                                                "west-clearing"))
    parser.add_argument("--scenario", choices=tuple(SCENARIOS), default="reading")
    parser.add_argument("--model-seed-offset", type=int, default=0)
    parser.add_argument("--presentation-seed-offset", type=int, default=10_000)
    args = parser.parse_args()
    if args.prepare_matched:
        if args.execute:
            parser.error("Matched offline preparation cannot execute inference; use a separately cleared qualification runner")
        print(json.dumps(prepare_matched(args.snapshot, args.output, repeats=args.repeats), indent=2))
        raise SystemExit(0)
    if not args.cutoff:
        parser.error("--cutoff is required for candidate model trials")
    cutoff = datetime.fromisoformat(args.cutoff.replace("Z", "+00:00")).timestamp()
    print(json.dumps(run(args.snapshot, args.output, execute=args.execute,
                         repeats=args.repeats, cutoff=cutoff,
                         advance_action=args.derive_by_action,
                         model_seed_offset=args.model_seed_offset,
                         presentation_seed_offset=args.presentation_seed_offset,
                         place_override=args.place, scenario=args.scenario), indent=2))
