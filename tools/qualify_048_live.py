"""Owner-coordinated four-arm live-model comparison in disposable worlds only."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time

from tools.mimir_accelerated import VirtualClock
from tools.mimir_qualify import MODEL
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.qualify_047_behavior import CapturingOllama
from tools.release_switch_qualify import port
from yggdrasil.actions import Actions
from yggdrasil.inference import Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store
from yggdrasil.world_types import from_configuration


ARMS = {"baseline": (False, False), "prospective": (True, False),
        "associative": (False, True), "combined": (True, True)}
SCENARIOS = ("found_object", "created_indifferent", "place", "mixed_release", "none", "unscripted")


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_seed(path, scenario, trial):
    with closing(Store(path, terrain_seed=48000 + trial)) as store, store.transaction() as db:
        state = store.state(db)
        state["config"].update(model=MODEL, context=4096, tokens=640, timeout=120,
                               retries=1, interval=11, paused=True, welcome_letter=False,
                               prospective_memory=False, associative_memory=True)
        definition = from_configuration(json.loads(db.execute(
            "SELECT configuration FROM world_definition WHERE id=1").fetchone()[0]))
        actions = Actions(store, LocalArchive(store), world_definition=definition)
        sequence = 0

        def apply(choice, **fields):
            nonlocal sequence
            sequence += 1
            return actions.execute(db, state, {"choice": choice, **fields}, f"fixture-{sequence}", {})

        apply("awaken", title="Alder", body="I am beginning in a disposable synthetic world.")
        crafted_id = None
        if scenario == "created_indifferent":
            apply("move:workshop")
            creation = apply("craft", title="Elaborate box", body="A carefully made wooden box.")
            crafted_id = f"creation-{creation.event}"
        examples = {
            "found_object": ("object", "stone-1", "This plain stone reminds me of my first morning outside.",
                             "It recalls the morning."),
            "created_indifferent": ("artifact", crafted_id, "I made the box, but I do not care for it.", "I feel indifferent."),
            "place": ("place", "home", "This place matters to me.", "I remember arriving here."),
            "mixed_release": ("experience", "first-arrival", "I have mixed feelings about arriving here.",
                              "Some parts felt welcome; others did not."),
        }
        if scenario in examples:
            subject_type, subject_id, wording, reason = examples[scenario]
            result = apply("reflect", title="A private association", body=wording,
                           association={"operation": "create", "subject_type": subject_type,
                                        "subject_id": subject_id, "wording": wording, "reason": reason})
            if scenario == "mixed_release":
                apply("idle", association={"operation": "release", "id": result.event,
                                           "wording": "I no longer wish to keep that association."})
        state["config"]["associative_memory"] = False
        store.save(db, state)


def run_arm(seed, root, scenario, trial, arm, client, cutoff, decisions):
    clone = root / f"{scenario}-{trial}-{arm}.sqlite3"
    shutil.copy2(seed, clone)
    trace = root / f"{scenario}-{trial}-{arm}.jsonl"
    wire_path = root / f"{scenario}-{trial}-{arm}-wire.jsonl"
    count = 0
    with closing(Store(clone, create=False)) as store:
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["prospective_memory"], state["config"]["associative_memory"] = ARMS[arm]
            state["config"]["paused"] = False
            store.save(db, state)
        last = store.db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
        with wire_path.open("w", encoding="utf-8") as wire, trace.open("w", encoding="utf-8") as output:
            provider = CapturingOllama(client.port, wire, cutoff, arm, scenario, trial)
            sim = Simulation(store, provider, LocalArchive(store),
                             clock=VirtualClock(store.state(store.db)["tick"]), controlled=True)
            try:
                stalled = 0
                while count < decisions and time.time() < cutoff - 10:
                    sim.advance_to_ready()
                    sim.controlled_decision()
                    rows = store.db.execute("SELECT id,utc,tick,kind,summary,details FROM events "
                                            "WHERE id>? AND origin='inhabitant' ORDER BY id", (last,)).fetchall()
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
    return {"accepted_decisions": count, "target": decisions, "complete": count == decisions,
            "trace": str(trace), "wire": str(wire_path), "database": str(clone)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cutoff-utc", required=True, help="Owner-coordinated current-hour UTC deadline")
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--scenario-decisions", type=int, default=5)
    parser.add_argument("--unscripted-decisions", type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.trials <= 10 or not 1 <= args.scenario_decisions <= 20 or not 1 <= args.unscripted_decisions <= 500:
        parser.error("Trial or decision count is out of range.")
    cutoff = datetime.fromisoformat(args.cutoff_utc.replace("Z", "+00:00"))
    if cutoff.utcoffset() != __import__("datetime").timedelta(0) or not time.time() < cutoff.timestamp() <= time.time() + 3600:
        parser.error("The cutoff must be within the owner-coordinated current hour.")
    primary = Ollama()
    if primary.request("/api/ps", timeout=3)["models"]:
        raise RuntimeError("Primary Ollama endpoint is occupied; exclusive GPU not established.")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    report = {"source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
              "cutoff_utc": cutoff.isoformat(), "model": MODEL, "arms": list(ARMS),
              "scenarios": SCENARIOS, "trials": args.trials, "results": [], "status": "running"}
    save(root / "status.json", report)
    with QualificationJob(cpu_limit_percent=None) as job:
        with isolated_ollama(job, root / "service", port(), cpu_only=False) as (client, service, version):
            report["ollama_version"] = version
            for scenario in SCENARIOS:
                for trial in range(args.trials if scenario != "unscripted" else max(1, args.trials // 2)):
                    seed = root / f"{scenario}-{trial}-seed.sqlite3"
                    make_seed(seed, scenario, trial)
                    seed_hash = hashlib.sha256(seed.read_bytes()).hexdigest()
                    for arm in ARMS:
                        if time.time() >= cutoff.timestamp() - 10:
                            report["status"] = "cutoff"
                            save(root / "status.json", report)
                            return
                        if primary.request("/api/ps", timeout=3)["models"]:
                            raise RuntimeError("Primary Ollama became occupied during qualification.")
                        try:
                            result = run_arm(seed, root, scenario, trial, arm, client, cutoff.timestamp(),
                                             args.unscripted_decisions if scenario == "unscripted"
                                             else args.scenario_decisions)
                            result.update(scenario=scenario, trial=trial, arm=arm, seed_sha256=seed_hash)
                        except BaseException as exc:
                            result = {"scenario": scenario, "trial": trial, "arm": arm, "seed_sha256": seed_hash,
                                      "failure": f"{type(exc).__name__}: {exc}"}
                        report["results"].append(result)
                        save(root / "status.json", report)
            report["status"] = "complete"
            save(root / "status.json", report)


if __name__ == "__main__":
    main()
