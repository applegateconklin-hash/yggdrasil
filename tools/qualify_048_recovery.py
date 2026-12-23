"""Replay the preserved candidate .1 overflow on a disposable byte-identical copy."""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


def qualify(source, output):
    source = Path(source).resolve()
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    replica = output / "failed-world-replica.sqlite3"
    shutil.copy2(source, replica)
    if hashlib.sha256(replica.read_bytes()).hexdigest() != before:
        raise RuntimeError("Preserved failed world and replica differ before replay.")
    with closing(Store(replica, create=False)) as store:
        state = store.state(store.db)
        sim = Simulation(store, MockProvider(), LocalArchive(store),
                         clock=VirtualClock(state["tick"]), controlled=True)
        try:
            with store.transaction() as db:
                config, choices, observation, *_ = sim.prepare_decision(db, store.state(db))
            frame = json.loads(observation)
            result = {
                "preserved_sha256_before": before,
                "preserved_sha256_after": hashlib.sha256(source.read_bytes()).hexdigest(),
                "replica_initial_sha256": before,
                "context": config["context"], "response_allowance": config["tokens"],
                "legal_offers": len(choices),
                "serialized_choice_keys_match": set(frame["choices"]) == set(choices),
                "observation_bytes": len(observation.encode("utf-8")),
                "immediate_journal_available": "immediate_journal" in frame,
                "prospective_memory_visible": len(frame.get("prospective_memory", [])),
                "associative_memory_visible": len(frame.get("associative_memory", [])),
            }
            if (result["preserved_sha256_before"] != result["preserved_sha256_after"]
                    or result["legal_offers"] != 54
                    or not result["serialized_choice_keys_match"]
                    or result["observation_bytes"] > 5417):
                raise RuntimeError("Exact failing-state recovery gate did not pass: " + json.dumps(result))
            (output / "result.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            return result
        finally:
            sim.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Preserved unscripted-2-combined.sqlite3")
    parser.add_argument("output", type=Path, help="New private evidence directory")
    args = parser.parse_args()
    print(json.dumps(qualify(args.source, args.output), indent=2))


if __name__ == "__main__":
    main()
