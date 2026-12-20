"""Deterministic, CPU-only matched-world prospective memory measurement."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from statistics import mean
from time import perf_counter

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock
from yggdrasil.actions import offer, schema
from yggdrasil.knowledge import LocalArchive
from yggdrasil import prospective
from yggdrasil.simulation import PROSPECTIVE_GUIDANCE, SYSTEM, Simulation
from yggdrasil.store import Store


def drive(sim, provider, choice, **fields):
    provider.outputs.append({"choice": choice, **fields})
    sim.advance_to_ready()
    started = perf_counter()
    sim.controlled_decision()
    return (perf_counter() - started) * 1000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    original = output / "base.sqlite3"
    with closing(Store(original)) as store:
        provider = MockProvider()
        sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True)
        try:
            drive(sim, provider, "awaken", title="Alder", body="I am beginning.")
            with store.transaction() as db:
                state = store.state(db)
                state["config"].update(prospective_memory=True, retries=0, interval=2)
                store.save(db, state)
            drive(sim, provider, "reflect", title="Garden", body="I want to visit the garden after resting.",
                  prospective={"operation": "create", "wording": "I want to visit the garden after resting.",
                               "trigger": "after resting"})
        finally:
            sim.stop()
    results = {}
    for name, enabled in (("baseline", False), ("prospective", True)):
        path = output / f"{name}.sqlite3"
        with closing(sqlite3.connect(original)) as source, closing(sqlite3.connect(path)) as target:
            source.backup(target)
        with closing(Store(path)) as store:
            with store.transaction() as db:
                state = store.state(db)
                state["config"]["prospective_memory"] = enabled
                store.save(db, state)
            provider = MockProvider()
            sim = Simulation(store, provider, LocalArchive(), clock=VirtualClock(), controlled=True)
            try:
                initial_bytes = path.stat().st_size
                timings = []
                for index in range(24):
                    timings.append(drive(sim, provider, "rest" if index % 4 == 0 else "idle"))
                observations = provider.calls
                with store.lock:
                    state = store.state(store.db)
                    choices = offer(state, store.db, store, sim.archive, sim.habitat,
                                    sim.presence, sim.research, sim.ecology.animals, sim.world_definition)
                    frame = sim.observation(store.db, state, choices)
                    start = perf_counter()
                    for _ in range(1000):
                        prospective.retrieve(store.db, state, store.resident_id, store.world_id, "rest garden")
                    retrieval_us = (perf_counter() - start) * 1000
                    receipts = store.db.execute("SELECT count(*),sum(included),sum(selected) "
                                                "FROM prospective_retrievals").fetchone()
                prompt_schema = schema(choices, enabled)
                system = SYSTEM + (PROSPECTIVE_GUIDANCE if enabled else "")
                payload = {"model": state["config"]["model"],
                           "messages": [{"role": "system", "content": system},
                                        {"role": "user", "content": frame}],
                           "stream": False, "think": False, "format": prompt_schema,
                           "options": {"num_ctx": state["config"]["context"],
                                       "num_predict": state["config"]["tokens"]}}
                results[name] = {
                    "decisions": len(observations), "selected_actions": ["rest" if i % 4 == 0 else "idle" for i in range(24)],
                    "prospective_exposed_decisions": sum(bool(o.get("prospective_memory")) for o in observations),
                    "retrieval_audit_rows": receipts[0], "included_exposures": receipts[1] or 0,
                    "selected_for_recall": receipts[2] or 0,
                    "mean_controlled_decision_wall_ms": round(mean(timings), 3),
                    "retrieval_mean_ms": round(retrieval_us / 1000, 4),
                    "frame_utf8_bytes": len(frame.encode("utf-8")),
                    "system_utf8_bytes": len(system.encode("utf-8")),
                    "schema_utf8_bytes": len(json.dumps(prompt_schema, ensure_ascii=False).encode("utf-8")),
                    "complete_request_utf8_bytes": len(json.dumps(payload, ensure_ascii=False).encode("utf-8")),
                    "context_tokens_configured": state["config"]["context"],
                    "response_tokens_reserved": state["config"]["tokens"],
                    "database_initial_bytes": initial_bytes,
                    "database_final_bytes": None,
                }
            finally:
                sim.stop()
        results[name]["database_final_bytes"] = path.stat().st_size
    report = {"kind": "deterministic_mock_comparison", "genuine_model_behavior": False,
              "same_sealed_source_database": True, "arms": results,
              "limits": "No Ollama inference was used. Serialized request bytes include system, observation, schema and options; actual chat-template tokens and model latency require a separately authorized live-model trial. Exposure does not prove influence."}
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
