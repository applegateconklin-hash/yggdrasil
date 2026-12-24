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


def fixture(snapshot):
    with tempfile.TemporaryDirectory(prefix="sable-reading-fixture-") as temporary:
        copied = Path(temporary) / "world.sqlite3"
        with closing(sqlite3.connect("file:" + snapshot.resolve().as_posix() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(copied)) as target:
                source.backup(target)
        return _fixture_on_copy(copied)


def _fixture_on_copy(snapshot):
    with closing(Store(snapshot, create=False)) as store:
        sim = Simulation(store, NoInference(), LocalArchive(store),
                         clock=VirtualClock(store.state(store.db)["tick"]),
                         held=True, controlled=True)
        try:
            with store.transaction() as db:
                state = store.state(db)
                if not state["config"]["paused"]:
                    raise ValueError("Snapshot must be paused")
                config, choices, frame, *_ = sim.prepare_decision(db, state)
        finally:
            sim.stop()
    base = json.loads(frame)
    if set(base["choices"]) != set(choices):
        raise AssertionError("Prepared legal offers differ")
    variants = {"normal": base}

    def add(name, edit):
        doc = json.loads(json.dumps(base, ensure_ascii=False))
        edit(doc)
        if set(doc["choices"]) != set(choices):
            raise AssertionError(f"{name} changed legal choices")
        variants[name] = doc

    add("reverse_order", lambda doc: doc.__setitem__("choices", dict(reversed(list(doc["choices"].items())))))
    add("balanced_wording", lambda doc: doc.__setitem__("choices", compact_choices(doc["choices"])))
    add("without_current_reading", lambda doc: doc.__setitem__("current_reading_or_document", None))
    if base.get("recent_events"):
        add("without_recent_events", lambda doc: doc.__setitem__("recent_events", []))
    if base.get("recalled_memory"):
        add("without_recalled_memory", lambda doc: doc.__setitem__("recalled_memory", []))
    if "cognitive" in base:
        for section in ("episodic_memory", "semantic_memory", "journal"):
            if base["cognitive"].get(section):
                add("without_" + section, lambda doc, section=section: doc["cognitive"].__setitem__(section, []))
    for name, doc in variants.items():
        changed = [key for key in base if doc.get(key) != base[key]]
        if name == "reverse_order":
            if list(doc["choices"]) != list(reversed(list(base["choices"]))):
                raise AssertionError("Order variant did not reverse offers")
        elif name != "normal" and len(changed) != 1:
            raise AssertionError(f"{name} changed multiple sections: {changed}")
        if name == "normal" and changed:
            raise AssertionError("Normal fixture changed")
    return config, choices, variants


def write_private(path, value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if len(raw.encode("utf-8")) > 128_000:
        raise ValueError("Private diagnostic exceeds 128 KiB bound")
    with path.open("a", encoding="utf-8") as handle:
        handle.write(raw + "\n")


def run(snapshot, output, execute, repeats, cutoff=None, reverse_blocks=False):
    if "data/qualification" not in output.resolve().as_posix().lower():
        raise ValueError("Private output must be under data/qualification")
    output.mkdir(parents=True, exist_ok=True)
    config, choices, variants = fixture(snapshot)
    config = dict(config)
    private = output / "private-requests.jsonl"
    if private.exists():
        raise FileExistsError("Refusing to append to an existing private diagnostic run")
    summary = {"snapshot_sha256": hashlib.sha256(snapshot.read_bytes()).hexdigest(),
               "conditions": {}, "model": config["model"], "trials_executed": bool(execute)}
    if execute and cutoff is None:
        raise ValueError("An absolute UTC cutoff is required for model trials")
    provider = CapturingOllama() if execute else None
    ordered = list(variants.items())
    if reverse_blocks:
        ordered.reverse()
    for name, doc in ordered:
        # Serialization is the actual user message sent to Ollama, including key order.
        observation = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
        offers = list(doc["choices"])
        result = Counter()
        for repeat in range(repeats if execute else 1):
            if execute and time.time() >= cutoff - 125:
                raise TimeoutError("Hard cutoff margin reached before next decision")
            decision = uuid.uuid4().hex
            request = {"model": config["model"], "system": SYSTEM,
                       "observation": observation, "output_schema": schema(doc["choices"]),
                       "options": {"num_ctx": config["context"], "num_predict": config["tokens"],
                                   "temperature": 0.65}, "offer_order": offers,
                       "memory_exposure": {key: doc.get(key) for key in ("recalled_memory", "cognitive", "recent_events")}}
            item = {"decision_id": decision, "condition": name, "repeat": repeat,
                    "request": request, "attempts": []}
            if execute:
                for attempt in range(config["retries"] + 1):
                    started = time.perf_counter()
                    system = SYSTEM + (" The prior response was unusable. Choose one listed action using its exact form."
                                       if attempt else "")
                    item["attempts"].append({"attempt": attempt + 1, "system": system})
                    provider.attempt_record = item["attempts"][-1]
                    try:
                        config["timeout"] = min(config["timeout"], max(1, int(cutoff - time.time() - 10)))
                        proposal, metrics = provider.complete(system, observation, schema(doc["choices"]), config)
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
        summary["conditions"][name] = {"legal_count": len(offers),
                                       "same_legal_set": set(offers) == set(choices),
                                       "request_sha256": hashlib.sha256(observation.encode()).hexdigest(),
                                       "changed_sections": (["choices.order"] if name == "reverse_order" else
                                                            [key for key in doc if doc.get(key) != variants["normal"].get(key)]),
                                       "outcomes": dict(result)}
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
    args = parser.parse_args()
    if not 1 <= args.repeats <= 32:
        parser.error("repeats must be 1..32")
    cutoff = datetime.fromisoformat(args.cutoff.replace("Z", "+00:00")).timestamp() if args.cutoff else None
    print(json.dumps(run(args.snapshot, args.output, args.execute, args.repeats, cutoff, args.reverse_blocks), indent=2))
