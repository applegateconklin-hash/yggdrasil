"""Offline offer-count stress in disposable synthetic worlds; no model inference."""

import argparse
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock
from yggdrasil.actions import offer, schema
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import (ASSOCIATIVE_GUIDANCE, PROSPECTIVE_GUIDANCE, SYSTEM,
                                  ObservationBudgetExceeded, Simulation)
from yggdrasil.store import Store


COUNTS = (54, 100, 250, 500, 1000)
CONTEXTS = (4096, 8192, 16384, 32768)


def run_one(root, target, context):
    path = root / f"offers-{target}-context-{context}.sqlite3"
    with closing(Store(path, terrain_seed=target)) as store:
        provider = MockProvider([{"choice": "awaken", "title": "Alder",
                                  "body": "I am a synthetic qualification resident."}])
        sim = Simulation(store, provider, LocalArchive(store),
                         clock=VirtualClock(), controlled=True)
        try:
            sim.advance_to_ready()
            sim.controlled_decision()
            with store.transaction() as db:
                state = store.state(db)
                state["config"].update(context=context, tokens=640,
                                       prospective_memory=True, associative_memory=True)
                store.save(db, state)
            original = sim.world_definition
            base_choices = offer(state, store.db, store, sim.archive, sim.habitat, sim.presence,
                                 sim.research, sim.ecology.animals, original)
            synthetic = {}
            for index in range(max(0, target - len(base_choices))):
                synthetic[f"fixture_object_{index:04d}"] = {
                    "name": f"Ordinary fixture object {index}", "place": state["place"],
                    "xy": [300, 250], "actions": ["inspect"],
                    "description": "An ordinary visible synthetic object with no assigned significance."}
            definition = replace(original, objects=original.objects | synthetic)
            sim.world_definition = definition
            sim.actions.world_definition = definition
            choices = offer(state, store.db, store, sim.archive, sim.habitat, sim.presence,
                            sim.research, sim.ecology.animals, definition)
            result = {"target_offers": target, "actual_offers": len(choices),
                      "context": context, "objects_added": len(synthetic),
                      "schema_bytes": len(json.dumps(schema(choices, True, True, set(), set()),
                                                     ensure_ascii=False).encode("utf-8"))}
            try:
                encoded = sim.observation(store.db, state, choices)
                visible = json.loads(encoded)
                result.update(observation_bytes=len(encoded.encode("utf-8")),
                              retained_offers=len(visible["choices"]),
                              max_label_chars=max(map(len, visible["choices"].values())),
                              complete=set(visible["choices"]) == set(choices))
                payload = {"model": state["config"]["model"],
                           "messages": [{"role": "system", "content": SYSTEM + PROSPECTIVE_GUIDANCE +
                                         ASSOCIATIVE_GUIDANCE},
                                        {"role": "user", "content": encoded}],
                           "format": schema(choices, True, True, set(), set()), "stream": True,
                           "think": False, "keep_alive": "2m",
                           "options": {"num_ctx": context, "num_predict": 640, "temperature": 0}}
                request_path = root / f"prompt-{target}-context-{context}.json"
                request_path.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
                result["request"] = request_path.name
            except ObservationBudgetExceeded as exc:
                result.update(complete=False, failure=str(exc))
            return result
        finally:
            sim.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    results = []
    for context in CONTEXTS:
        for target in COUNTS:
            result = run_one(root, target, context)
            results.append(result)
            print(json.dumps(result), flush=True)
    (root / "results.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
