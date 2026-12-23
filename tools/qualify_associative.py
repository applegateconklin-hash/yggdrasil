"""Disposable CPU qualification of four cognition modes over long histories."""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
from statistics import mean
from time import perf_counter

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


ARMS = {"baseline": (False, False), "prospective": (True, False),
        "associative": (False, True), "combined": (True, True)}


def drive(sim, provider, choice, **fields):
    provider.outputs.append({"choice": choice, **fields})
    sim.advance_to_ready()
    start = perf_counter()
    sim.controlled_decision()
    return (perf_counter() - start) * 1000


def seed(path, index):
    with closing(Store(path, terrain_seed=48000 + index)) as store:
        provider = MockProvider()
        sim = Simulation(store, provider, LocalArchive(store), clock=VirtualClock(), controlled=True)
        try:
            drive(sim, provider, "awaken", title="Alder", body="I am beginning in a disposable world.")
            with store.transaction() as db:
                state = store.state(db)
                state["config"].update(prospective_memory=True, associative_memory=True,
                                       retries=0, interval=2)
                store.save(db, state)
            wording = "The ordinary stone reminds me of my first morning outside."
            drive(sim, provider, "reflect", title="A private association",
                  body=wording + " I may visit the garden after resting.",
                  association={"operation": "create", "subject_type": "object", "subject_id": "stone-1",
                               "wording": wording, "reason": "It recalls that morning.",
                               "related": [{"type": "experience", "id": "first morning"}]},
                  prospective={"operation": "create", "wording": "I may visit the garden after resting.",
                               "trigger": "after resting"})
            drive(sim, provider, "idle", association={"operation": "create", "subject_type": "place",
                                                      "subject_id": "home", "wording": "This home feels familiar.",
                                                      "reason": "I remember arriving here."})
        finally:
            sim.stop()


def arm(source, path, name, decisions):
    with closing(sqlite3.connect(source)) as original, closing(sqlite3.connect(path)) as target:
        original.backup(target)
    prospective, associative = ARMS[name]
    with closing(Store(path, create=False)) as store:
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["prospective_memory"] = prospective
            state["config"]["associative_memory"] = associative
            store.save(db, state)
        initial_bytes = path.stat().st_size
        provider = MockProvider()
        sim = Simulation(store, provider, LocalArchive(store),
                         clock=VirtualClock(store.state(store.db)["tick"]), controlled=True)
        durations = []
        for number in range(decisions):
            durations.append(drive(sim, provider, "rest" if number % 5 == 0 else "idle"))
        frames = [json.dumps(frame, ensure_ascii=False, separators=(",", ":")) for frame in provider.calls]
        with store.lock:
            db = store.db
            exposed = db.execute("SELECT count(*),coalesce(sum(included),0) FROM association_retrievals").fetchone()
            prospective_exposed = db.execute("SELECT count(*),coalesce(sum(included),0) FROM prospective_retrievals").fetchone()
            revisions = db.execute("SELECT count(*) FROM association_revisions").fetchone()[0]
            consistency = db.execute("PRAGMA integrity_check").fetchone()[0]
            foreign_keys = len(db.execute("PRAGMA foreign_key_check").fetchall())
            event_count = db.execute("SELECT count(*) FROM events").fetchone()[0]
        result = {"decisions": len(provider.calls), "frame_mean_bytes": round(mean(map(lambda x: len(x.encode()), frames)), 1),
                "frame_max_bytes": max(len(x.encode()) for x in frames),
                "mean_decision_wall_ms": round(mean(durations), 3),
                "max_decision_wall_ms": round(max(durations), 3),
                "association_audit_rows": exposed[0], "association_exposures": exposed[1],
                "prospective_audit_rows": prospective_exposed[0], "prospective_exposures": prospective_exposed[1],
                "association_revisions": revisions, "event_count": event_count,
                "database_initial_bytes": initial_bytes, "database_final_bytes": path.stat().st_size,
                "integrity": consistency, "foreign_key_errors": foreign_keys}
        sim.stop()
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--decisions", type=int, default=300)
    parser.add_argument("--trials", type=int, default=2)
    args = parser.parse_args()
    if not 1 <= args.decisions <= 5000 or not 1 <= args.trials <= 20:
        parser.error("Choose 1–5000 decisions and 1–20 trials.")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    results = []
    for trial in range(args.trials):
        source = root / f"seed-{trial}.sqlite3"
        seed(source, trial)
        seed_hash = hashlib.sha256(source.read_bytes()).hexdigest()
        for name in ARMS:
            path = root / f"{trial}-{name}.sqlite3"
            result = arm(source, path, name, args.decisions)
            results.append({"trial": trial, "arm": name, "seed_sha256": seed_hash, **result})
            (root / "results.json").write_text(json.dumps({"decisions_per_arm": args.decisions,
                                                              "trials": args.trials, "results": results},
                                                             indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"arms": len(results), "all_integrity_ok": all(r["integrity"] == "ok" and
          r["foreign_key_errors"] == 0 for r in results), "results": results}, indent=2))


if __name__ == "__main__":
    main()
