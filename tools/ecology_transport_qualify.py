"""Measure ecology while an actual local HTTP provider holds its response body open."""

import argparse
from contextlib import ExitStack, closing
import json
import math
from pathlib import Path
import sqlite3
from statistics import median
from time import perf_counter

from tests.support import stalled_ollama, until
from tools.smoke import command
from yggdrasil.inference import Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


def p95(samples):
    return sorted(samples)[math.ceil(len(samples) * .95) - 1]


def trial(database, quiet):
    with stalled_ollama() as endpoint, ExitStack() as cleanup:
        store = Store(database)
        cleanup.callback(store.close)
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(model="test:local", paused=True, quiet=quiet)
            store.save(db, state)
        provider = Ollama(endpoint.server_port)
        simulation = Simulation(store, provider, LocalArchive())
        cleanup.callback(simulation.stop)
        cleanup.callback(endpoint.release.set)
        samples = []
        tick = simulation.ecology.tick

        def measured_tick(*args, **kwargs):
            started = perf_counter()
            tick(*args, **kwargs)
            samples.append((started, (perf_counter() - started) * 1000))

        with simulation.condition:
            simulation.ecology.tick = measured_tick
        simulation.admin("resume", {})
        if not endpoint.body_started.wait(5):
            raise RuntimeError("The simulation never received the fixture HTTP response.")
        began = perf_counter()
        before = simulation.snapshot()["ecology"]
        observed = until(lambda: samples[-12:] if len(samples) >= 12 and samples[-12][0] >= began else False,
                         timeout=32)
        state = simulation.snapshot()
        after = state["ecology"]
        if (not state["status"]["busy"] or state["identity"] is not None or
                after["transitions"] <= before["transitions"] or endpoint.peer_closed.is_set()):
            raise RuntimeError("The simulation did not keep the generation stalled while the ecology advanced.")
        expected = 2 if quiet else .5
        deltas = [later[0] - earlier[0] for earlier, later in zip(observed, observed[1:])]
        if not expected * .9 <= median(deltas) <= expected + .30:
            raise RuntimeError("The measured ecology cadence differs from the configured profile.")
        if endpoint.chat_options != [{"stream": False, "keep_alive": "15s" if quiet else "2m"}]:
            raise RuntimeError("The fixture observed competing requests or an incorrect residency option.")
        began_shutdown = perf_counter()
        simulation.stop()
        shutdown = perf_counter() - began_shutdown
        if not endpoint.peer_closed.wait(2):
            raise RuntimeError("The provider fixture did not observe the backend closing its connection.")
        saved_transitions = simulation.ecology.transitions

    with closing(sqlite3.connect(database)) as db:
        restored = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
        ecology = json.loads(db.execute("SELECT state FROM ecology WHERE id=1").fetchone()[0])
        events = [row[0] for row in db.execute("SELECT kind FROM events ORDER BY id")]
        accepted = db.execute("SELECT count(*) FROM decisions").fetchone()[0]
        if (db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or
                db.execute("PRAGMA foreign_key_check").fetchone() is not None or
                ecology["transitions"] != saved_transitions or restored["identity"] is not None or
                restored["config"]["quiet"] != quiet or events != ["start", "resume", "stop"] or accepted):
            raise RuntimeError("The stopped world failed integrity, persistence or partial-action checks.")

    return {
        "animals": len(state["wildlife"]), "samples": len(observed),
        "requested_interval_seconds": expected, "interval_p50_seconds": round(median(deltas), 4),
        "interval_p95_seconds": round(p95(deltas), 4), "update_p95_ms": round(p95([ms for _, ms in observed]), 4),
        "ecology_transitions_during_measurement": after["transitions"] - before["transitions"],
        "persisted_ecology_transitions": saved_transitions, "chat_requests": len(endpoint.chat_options),
        "single_chat_keep_alive": endpoint.chat_options[0]["keep_alive"], "accepted_actions": accepted,
        "shutdown_elapsed_seconds": round(shutdown, 4), "peer_observed_connection_close": True,
        "prior_events_preserved": events, "integrity_and_foreign_keys_valid": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New private qualification directory.")
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    report = {"source_commit": command(["git", "rev-parse", "HEAD"]),
              "working_tree_dirty_at_start": bool(command(["git", "status", "--porcelain"])),
              "provider": "Ollama HTTP client on loopback, with a fixture stalling after Connection: close headers",
              "normal": trial(args.output / "normal.sqlite3", False),
              "quiet": trial(args.output / "quiet.sqlite3", True)}
    (args.output / "qualification.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
