"""Offline A–H wire and fixture preflight without invoking a model."""

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock
from tools.qualify_048_live import (CONFOUND_ARMS, SCENARIOS, control_frame,
                                    convert_installed_seed, make_seed, validate_fixture)
from tools.qualify_048_migration import extract_old_source
from yggdrasil.actions import schema
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation, SYSTEM, PROSPECTIVE_GUIDANCE, ASSOCIATIVE_GUIDANCE
from yggdrasil.store import Store


def frame(seed, arm, trial):
    with closing(Store(seed, create=False)) as store:
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["prospective_memory"], state["config"]["associative_memory"] = CONFOUND_ARMS[arm]
            state["config"]["paused"] = False
            store.save(db, state)
        state = store.state(store.db)
        sim = Simulation(store, MockProvider(), LocalArchive(store),
                         clock=VirtualClock(state["tick"]), controlled=True)
        try:
            sim.advance_to_ready()
            with store.transaction() as db:
                config, choices, observation, *_ = sim.prepare_decision(db, store.state(db))
            system = SYSTEM + (PROSPECTIVE_GUIDANCE if config["prospective_memory"] else "") + (
                ASSOCIATIVE_GUIDANCE if config["associative_memory"] else "")
            form = schema(choices, config["prospective_memory"], config["associative_memory"],
                          sim._prospective_included, sim._associative_included)
            system, observation, form = control_frame(arm, trial, system, observation, form, config)
            serialized = json.dumps({"system": system, "observation": observation, "format": form},
                                    ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            return {"choice_keys": sorted(choices), "observation_bytes": len(observation.encode()),
                    "observation_sha256": hashlib.sha256(observation.encode("utf-8")).hexdigest(),
                    "observation": observation,
                    "schema_bytes": len(json.dumps(form).encode()),
                    "system_bytes": len(system.encode()), "wire_sha256": hashlib.sha256(serialized).hexdigest(),
                    "has_prospective": "prospective_memory" in json.loads(observation),
                    "has_associative": "associative_memory" in json.loads(observation)}
        finally:
            sim.stop()


def installed_frame(clone, source, scenario, trial):
    program = Path(__file__).with_name("qualify_048_installed_arm.py")
    command = [sys.executable, str(program), str(clone), str(clone.with_suffix(".jsonl")),
               str(clone.with_name(clone.stem + "-wire.jsonl")), "--port", "1",
               "--cutoff", str(time.time()+30), "--decisions", "1", "--seed-last", "0",
               "--scenario", scenario, "--trial", str(trial), "--prepare-only"]
    completed = subprocess.run(command, cwd=source, env={**os.environ, "PYTHONPATH": str(source)},
                               capture_output=True, text=True, timeout=30)
    if completed.returncode:
        raise RuntimeError(f"Installed-source preflight failed: {completed.stderr[-2000:]}")
    result = json.loads(completed.stdout)
    return {"choice_keys": result["choice_keys"],
            "observation_bytes": result["observation_bytes"],
            "observation_sha256": result["observation_sha256"],
            "observation": result["observation"],
            "schema_bytes": None, "system_bytes": None, "wire_sha256": None,
            "has_prospective": False, "has_associative": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--trials", type=int, default=2)
    args = parser.parse_args()
    if not 1 <= args.trials <= 10:
        parser.error("Choose 1–10 matched seeds.")
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    installed_source = root / "installed-source"
    extract_old_source(installed_source)
    rows = []
    legacy_choice_differences = []
    legacy_observation_differences = []
    for trial in range(args.trials):
        for scenario in SCENARIOS:
            seed = root / f"{scenario}-{trial}-seed.sqlite3"
            make_seed(seed, scenario, trial)
            validate_fixture(seed, scenario)
            digest = hashlib.sha256(seed.read_bytes()).hexdigest()
            for arm in CONFOUND_ARMS:
                clone = root / f"{scenario}-{trial}-{arm}.sqlite3"
                if arm == "A_installed_compatible":
                    convert_installed_seed(seed, clone)
                    result = installed_frame(clone, installed_source, scenario, trial)
                else:
                    clone.write_bytes(seed.read_bytes())
                    if hashlib.sha256(clone.read_bytes()).hexdigest() != digest:
                        raise RuntimeError("Matched clone differs before model-wire preflight.")
                    result = frame(clone, arm, trial)
                rows.append({"scenario": scenario, "trial": trial, "arm": arm,
                             "seed_sha256": digest, **result})
            matched = rows[-len(CONFOUND_ARMS):]
            if any(row["choice_keys"] != matched[1]["choice_keys"] for row in matched[2:]):
                raise RuntimeError(f"B–H offered choices differ for {scenario} seed {trial}.")
            previous = set(matched[0]["choice_keys"])
            current = set(matched[1]["choice_keys"])
            if previous != current:
                legacy_choice_differences.append({"scenario": scenario, "trial": trial,
                    "installed_only": sorted(previous-current), "candidate_only": sorted(current-previous)})
            if matched[0]["observation_sha256"] != matched[1]["observation_sha256"]:
                legacy_observation_differences.append({"scenario": scenario, "trial": trial,
                    "installed_bytes": matched[0]["observation_bytes"],
                    "candidate_bytes": matched[1]["observation_bytes"]})
    (root / "preflight.json").write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    (root / "legacy-choice-differences.json").write_text(
        json.dumps(legacy_choice_differences, indent=2) + "\n", encoding="utf-8")
    (root / "legacy-observation-differences.json").write_text(
        json.dumps(legacy_observation_differences, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"scenarios": len(SCENARIOS), "trials": args.trials,
                      "arms": len(CONFOUND_ARMS), "frames": len(rows),
                      "candidate_choice_parity": True,
                      "installed_choice_mismatches": len(legacy_choice_differences),
                      "installed_observation_mismatches": len(legacy_observation_differences)}, indent=2))


if __name__ == "__main__":
    main()
