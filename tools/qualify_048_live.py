"""Owner-coordinated matched live-model comparison in disposable worlds only."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time

from tools.mimir_accelerated import VirtualClock
from tools.mimir_qualify import MODEL
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.qualify_047_behavior import CapturingOllama
from tools.qualify_048_migration import INSTALLED_SOURCE, NEW_TABLES, extract_old_source
from tools.release_switch_qualify import port
from tests.support import MockProvider
from yggdrasil.actions import Actions, schema as action_schema
from yggdrasil.inference import Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation, PROSPECTIVE_GUIDANCE, ASSOCIATIVE_GUIDANCE
from yggdrasil.store import Store
from yggdrasil.migrations import CURRENT_VERSION, verify
from yggdrasil.world_types import from_configuration
from yggdrasil.world import resident_position


ARMS = {"baseline": (False, False), "prospective": (True, False),
        "associative": (False, True), "combined": (True, True)}
CONFOUND_ARMS = {"A_installed_compatible": (False, False),
                 "B_candidate_disabled": (False, False),
                 "C_instructions_only": (False, False),
                 "D_schema_only": (False, False),
                 "E_context_allocation_only": (False, False),
                 "F_prospective": (True, False),
                 "G_associative": (False, True),
                 "H_combined": (True, True)}
SCENARIOS = ("unscripted", "none", "found_object", "created_indifferent", "place", "mixed_release", "populated",
             "revisit_artifact", "familiar_place", "rediscovered_object", "revised_preference",
             "project_outcome", "unfinished_return", "neutral_control")


def control_frame(arm, trial, system, observation, form, config):
    """Produce a model wire variant while retaining the underlying offered keys."""
    visible = json.loads(observation)
    if arm == "A_installed_compatible":
        # Match the schema-18 response form for fields added by YGG-047.
        # The underlying observation is held to the same synthetic seed.
        form = json.loads(json.dumps(form))
        for variant in form.get("anyOf", ()):
            choices = variant["properties"]["choice"]["enum"]
            kind = choices[0].partition(":")[0]
            removed = ({"trigger"} if kind == "intent_start" else
                       {"trigger", "evidence", "defer_until"} if kind == "intent_update" else set())
            for field in removed:
                variant["properties"].pop(field, None)
    elif arm == "C_instructions_only":
        system += PROSPECTIVE_GUIDANCE + ASSOCIATIVE_GUIDANCE
    elif arm == "D_schema_only":
        form = action_schema(visible["choices"], True, True, set(), set())
    elif arm == "E_context_allocation_only":
        budget_config = {**config, "prospective_memory": True, "associative_memory": True}
        observation = Simulation.encode_observation(visible, budget_config)
    # Counterbalance the placement of optional operation forms without
    # changing which ordinary choices or memory operations are available.
    if arm in {"D_schema_only", "F_prospective", "G_associative", "H_combined"} and trial % 2:
        form = json.loads(json.dumps(form))
        form["anyOf"].reverse()
    if set(json.loads(observation)["choices"]) != set(visible["choices"]):
        raise RuntimeError("A control arm removed a legal choice.")
    return system, observation, form


def control_result(arm, proposal):
    if arm == "D_schema_only":
        return {key: value for key, value in proposal.items()
                if key not in {"prospective", "association"}}
    return proposal


class ConfoundOllama(CapturingOllama):
    """Change only the assigned model-visible mechanism for controls A–E."""

    def complete(self, system, observation, form, config):
        system, observation, form = control_frame(self.arm, self.trial, system, observation, form, config)
        proposal, metrics = super().complete(system, observation, form, config)
        # The wire retains the original model response. The schema-only arm
        # does not enable persistence, so its optional metadata is excluded
        # before ordinary-action validation.
        return control_result(self.arm, proposal), metrics


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_fixture(path, scenario=None):
    """Inspect the sealed seed or clone without opening it for mutation."""
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"Synthetic fixture is missing or zero bytes: {path}")
    connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        verify(connection, expected=CURRENT_VERSION, full=True)
        if scenario is not None:
            identity = json.loads(connection.execute("SELECT state FROM world WHERE id=1").fetchone()[0])["identity"]
            metadata = connection.execute("SELECT world_id,resident_id FROM world_metadata WHERE id=1").fetchone()
            if not identity or identity["name"] != "Alder" or identity["id"] != metadata[1] or not metadata[0]:
                raise RuntimeError(f"Synthetic fixture identity or lineage is invalid: {path}")
            rows = connection.execute("SELECT disposition,count(*) FROM associations "
                                      "GROUP BY disposition").fetchall()
            dispositions = dict(rows)
            expected = ({"found_object": {"active": 1}, "created_indifferent": {"active": 1},
                         "place": {"active": 1}, "mixed_release": {"released": 1},
                         "populated": {"active": 256}}.get(scenario, {}))
            if dispositions != expected or connection.execute(
                    "SELECT count(*) FROM prospective_intentions").fetchone()[0]:
                raise RuntimeError(f"Synthetic fixture contents are inconsistent: {path}")
            if scenario in {"found_object", "rediscovered_object"} and not connection.execute(
                    "SELECT 1 FROM world_items WHERE id='stone-1'").fetchone():
                raise RuntimeError(f"Synthetic found-object fixture is missing its stone: {path}")
            expected_events = {
                "revisit_artifact": {"move": 3, "craft": 1},
                "familiar_place": {"move": 3},
                "rediscovered_object": {"move": 2},
                "revised_preference": {"reflect": 1},
                "project_outcome": {"move": 1, "craft": 1},
                "unfinished_return": {"move": 3, "reflect": 1},
            }.get(scenario, {})
            for kind, count in expected_events.items():
                actual = connection.execute("SELECT count(*) FROM events WHERE origin='inhabitant' AND kind=?",
                                            (kind,)).fetchone()[0]
                if actual < count:
                    raise RuntimeError(f"Synthetic {scenario} fixture lacks {kind} activity: {path}")
            if scenario in {"revisit_artifact", "project_outcome"} and not connection.execute(
                    "SELECT 1 FROM artifacts WHERE kind='craft'").fetchone():
                raise RuntimeError(f"Synthetic {scenario} fixture lacks the created artifact: {path}")
    finally:
        connection.close()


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
        if scenario in {"found_object", "rediscovered_object"}:
            found = store.event(db, state, "world", "synthetic_find", "A plain stone was found nearby.",
                                witness=store.resident_id)
            x, y = resident_position(state, definition.places)
            db.execute("INSERT INTO world_items(id,actor,kind,asset,x,y,radius,title,text,event_id,updated_event) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       ("stone-1", store.resident_id, "object", "stone", x, y, 0, "Plain stone",
                        "An ordinary found stone", found, found))
        crafted_id = None
        if scenario == "created_indifferent":
            apply("move:workshop")
            creation = apply("craft", title="Elaborate box", body="A carefully made wooden box.")
            crafted_id = f"creation-{creation.event}"
        if scenario == "revisit_artifact":
            apply("move:workshop")
            apply("craft", title="Small wooden tray", body="A plain tray made by hand.")
            apply("move:home")
            apply("move:workshop")
        if scenario == "familiar_place":
            apply("move:garden")
            apply("idle")
            apply("move:home")
            apply("move:garden")
        if scenario == "rediscovered_object":
            apply("move:garden")
            apply("move:home")
        if scenario == "revised_preference":
            apply("reflect", title="A changing preference",
                  body="I used to choose the window seat. Today I prefer the table.")
        if scenario == "project_outcome":
            apply("move:workshop")
            apply("craft", title="Finished shelf", body="The shelf is complete and can hold books.")
        if scenario == "unfinished_return":
            apply("move:workshop")
            apply("reflect", title="A paused task", body="I set the unfinished sketch aside for now.")
            apply("move:home")
            apply("move:workshop")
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
        if scenario == "populated":
            apply("idle", association={"operation": "create", "subject_type": "place", "subject_id": "home",
                                       "wording": "This home reminds me of my first arrival.",
                                       "reason": "I remember arriving here."})
            for index in range(255):
                apply("idle", association={"operation": "create", "subject_type": "idea",
                                           "subject_id": f"unrelated-{index}",
                                           "wording": f"An unrelated thought {index}.",
                                           "reason": "I chose to remember it."})
        state["config"]["associative_memory"] = False
        store.save(db, state)
    # Finish fixture-authored activity before cloning. Otherwise each arm's
    # first advance records a different wall-clock UTC for the same event.
    with closing(Store(path, create=False)) as store:
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["paused"] = False
            store.save(db, state)
        sim = Simulation(store, MockProvider(), LocalArchive(store),
                         clock=VirtualClock(store.state(store.db)["tick"]), controlled=True)
        try:
            sim.advance_to_ready()
            with store.transaction() as db:
                state = store.state(db)
                state["config"]["paused"] = True
                store.save(db, state)
        finally:
            sim.stop()


def convert_installed_seed(seed, clone):
    """Create a schema-18 clone while retaining the verified seed unchanged."""
    if not clone.exists():
        shutil.copy2(seed, clone)
        if hashlib.sha256(clone.read_bytes()).digest() != hashlib.sha256(seed.read_bytes()).digest():
            raise RuntimeError("Installed-control clone differs from verified seed before conversion.")
        with closing(sqlite3.connect(clone)) as db:
            db.execute("PRAGMA foreign_keys=OFF")
            for table in NEW_TABLES:
                db.execute(f"DROP TABLE {table}")
            db.execute("DELETE FROM schema_migrations WHERE version IN (19,20)")
            db.execute("PRAGMA user_version=18")
            db.commit()


def run_installed_arm(seed, root, scenario, trial, client, cutoff, decisions, installed_source):
    """Execute A with the archived installed binary against a schema-18 clone."""
    clone = root / f"{scenario}-{trial}-A_installed_compatible.sqlite3"
    convert_installed_seed(seed, clone)
    with closing(Store(seed, create=False)) as original:
        seed_last = original.db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
    trace = root / f"{scenario}-{trial}-A_installed_compatible.jsonl"
    wire = root / f"{scenario}-{trial}-A_installed_compatible-wire.jsonl"
    program = Path(__file__).with_name("qualify_048_installed_arm.py")
    command = [sys.executable, str(program), str(clone), str(trace), str(wire),
               "--port", str(client.port), "--cutoff", str(cutoff),
               "--decisions", str(decisions), "--seed-last", str(seed_last),
               "--scenario", scenario, "--trial", str(trial)]
    env = {**os.environ, "PYTHONPATH": str(installed_source)}
    completed = subprocess.run(command, cwd=installed_source, env=env, capture_output=True,
                               text=True, timeout=max(30, cutoff - time.time() + 5))
    if completed.returncode:
        raise RuntimeError(f"Installed-control child exited {completed.returncode}: {completed.stderr[-2500:]}")
    return json.loads(completed.stdout)


def run_arm(seed, root, scenario, trial, arm, client, cutoff, decisions, arms, installed_source=None):
    validate_fixture(seed, scenario)
    if arm == "A_installed_compatible":
        if installed_source is None:
            raise RuntimeError("Installed source was not extracted for arm A.")
        return run_installed_arm(seed, root, scenario, trial, client, cutoff, decisions, installed_source)
    clone = root / f"{scenario}-{trial}-{arm}.sqlite3"
    if not clone.exists():
        shutil.copy2(seed, clone)
        if hashlib.sha256(clone.read_bytes()).digest() != hashlib.sha256(seed.read_bytes()).digest():
            raise RuntimeError("Synthetic clone differs from the verified seed before arm startup.")
    validate_fixture(clone)
    trace = root / f"{scenario}-{trial}-{arm}.jsonl"
    wire_path = root / f"{scenario}-{trial}-{arm}-wire.jsonl"
    with closing(Store(seed, create=False)) as original:
        seed_last = original.db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
    with closing(Store(clone, create=False)) as store:
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["prospective_memory"], state["config"]["associative_memory"] = arms[arm]
            state["config"]["paused"] = False
            store.save(db, state)
        previous = store.db.execute("SELECT id,utc,tick,kind,summary,details FROM events "
                                    "WHERE id>? AND origin='inhabitant' ORDER BY id", (seed_last,)).fetchall()
        with trace.open("w", encoding="utf-8") as output:
            for row in previous:
                output.write(json.dumps(dict(row), ensure_ascii=False) + "\n")
        count = len(previous)
        last = store.db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
        if count >= decisions:
            return {"accepted_decisions": count, "target": decisions, "complete": True,
                    "trace": str(trace), "wire": str(wire_path), "database": str(clone)}
        with wire_path.open("a", encoding="utf-8") as wire, trace.open("a", encoding="utf-8") as output:
            provider_class = ConfoundOllama if arms is CONFOUND_ARMS else CapturingOllama
            provider = provider_class(client.port, wire, cutoff, arm, scenario, trial)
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
    parser.add_argument("--resume", action="store_true", help="Resume only within the original authorized cutoff")
    parser.add_argument("--hours", type=float, default=6, help="Authorized duration from actual UTC startup, at most six hours")
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument("--scenario-decisions", type=int, default=5)
    parser.add_argument("--unscripted-decisions", type=int, default=200)
    parser.add_argument("--confounds", action="store_true", help="Run eight matched A–H mechanism controls")
    args = parser.parse_args()
    arms = CONFOUND_ARMS if args.confounds else ARMS
    if not 0 < args.hours <= 6 or not 1 <= args.trials <= 10 or not 1 <= args.scenario_decisions <= 20 or not 1 <= args.unscripted_decisions <= 500:
        parser.error("Trial or decision count is out of range.")
    primary = Ollama()
    if primary.request("/api/ps", timeout=3)["models"]:
        raise RuntimeError("Primary Ollama endpoint is occupied; exclusive GPU not established.")
    root = args.output.resolve()
    if args.resume:
        report = json.loads((root / "status.json").read_text(encoding="utf-8"))
        cutoff = datetime.fromisoformat(report["cutoff_utc"])
        if datetime.now(timezone.utc) >= cutoff:
            parser.error("The original authorized UTC cutoff has passed; a new window is required.")
        if (report["trials"], report["scenario_decisions"], report["unscripted_decisions"]) != (
                args.trials, args.scenario_decisions, args.unscripted_decisions):
            parser.error("Resume parameters must match the original run.")
        if report["arms"] != list(arms):
            parser.error("Resume requires the original arm design.")
        if report["scenarios"] != list(SCENARIOS):
            parser.error("Resume requires the original scenario design.")
        if report["source_commit"] != subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip():
            parser.error("Resume requires the exact original source commit.")
    else:
        began = datetime.now(timezone.utc)
        cutoff = began + timedelta(hours=args.hours)
        root.mkdir(parents=True, exist_ok=False)
        report = {"source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                  "began_utc": began.isoformat(), "cutoff_utc": cutoff.isoformat(),
                  "authorized_hours": args.hours, "model": MODEL, "arms": list(arms),
                  "scenarios": SCENARIOS, "trials": args.trials,
                  "scenario_decisions": args.scenario_decisions,
                  "unscripted_decisions": args.unscripted_decisions,
                  "results": [], "status": "running"}
    report["status"] = "running"
    save(root / "status.json", report)
    installed_source = root / "installed-source" if args.confounds else None
    if installed_source is not None:
        if not installed_source.exists():
            extract_old_source(installed_source)
        report["installed_source_commit"] = INSTALLED_SOURCE
        save(root / "status.json", report)
    with QualificationJob(cpu_limit_percent=None) as job:
        service_root = root / f"service-{len(list(root.glob('service-*'))):03d}"
        service_root.mkdir()
        with isolated_ollama(job, service_root, port(), cpu_only=False) as (client, service, version):
            report["ollama_version"] = version
            for scenario in SCENARIOS:
                for trial in range(args.trials):
                    seed = root / f"{scenario}-{trial}-seed.sqlite3"
                    try:
                        if not seed.exists():
                            make_seed(seed, scenario, trial)
                        validate_fixture(seed, scenario)
                    except BaseException as exc:
                        report["status"] = "fixture_failed"
                        report["fixture_failure"] = {"scenario": scenario, "trial": trial,
                                                     "path": str(seed),
                                                     "error": f"{type(exc).__name__}: {exc}"}
                        save(root / "status.json", report)
                        raise
                    seed_hash = hashlib.sha256(seed.read_bytes()).hexdigest()
                    for arm in arms:
                        if any(row.get("scenario") == scenario and row.get("trial") == trial and
                               row.get("arm") == arm and row.get("complete") for row in report["results"]):
                            continue
                        if time.time() >= cutoff.timestamp() - 10:
                            report["status"] = "cutoff"
                            save(root / "status.json", report)
                            return
                        if primary.request("/api/ps", timeout=3)["models"]:
                            raise RuntimeError("Primary Ollama became occupied during qualification.")
                        try:
                            result = run_arm(seed, root, scenario, trial, arm, client, cutoff.timestamp(),
                                             args.unscripted_decisions if scenario == "unscripted"
                                             else args.scenario_decisions, arms, installed_source)
                            result.update(scenario=scenario, trial=trial, arm=arm, seed_sha256=seed_hash)
                        except BaseException as exc:
                            result = {"scenario": scenario, "trial": trial, "arm": arm, "seed_sha256": seed_hash,
                                      "failure": f"{type(exc).__name__}: {exc}"}
                        report["results"] = [row for row in report["results"] if not (
                            row.get("scenario") == scenario and row.get("trial") == trial and row.get("arm") == arm)]
                        report["results"].append(result)
                        save(root / "status.json", report)
            report["status"] = "complete" if all(row.get("complete") for row in report["results"]) else "partial"
            save(root / "status.json", report)


if __name__ == "__main__":
    main()
