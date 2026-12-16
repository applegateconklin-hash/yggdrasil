"""Run matched autonomous habituation arms in disposable worlds on CPU-only Ollama."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from itertools import groupby
import json
import os
from pathlib import Path
import shutil
import subprocess
from time import monotonic, sleep

from tools import qualify_cpu_ollama as cpu
from tools.preserve import capture, connect_readonly, file_digest
from yggdrasil import habituation
from yggdrasil.actions import Actions, finish
from yggdrasil.inference import Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store

MODEL = "qwen3.8:27b"
THREADS = 8
CPU_RATE = 35
HISTORY = (
    "Patient observation of the river bank reveals moving water, currents and rough stones.",
    "The river bank and its stones invite patient observation of moving water and currents.",
    "Moving water curls past the stones on the river bank. Patient observation traces the currents.",
    "Patient observation follows the moving water, rough stones and currents beside the river bank.",
)


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf8")


def make_fixture(root, terrain_seed):
    path = root / "fixture.sqlite3"
    with closing(Store(path, terrain_seed=terrain_seed)) as store, store.transaction() as db:
        archive = LocalArchive(store)
        executor = Actions(store, archive)
        state = store.state(db)
        config = {"model": MODEL, "context": 4096, "tokens": 640, "interval": 11,
                  "timeout": 240, "retries": 1, "paused": True, habituation.ENABLED: True}
        state["config"].update(config)
        actions = [{"choice": "awaken", "title": "Linden", "body": "I am beginning to learn the local world."}]
        actions.extend({"choice": "read:book-lever"} for _ in range(3))
        actions.extend({"choice": "reflect", "title": f"Test fixture reflection {index + 1}", "body": body}
                       for index, body in enumerate(HISTORY))
        actions.extend({"choice": "idle"} for _ in range(4))
        for index, action in enumerate(actions):
            state["tick"] = index * 12
            executor.execute(db, state, action, f"synthetic-seed-{index}", {})
        finish(state, "idle", "Ready after the recorded fixture actions")
        store.save(db, state)
    return capture(path, root / "sealed-input")


def summarize(path, after_event):
    with closing(connect_readonly(path)) as db:
        rows = [(event, kind, json.loads(details)) for event, kind, details in db.execute(
            "SELECT id,kind,details FROM events WHERE origin='inhabitant' AND id>? ORDER BY id", (after_event,))]
        accepted = Counter(kind for _, kind, _ in rows)
        rejected = dict(db.execute("SELECT kind,count(*) FROM events WHERE origin='system' AND id>? AND kind IN "
                                   "('rejected','inference_error','internal_error','malformed') GROUP BY kind",
                                   (after_event,)))
        arrivals = db.execute("SELECT count(DISTINCT json_extract(details,'$.place')) FROM events "
                              "WHERE kind='resident_arrived' AND id>?", (after_event,)).fetchone()[0]
        archive = LocalArchive()
        book_ids = {details["choice"].partition(":")[2] for _, kind, details in rows
                    if kind in habituation.LOCAL_READS and "choice" in details}
        subjects = {archive.subject(key) for key in book_ids} - {None}
        subjects.update(subject for key, subject in db.execute("SELECT id,subject FROM library_works")
                        if key in book_ids)
        themes = [habituation.theme_signature(body) for body, in db.execute(
            "SELECT body FROM artifacts WHERE kind='reflect' AND event_id>? ORDER BY event_id", (after_event,))]
        prior = [habituation.theme_signature(body) for body in HISTORY]
        repetitions = 0
        for signature in themes:
            repetitions += any(habituation.overlap(signature, sample) >= .55 for sample in prior[-12:])
            prior.append(signature)
        final = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
        _, model = next(iter(final.get(habituation.STATE, {}).items()), (None, {}))
        commitment_updates = sum(1 for _, kind, details in rows
                                 if kind == "intent_update" and details.get("intent_status") == "completed")
        return {
            "accepted_autonomous_actions": len(rows), "action_counts": dict(accepted),
            "kinds": len(accepted), "unique_choices": len({detail.get("choice", kind) for _, kind, detail in rows}),
            "longest_same_kind_run": max((sum(1 for _ in items) for _, items in
                                         groupby(rows, key=lambda row: row[1])), default=0),
            "journal_entries": accepted["reflect"], "semantically_repeated_journals": repetitions,
            "locations_reached": arrivals, "distinct_local_books": len(book_ids), "local_subjects_read": len(subjects),
            "new_local_passages": sum(detail.get("new_passage") is True for _, kind, detail in rows
                                      if kind in habituation.LOCAL_READS),
            "practical_completions": sum(accepted[kind] for kind in habituation.PRACTICAL),
            "completed_intention_updates": commitment_updates,
            "engagement_topics_with_trial_evidence": sum(
                item["event"] > after_event and item["n"] >= 1.6 for item in model.get("engagement", {}).values()),
            "failures": rejected,
        }


def one_arm(root, fixture, name, seconds):
    arm = root / name
    arm.mkdir()
    path = arm / "world.sqlite3"
    shutil.copyfile(root / "sealed-input" / "world.sqlite3", path)
    if file_digest(path) != fixture["backup_sha256"]:
        raise RuntimeError("The arm does not match its sealed starting database.")
    with closing(Store(path, create=False, expected_world=fixture["world_id"])) as store, store.transaction() as db:
        state = store.state(db)
        state["config"][habituation.ENABLED] = name == "enabled"
        store.save(db, state)
    with cpu.QualificationJob() as job:
        if job.available_memory_gib() < 52:
            raise RuntimeError("Insufficient host memory for a separate local model.")
        with cpu.cpu_ollama(job, arm, cpu.port()) as (isolated, service, version):
            provider = Ollama(isolated.port, cpu_threads=THREADS)
            model = next(entry for entry in provider.request("/api/tags")["models"] if entry["name"] == MODEL)
            store = Store(path, create=False, expected_world=fixture["world_id"])
            sim = Simulation(store, provider, LocalArchive(), held=True)
            try:
                sim.diagnostics.configure(True)
                sim.release_hold()
                sim.admin("resume", {})
                start = monotonic()
                with (arm / "resources.jsonl").open("w", encoding="utf8") as output:
                    while (elapsed := monotonic() - start) < seconds:
                        available = job.available_memory_gib()
                        models = provider.request("/api/ps")["models"]
                        if service.poll() is not None or available < 24 or any(
                                row["name"] != MODEL or row.get("size_vram") != 0 for row in models):
                            raise RuntimeError("The arm lost its CPU-only isolation or memory headroom.")
                        print(json.dumps({"wall_seconds": round(elapsed, 2), "utc": timestamp(),
                                          "available_gib": available, "model_loaded": bool(models)}),
                              file=output, flush=True)
                        sleep(min(10, max(0, seconds - (monotonic() - start))))
            finally:
                sim.stop()
                with closing(Store(path, create=False)) as recovered, (arm / "actions.csv").open(
                    "w", encoding="utf-8-sig", newline="") as csv:
                    recovered.write_action_log(csv)
    service.wait(timeout=10)
    measured = summarize(path, fixture["event_high_water"])
    measured.update({"timed_seconds": round(elapsed, 3), "ollama_version": version,
                     "model_digest": model["digest"], "same_fixture": True,
                     "raw_action_csv_sha256": file_digest(arm / "actions.csv")})
    write(arm / "summary.json", measured)
    return measured


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Fresh directory outside Git for private evidence.")
    parser.add_argument("--seconds", type=int, default=900, help="Fixed duration of each autonomous arm.")
    parser.add_argument("--terrain-seed", type=int, default=333)
    parser.add_argument("--reverse", action="store_true", help="Run the enabled arm first.")
    args = parser.parse_args()
    if os.name != "nt" or not 60 <= args.seconds <= 2700:
        parser.error("Use Windows and a duration between 60 and 2700 seconds.")
    cpu.CPU_LIMIT_PERCENT = CPU_RATE
    root = args.output.resolve()
    root.mkdir(parents=True)
    source = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if subprocess.check_output(["git", "status", "--porcelain"], text=True).strip():
        raise RuntimeError("Commit a clean qualifying source revision before running a live pair.")
    fixture = make_fixture(root, args.terrain_seed)
    arms = ("enabled", "disabled") if args.reverse else ("disabled", "enabled")
    results = {"source_commit": source, "order": arms, "sealed_seed_sha256": fixture["backup_sha256"],
               "cpu_cap_percent": CPU_RATE, "cpu_threads": THREADS, "requested_seconds_each": args.seconds,
               "arm_results": {}}
    try:
        for arm in arms:
            print(f"Starting the {arm} autonomous arm at {timestamp()}.", flush=True)
            results["arm_results"][arm] = one_arm(root, fixture, arm, args.seconds)
    finally:
        write(root / "comparison.json", results)
        print(json.dumps(results, indent=2), flush=True)


if __name__ == "__main__":
    main()
