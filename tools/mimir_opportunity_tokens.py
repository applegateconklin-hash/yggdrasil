"""Measure opportunity-section prompt tokens with isolated CPU-only Qwen."""

import json
from tempfile import TemporaryDirectory
from pathlib import Path

from tests.support import MockProvider
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.release_switch_qualify import port
from yggdrasil.actions import Actions, offer, schema
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import SYSTEM, Simulation
from yggdrasil.store import Store


def contexts(root):
    store = Store(root / "world.sqlite3", terrain_seed=2847)
    archive = LocalArchive(store)
    with store.transaction() as db:
        state = store.state(db)
        state["config"]["paused"] = True
        Actions(store, archive).execute(db, state,
                                        {"choice": "awaken", "title": "Alder",
                                         "body": "I am beginning here."}, "fixture-awaken", {})
        store.save(db, state)
    sim = Simulation(store, MockProvider(), archive, held=True)
    try:
        with store.transaction() as db:
            state = sim.world(db)
            choices = offer(state, db, store, archive, sim.habitat, sim.presence,
                            sim.research, sim.ecology.animals)
            action_schema = schema(choices)
            sim.opportunities_enabled = False
            off = sim.observation(db, state, choices)
            sim.opportunities_enabled = True
            on = sim.observation(db, state, choices)
        if {key: value for key, value in json.loads(on).items() if key != "opportunities"} != json.loads(off):
            raise RuntimeError("The ablation changed cognition context outside opportunity projection.")
        return {"off": off, "on": on}, action_schema, len(choices)
    finally:
        sim.stop()


def main():
    with TemporaryDirectory(prefix="ygg-mimir-cpu-tokens-") as temporary:
        root = Path(temporary)
        observations, action_schema, offer_count = contexts(root)
        with QualificationJob(cpu_limit_percent=15) as job:
            with isolated_ollama(job, root, port(), cpu_only=True) as (client, service, version):
                counts = {}
                for key in ("off", "on"):
                    reply = client.request("/api/chat", {
                        "model": "qwen3.8:27b",
                        "messages": [{"role": "system", "content": SYSTEM},
                                     {"role": "user", "content": observations[key]}],
                        "stream": False, "think": False, "format": action_schema,
                        "keep_alive": "2m",
                        "options": {"num_ctx": 4096, "num_predict": 1, "temperature": 0.65,
                                    "num_gpu": 0, "num_thread": 4},
                    }, timeout=240, inference=True)
                    count = reply.get("prompt_eval_count")
                    if type(count) is not int:
                        raise RuntimeError("Ollama did not report an actual prompt token count.")
                    counts[key] = count
                residency = client.request("/api/ps", timeout=3)["models"]
                if any(item.get("size_vram") != 0 for item in residency):
                    raise RuntimeError("The isolated token probe was not CPU-only.")
                result = {"model": "qwen3.8:27b", "ollama_version": version,
                          "prompt_tokens": counts, "opportunity_delta": counts["on"] - counts["off"],
                          "offered_actions": offer_count, "size_vram_bytes": 0,
                          "input_bytes": {key: len(value.encode()) for key, value in observations.items()}}
        # Closing the Job Object terminates its children; wait for Windows to
        # release the inherited log handle before removing the temporary tree.
        service.wait(timeout=15)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
