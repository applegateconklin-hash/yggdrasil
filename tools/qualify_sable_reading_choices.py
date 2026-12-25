"""Private, disposable one-factor reading-choice qualification.

Never opens the installed world. Input must be a standalone SQLite snapshot.
Requests and responses stay in the named private output directory.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import sqlite3
import tempfile
import time
import uuid
from collections import Counter
from contextlib import closing
from pathlib import Path

from tools.mimir_accelerated import VirtualClock
from yggdrasil.actions import schema
from yggdrasil.inference import Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import SYSTEM, Simulation
from yggdrasil.store import Store


class NoInference:
    def __call__(self, *_args, **_kwargs):
        raise AssertionError("Preparation must not infer")

    def cancel(self):
        pass


class CapturingOllama(Ollama):
    """Capture the exact chat payload at the local transport boundary."""

    attempt_record = None

    def request(self, path, payload=None, timeout=3, inference=False):
        if path == "/api/chat" and self.attempt_record is not None:
            self.attempt_record["actual_chat_payload"] = payload
        return super().request(path, payload, timeout, inference)


def compact_choices(choices):
    return {key: key.partition(":")[0].replace("_", " ").capitalize() + " available."
            for key in choices}


def ordered_schema(choices, enum_order):
    value = schema(choices)
    position = {choice: index for index, choice in enumerate(enum_order)}
    # `schema()` preserves first-seen group order, which would otherwise make
    # observation-map reversal silently reorder decoder alternatives too.
    # Canonicalize groups by their non-choice fields so only the explicit
    # decoder factor changes enum order.
    value["anyOf"].sort(key=lambda group: (
        tuple(sorted(key for key in group["properties"] if key != "choice")),
        tuple(sorted(group["required"]))))
    for group in value["anyOf"]:
        enum = group["properties"]["choice"]["enum"]
        enum.sort(key=position.__getitem__)
    return value


def bounded_request_timeout(configured_timeout, cutoff, *, now=None, restore_margin=125):
    """Bound an inference request so it cannot consume the restoration margin."""
    current = time.time() if now is None else now
    remaining = cutoff - restore_margin - current
    # Keep at least one full second before the no-new-request boundary. The
    # requests timeout is integer seconds, so rounding down alone is not enough.
    if remaining <= 1:
        raise TimeoutError("Restoration margin reached before next inference request")
    return min(configured_timeout, int(remaining) - 1)


def fixture(snapshot, advance_action=None, action_order_seed=None, place_override=None,
            advance_data=None):
    """Prepare an isolated state, optionally deriving it through one legal action.

    The source is never opened writable. A derived state is created only after
    SQLite backup into a private disposable copy and uses the normal Actions
    validation/execution path.
    """
    with tempfile.TemporaryDirectory(prefix="sable-reading-fixture-") as temporary:
        copied = Path(temporary) / "world.sqlite3"
        with closing(sqlite3.connect("file:" + snapshot.resolve().as_posix() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(copied)) as target:
                source.backup(target)
        return _fixture_on_copy(copied, advance_action, action_order_seed, place_override, advance_data)


def _fixture_on_copy(snapshot, advance_action=None, action_order_seed=None, place_override=None,
                     advance_data=None):
    with closing(Store(snapshot, create=False)) as store:
        sim = Simulation(store, NoInference(), LocalArchive(store),
                         clock=VirtualClock(store.state(store.db)["tick"]),
                         held=True, controlled=True,
                         candidate_action_order_seed=action_order_seed)
        try:
            with store.transaction() as db:
                state = store.state(db)
                if not state["config"]["paused"]:
                    raise ValueError("Snapshot must be paused")
                if place_override is not None:
                    from yggdrasil.world import PLACES
                    if place_override not in PLACES:
                        raise ValueError("Disposable fixture location is not a supported place")
                    state["place"] = place_override
                    db.execute("UPDATE world SET state=? WHERE id=1",
                               (json.dumps(state, ensure_ascii=False, separators=(",", ":")),))
                if advance_action is not None:
                    _, offered, _, *_ = sim.prepare_decision(db, state)
                    if advance_action not in offered:
                        raise ValueError(f"Requested state-derivation action is not offered: {advance_action}")
                    payload = {"choice": advance_action, **(advance_data or {})}
                    sim.actions.execute(db, state, payload,
                                        "sable-order-state-derivation", {})
                config, choices, frame, *_ = sim.prepare_decision(db, state)
        finally:
            sim.stop()
    base = json.loads(frame)
    if set(base["choices"]) != set(choices):
        raise AssertionError("Prepared legal offers differ")
    original_order = list(choices)
    presentation_order = list(base["choices"])
    reversed_order = list(reversed(presentation_order))
    variants = {}
    for observation_reversed, decoder_reversed in ((False, False), (True, False),
                                                    (False, True), (True, True)):
        name = f"observation_{'reversed' if observation_reversed else 'normal'}__decoder_{'reversed' if decoder_reversed else 'normal'}"
        doc = json.loads(json.dumps(base, ensure_ascii=False))
        if observation_reversed:
            doc["choices"] = {key: base["choices"][key] for key in reversed_order}
        enum_order = list(reversed(original_order)) if decoder_reversed else original_order
        if set(doc["choices"]) != set(choices) or len(doc["choices"]) != len(choices):
            raise AssertionError(f"{name} changed the legal action set")
        if any(doc["choices"][key] != base["choices"][key] for key in original_order):
            raise AssertionError(f"{name} changed action wording")
        variants[name] = {"observation": doc, "enum_order": enum_order,
                          "observation_reversed": observation_reversed,
                          "decoder_reversed": decoder_reversed}
    for item in variants.values():
        doc = item["observation"]
        assert set(doc["choices"]) == set(base["choices"])
        assert {k: doc["choices"][k] for k in original_order} == base["choices"]
        assert set(item["enum_order"]) == set(original_order)
        expected = list(reversed(original_order)) if item["decoder_reversed"] else original_order
        assert item["enum_order"] == expected
        for key in base:
            if key != "choices":
                assert doc[key] == base[key], f"Non-order context changed: {key}"
    return config, choices, variants


def write_private(path, value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if len(raw.encode("utf-8")) > 128_000:
        raise ValueError("Private diagnostic exceeds 128 KiB bound")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(raw + "\n")


def condition_schedule(ordered, seed_index, order_offset=0):
    if len(ordered) != 4 or type(seed_index) is not int or type(order_offset) is not int:
        raise ValueError("The 2x2 schedule requires four conditions and integer offsets")
    start = (seed_index + order_offset) % 4
    return [ordered[(start + index) % 4] for index in range(4)]


def run(snapshot, output, execute, repeats, cutoff=None, reverse_blocks=False,
        advance_action=None, order_offset=0, action_order_seed=None):
    if "data/qualification" not in output.resolve().as_posix().lower():
        raise ValueError("Private output must be under data/qualification")
    output.mkdir(parents=True, exist_ok=True)
    config, choices, variants = fixture(snapshot, advance_action, action_order_seed)
    config = dict(config)
    private = output / "private-requests.jsonl"
    if private.exists():
        raise FileExistsError("Refusing to append to an existing private diagnostic run")
    summary = {"snapshot_sha256": hashlib.sha256(snapshot.read_bytes()).hexdigest(),
               "state_variant": "source" if advance_action is None else {"derived_by_legal_action": advance_action},
               "conditions": {}, "model": config["model"], "trials_executed": bool(execute),
               "sampling_procedure": "one exact model request per paired seed and condition; invalid/error outputs are counted without retry"}
    if execute and cutoff is None:
        raise ValueError("An absolute UTC cutoff is required for model trials")
    provider = CapturingOllama() if execute else None
    ordered = list(variants.items())
    if reverse_blocks:
        order_offset = (order_offset + 2) % 4
    if type(order_offset) is not int or not 0 <= order_offset < 4:
        raise ValueError("order_offset must be from 0 through 3")
    summary["order_offset"] = order_offset
    summary["seed_block_order"] = []
    per_condition = {name: Counter() for name, _ in ordered}
    for repeat in range(repeats):
        seed = repeat + 1
        schedule = condition_schedule(ordered, repeat, order_offset)
        summary["seed_block_order"].append({"seed": seed, "conditions": [name for name, _ in schedule]})
        for name, cell in schedule:
            doc = cell["observation"]
            # Serialization is the actual user message sent to Ollama, including key order.
            observation = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
            offers = list(doc["choices"])
            enum_order = cell["enum_order"]
            result = per_condition[name]
            request_timeout = (bounded_request_timeout(config["timeout"], cutoff)
                               if execute else None)
            decision = uuid.uuid4().hex
            output_schema = ordered_schema(doc["choices"], enum_order)
            request = {"model": config["model"], "system": SYSTEM,
                       "observation": observation, "output_schema": output_schema,
                       "options": {"num_ctx": config["context"], "num_predict": config["tokens"],
                                   "temperature": 0.65, "seed": seed},
                       "observation_order": offers, "decoder_enum_order": enum_order,
                       "memory_exposure": {key: doc.get(key) for key in ("recalled_memory", "cognitive", "recent_events")}}
            item = {"decision_id": decision, "condition": name, "repeat": repeat,
                    "request": request, "attempts": []}
            if execute:
                # Retries change system wording after an unusable response. This
                # comparison uses one exact request per seed/cell and records
                # invalid replies rather than prompting again.
                for attempt in range(1):
                    started = time.perf_counter()
                    system = SYSTEM
                    item["attempts"].append({"attempt": attempt + 1, "system": system})
                    provider.attempt_record = item["attempts"][-1]
                    try:
                        # Recompute immediately before inference; requests may
                        # have been spent serializing the captured payload.
                        config["timeout"] = bounded_request_timeout(
                            config["timeout"], cutoff)
                        request_config = {**config, "seed": seed}
                        proposal, metrics = provider.complete(system, observation, output_schema, request_config)
                        choice = proposal.get("choice") if isinstance(proposal, dict) else None
                        item["attempts"][-1].update({"response": proposal, "metrics": metrics,
                                                       "latency_ms": round((time.perf_counter()-started)*1000, 1),
                                                       "valid": choice in choices})
                        if choice in choices:
                            result[choice.partition(":")[0]] += 1
                            break
                        result["invalid"] += 1
                    except Exception as exc:
                        item["attempts"][-1].update({"error_type": type(exc).__name__,
                                                       "latency_ms": round((time.perf_counter()-started)*1000, 1)})
                        result["error"] += 1
                    finally:
                        provider.attempt_record = None
            write_private(private, item)
    for name, cell in ordered:
        doc = cell["observation"]
        offers = list(doc["choices"])
        summary["conditions"][name] = {"legal_count": len(offers),
                                       "same_legal_set": set(offers) == set(choices),
                                       "request_sha256": hashlib.sha256(json.dumps(
                                           doc, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest(),
                                       "observation_order": offers, "decoder_enum_order": cell["enum_order"],
                                       "changed_sections": ["observation.choices.order"] * cell["observation_reversed"] +
                                                           ["decoder.enum.order"] * cell["decoder_reversed"],
                                       "outcomes": dict(per_condition[name])}
    (output / "public-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--execute", action="store_true", help="requires separate GPU clearance and cutoff")
    parser.add_argument("--repeats", type=int, default=16)
    parser.add_argument("--cutoff", help="absolute UTC cutoff, ISO 8601; required with --execute")
    parser.add_argument("--reverse-blocks", action="store_true")
    parser.add_argument("--derive-by-action", help="derive a second disposable state using this currently offered action")
    parser.add_argument("--order-offset", type=int, default=0,
                        help="rotate the four-condition order by 0..3 for this saved-state variant")
    args = parser.parse_args()
    if not 1 <= args.repeats <= 32:
        parser.error("repeats must be 1..32")
    cutoff = datetime.fromisoformat(args.cutoff.replace("Z", "+00:00")).timestamp() if args.cutoff else None
    print(json.dumps(run(args.snapshot, args.output, args.execute, args.repeats, cutoff,
                         args.reverse_blocks, args.derive_by_action, args.order_offset), indent=2))
