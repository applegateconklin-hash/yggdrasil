"""Validate and summarize private, matched Sable 2x2 trial evidence."""

import argparse
import hashlib
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from tools.qualify_sable_reading_choices import condition_schedule


CELLS = (
    "observation_normal__decoder_normal",
    "observation_reversed__decoder_normal",
    "observation_normal__decoder_reversed",
    "observation_reversed__decoder_reversed",
)
METRICS = ("read_unread", "next_page", "total_reading", "other_actions")


def _load_run(path):
    path = Path(path)
    summary = json.loads((path / "public-summary.json").read_text(encoding="utf-8"))
    records = [json.loads(line) for line in (path / "private-requests.jsonl").read_text(encoding="utf-8").splitlines()
               if line.strip()]
    if not summary.get("trials_executed"):
        raise ValueError(f"Run is not model-executed: {path.name}")
    indexed = defaultdict(dict)
    profile = None
    observed_schedule = []
    for record in records:
        condition = record.get("condition")
        request = record.get("request", {})
        if condition not in CELLS:
            raise ValueError("Unknown or missing condition in private evidence")
        seed = request.get("options", {}).get("seed")
        if type(seed) is not int or seed < 0:
            raise ValueError("A nonnegative paired seed is missing")
        if seed in indexed[condition]:
            raise ValueError("Duplicate seed within condition")
        observed_schedule.append((seed, condition))
        obs = request.get("observation")
        enum_order = request.get("decoder_enum_order")
        obs_order = request.get("observation_order")
        schema = request.get("output_schema")
        if not isinstance(obs, str) or not isinstance(enum_order, list) or not isinstance(obs_order, list):
            raise ValueError("Request order evidence is incomplete")
        obs_doc = json.loads(obs)
        actual_orders = [list(group["properties"]["choice"]["enum"])
                         for group in schema.get("anyOf", [])]
        flattened = [item for group in actual_orders for item in group]
        if set(flattened) != set(obs_order) or len(flattened) != len(obs_order):
            raise ValueError("Recorded decoder enum does not preserve the legal action set")
        position = {key: index for index, key in enumerate(enum_order)}
        if any(enum != sorted(enum, key=position.__getitem__) for enum in actual_orders):
            raise ValueError("Serialized enum order differs from recorded decoder order")
        if list(obs_doc.get("choices", {})) != obs_order:
            raise ValueError("Serialized observation order differs from recorded offer order")
        expected_obs_reverse = condition.startswith("observation_reversed")
        expected_enum_reverse = condition.endswith("decoder_reversed")
        source_order = summary.get("source_offer_order") or summary.get("conditions", {}).get(
            "observation_normal__decoder_normal", {}).get("observation_order")
        if source_order and obs_order != (list(reversed(source_order)) if expected_obs_reverse else source_order):
            raise ValueError("Observation order does not match the named condition")
        if source_order and enum_order != (list(reversed(source_order)) if expected_enum_reverse else source_order):
            raise ValueError("Decoder order does not match the named condition")
        successful = None
        invalid = 0
        chat_count = 0
        error_count = 0
        for attempt in record.get("attempts", []):
            payload = attempt.get("actual_chat_payload")
            if not isinstance(payload, dict):
                if attempt.get("error_type"):
                    error_count += 1
                    continue
                raise ValueError("Exact actual /api/chat payload is missing")
            chat_count += 1
            if (payload.get("model") != request.get("model")
                    or payload.get("messages", [{}, {}])[-1].get("content") != obs
                    or payload.get("messages", [{}, {}])[0].get("content") != attempt.get("system")
                    or payload.get("format") != schema
                    or payload.get("options", {}).get("seed") != seed):
                raise ValueError("Actual Ollama request differs from the recorded paired request")
            options = payload.get("options", {})
            current_profile = (payload.get("model"), options.get("num_ctx"), options.get("num_predict"),
                               options.get("temperature"), payload.get("think"))
            if profile is None:
                profile = current_profile
            elif profile != current_profile:
                raise ValueError("Matched model configuration differs between decisions")
            if attempt.get("valid") is True:
                choice = attempt.get("response", {}).get("choice")
                if choice not in obs_doc.get("choices", {}):
                    raise ValueError("An attempt marked valid selected an unoffered action")
                if successful is None:
                    successful = choice
            elif "response" in attempt:
                invalid += 1
            elif "error_type" in attempt:
                error_count += 1
        if len(record.get("attempts", [])) != 1:
            raise ValueError("Matched sampling requires exactly one attempt per seed and condition")
        indexed[condition][seed] = {"choice": successful, "invalid_responses": invalid,
                                    "chat_attempts": chat_count, "errors": error_count,
                                    "observation": obs_doc, "schema": schema,
                                    "observation_order": obs_order, "enum_order": enum_order}
    scheduled = summary.get("seed_block_order")
    if not isinstance(scheduled, list):
        raise ValueError("Interleaved seed-block order is missing")
    expected_schedule = [(block.get("seed"), condition)
                         for block in scheduled for condition in block.get("conditions", [])]
    if observed_schedule != expected_schedule:
        raise ValueError("Private request sequence differs from the recorded interleaved schedule")
    order_offset = summary.get("order_offset")
    for index, block in enumerate(scheduled):
        expected_conditions = [name for name, _ in condition_schedule(list((name, None) for name in CELLS),
                                                                      index, order_offset)]
        if block.get("seed") != index + 1 or block.get("conditions") != expected_conditions:
            raise ValueError("Recorded seed block is not the expected counterbalanced order")
    return summary, indexed, profile


def _selected_metrics(choice):
    if choice is None:
        return {name: None for name in METRICS}
    kind = choice.partition(":")[0]
    reading = kind in {"read", "read_unread", "next_page"}
    return {"read_unread": float(kind == "read_unread"),
            "next_page": float(kind == "next_page"),
            "total_reading": float(reading), "other_actions": float(not reading)}


def _mean(values):
    return sum(values) / len(values) if values else None


def _schema_shape(value, *, choice_enum=False):
    if isinstance(value, dict):
        return {key: _schema_shape(item, choice_enum=(key == "choice"))
                for key, item in value.items() if not (choice_enum and key == "enum")}
    if isinstance(value, list):
        return [_schema_shape(item, choice_enum=choice_enum) for item in value]
    return value


def _bootstrap_ci(values, *, seed, samples=10_000):
    if not values:
        return None
    rng = random.Random(seed)
    means = sorted(_mean([rng.choice(values) for _ in values]) for _ in range(samples))
    return [means[int(samples * .025)], means[min(samples - 1, int(samples * .975))]]


def analyze(run_paths):
    runs = []
    for path in run_paths:
        summary, indexed, profile = _load_run(path)
        runs.append((Path(path).name, summary, indexed, profile))
    source_hashes = {item[1].get("snapshot_sha256") for item in runs}
    if len(source_hashes) != 1:
        raise ValueError("All arms and state variants must originate from the same sealed snapshot")
    profiles = {item[3] for item in runs}
    if len(profiles) != 1:
        raise ValueError("Model profile changed across matched runs")
    state_summary = []
    paired = {metric: {"observation_order": defaultdict(list),
                       "decoder_enum_order": defaultdict(list), "interaction": defaultdict(list)}
              for metric in METRICS}
    for label, summary, indexed, _ in runs:
        seed_sets = [set(indexed.get(cell, {})) for cell in CELLS]
        if not all(seed_sets) or any(value != seed_sets[0] for value in seed_sets[1:]):
            raise ValueError(f"Condition seed sets are not matched for saved state {label}")
        for seed in seed_sets[0]:
            baseline = indexed[CELLS[0]][seed]
            base_doc = baseline["observation"]
            base_schema = baseline["schema"]
            base_choices = base_doc.get("choices", {})
            for cell in CELLS:
                item = indexed[cell][seed]
                doc = item["observation"]
                if ({key: value for key, value in doc.items() if key != "choices"}
                        != {key: value for key, value in base_doc.items() if key != "choices"}
                        or doc.get("choices", {}) != base_choices):
                    raise ValueError("Context or offered wording differs across matched cells")
                if _schema_shape(item["schema"]) != _schema_shape(base_schema):
                    raise ValueError("Output schema structure differs across matched cells")
        state_counts = {}
        for cell in CELLS:
            rows = indexed[cell]
            accepted = [row for row in rows.values() if row["choice"] is not None]
            outcomes = Counter(row["choice"].partition(":")[0] for row in accepted)
            invalid = sum(row["invalid_responses"] for row in rows.values())
            errors = sum(row["errors"] for row in rows.values())
            chats = sum(row["chat_attempts"] for row in rows.values())
            state_counts[cell] = {"scheduled_seeds": len(rows), "accepted": len(accepted),
                                  "read_unread": outcomes["read_unread"],
                                  "next_page": outcomes["next_page"],
                                  "total_reading": outcomes["read"] + outcomes["read_unread"] + outcomes["next_page"],
                                  "other_actions": len(accepted) - outcomes["read"] - outcomes["read_unread"] - outcomes["next_page"],
                                  "invalid_responses": invalid, "inference_errors": errors,
                                  "chat_attempts": chats}
        for seed in seed_sets[0]:
            outcomes = {cell: _selected_metrics(indexed[cell][seed]["choice"]) for cell in CELLS}
            a, b, c, d = (outcomes[cell] for cell in CELLS)
            for metric in METRICS:
                if any(item[metric] is None for item in (a, b, c, d)):
                    continue
                paired[metric]["observation_order"][seed].append(
                    ((b[metric] - a[metric]) + (d[metric] - c[metric])) / 2)
                paired[metric]["decoder_enum_order"][seed].append(
                    ((c[metric] - a[metric]) + (d[metric] - b[metric])) / 2)
                paired[metric]["interaction"][seed].append(
                    d[metric] - b[metric] - c[metric] + a[metric])
        state_summary.append({"evidence_directory": label,
                              "state_variant": summary.get("state_variant", "unknown"),
                              "matched_seeds": len(seed_sets[0]), "conditions": state_counts})
    effects = {}
    for metric, contrasts in paired.items():
        effects[metric] = {}
        for effect, clusters in contrasts.items():
            # The same model seed is intentionally reused across related saved
            # states. Average those state-specific contrasts first, then
            # bootstrap over seed clusters so related states do not inflate n.
            values = [_mean(clusters[seed]) for seed in sorted(clusters)]
            rng_seed = int.from_bytes(hashlib.sha256(f"{metric}:{effect}".encode()).digest()[:4], "big")
            effects[metric][effect] = {"paired_blocks": len(values), "mean_difference": _mean(values),
                                       "bootstrap_95_percent_interval": _bootstrap_ci(
                                           values, seed=rng_seed),
                                       "unit": "paired seed cluster averaged across saved states"}
    model, context, output_tokens, temperature, thinking = next(iter(profiles))
    return {"format": "sable-reading-order-2x2-analysis-v1",
            "source_snapshot_sha256": next(iter(source_hashes)),
            "model_profile": {"model": model, "context": context, "output_tokens": output_tokens,
                              "temperature": temperature, "thinking": thinking},
            "saved_state_runs": state_summary, "effects": effects,
            "note": "Paired differences use only seeds with valid responses in all four cells for that saved state. Bootstrap intervals are descriptive; this small experiment does not establish broad behavioral effects."}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = analyze(args.runs)
    rendered = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
