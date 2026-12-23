"""Run one schema-18 matched control with the extracted installed runtime.

The parent launches this file with PYTHONPATH pointing at the archived installed
source. No current candidate modules are imported by this child process.
"""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from yggdrasil.inference import Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil.migrations import verify
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


class VirtualClock:
    def __init__(self, start):
        self.value = float(start)

    def __call__(self):
        return self.value

    def advance_to(self, target):
        if target < self.value:
            raise ValueError("Virtual time cannot move backward.")
        self.value = float(target)


class CapturingInstalledOllama(Ollama):
    def __init__(self, port, wire, cutoff, scenario, trial):
        super().__init__(port)
        self.wire, self.cutoff = wire, cutoff
        self.scenario, self.trial = scenario, trial

    def request(self, path, payload=None, timeout=3, inference=False):
        if path != "/api/chat":
            return super().request(path, payload, timeout, inference)
        if time.time() >= self.cutoff - 5:
            raise TimeoutError("YGG-048 installed-control UTC cutoff reached")
        began = time.perf_counter()
        row = {"arm": "A_installed_compatible", "scenario": self.scenario,
               "trial": self.trial, "input": payload}
        try:
            reply = super().request(path, payload, min(timeout, max(1, self.cutoff-time.time()-5)), inference)
            row["output"] = {key: reply.get(key) for key in
                             ("prompt_eval_count", "eval_count", "done_reason", "total_duration")}
            row["output"]["selected_json"] = (reply.get("message") or {}).get("content")
            return reply
        except BaseException as exc:
            row["failure"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            row["elapsed_seconds"] = round(time.perf_counter()-began, 3)
            self.wire.write(json.dumps(row, ensure_ascii=False) + "\n")
            self.wire.flush()


def run(args):
    with closing(sqlite3.connect(args.database)) as db:
        verify(db, expected=18, full=True)
    with closing(Store(args.database, create=False)) as store:
        with store.transaction() as db:
            state = store.state(db)
            state["config"].pop("prospective_memory", None)
            state["config"].pop("associative_memory", None)
            state["config"]["paused"] = False
            store.save(db, state)
        previous = store.db.execute("SELECT id,utc,tick,kind,summary,details FROM events "
                                    "WHERE id>? AND origin='inhabitant' ORDER BY id",
                                    (args.seed_last,)).fetchall()
        with args.trace.open("w", encoding="utf-8") as output:
            for row in previous:
                output.write(json.dumps(dict(row), ensure_ascii=False) + "\n")
        count = len(previous)
        last = store.db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
        if count >= args.decisions:
            return count
        with args.wire.open("a", encoding="utf-8") as wire, args.trace.open("a", encoding="utf-8") as output:
            provider = CapturingInstalledOllama(args.port, wire, args.cutoff, args.scenario, args.trial)
            sim = Simulation(store, provider, LocalArchive(store),
                             clock=VirtualClock(store.state(store.db)["tick"]), controlled=True)
            try:
                stalled = 0
                while count < args.decisions and time.time() < args.cutoff - 10:
                    sim.advance_to_ready()
                    sim.controlled_decision()
                    rows = store.db.execute("SELECT id,utc,tick,kind,summary,details FROM events "
                                            "WHERE id>? AND origin='inhabitant' ORDER BY id",
                                            (last,)).fetchall()
                    last = store.db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
                    for row in rows:
                        output.write(json.dumps(dict(row), ensure_ascii=False) + "\n")
                        output.flush()
                        count += 1
                    stalled = 0 if rows else stalled + 1
                    if stalled >= 10:
                        break
            finally:
                sim.stop()
        with closing(sqlite3.connect(args.database)) as db:
            verify(db, expected=18, full=True)
        return count


def prepare(args):
    with closing(sqlite3.connect(args.database)) as db:
        verify(db, expected=18, full=True)
    with closing(Store(args.database, create=False)) as store:
        with store.transaction() as db:
            state = store.state(db)
            state["config"].pop("prospective_memory", None)
            state["config"].pop("associative_memory", None)
            state["config"]["paused"] = False
            store.save(db, state)
        state = store.state(store.db)
        sim = Simulation(store, Ollama(args.port), LocalArchive(store),
                         clock=VirtualClock(state["tick"]), controlled=True)
        try:
            sim.advance_to_ready()
            with store.transaction() as db:
                _config, choices, observation, *_ = sim.prepare_decision(db, store.state(db))
            return {"choice_keys": sorted(choices),
                    "observation_bytes": len(observation.encode("utf-8")),
                    "observation_sha256": hashlib.sha256(observation.encode("utf-8")).hexdigest(),
                    "observation": observation}
        finally:
            sim.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("trace", type=Path)
    parser.add_argument("wire", type=Path)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--cutoff", type=float, required=True)
    parser.add_argument("--decisions", type=int, required=True)
    parser.add_argument("--seed-last", type=int, required=True)
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--trial", type=int, required=True)
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    if args.prepare_only:
        print(json.dumps(prepare(args)))
        return
    count = run(args)
    print(json.dumps({"accepted_decisions": count, "target": args.decisions,
                      "complete": count == args.decisions, "trace": str(args.trace),
                      "wire": str(args.wire), "database": str(args.database)}))


if __name__ == "__main__":
    main()
