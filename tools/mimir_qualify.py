"""Run matched disposable V1 worlds with one isolated, CPU-only local model."""

import argparse
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
from statistics import median
import subprocess
import sys
import tarfile
from time import monotonic, sleep

BASELINE = "d6df2b787a1022e51ffbafed7a99d82adbbe5ae4"
SCENARIOS = ("journals", "reading", "projects")
MODEL = "qwen3.8:27b"
WORKER = "import os,runpy; runpy.run_path(os.environ['YGG_MIMIR_HARNESS'],run_name='__main__')"


def setup_fixture(path, scenario):
    from yggdrasil.actions import Actions
    from yggdrasil.knowledge import LocalArchive
    from yggdrasil.store import Store

    seed = 400 + SCENARIOS.index(scenario)
    with closing(Store(path, terrain_seed=seed)) as store, store.transaction() as db:
        state = store.state(db)
        state["config"].update(model=MODEL, interval=11, context=4096, tokens=640, timeout=180, retries=1, paused=True)
        state["place"] = "library" if scenario != "projects" else "home"
        store.save(db, state)
        actions = Actions(store, LocalArchive(store))
        sequence = 0

        def apply(choice, **data):
            nonlocal sequence
            sequence += 1
            return actions.execute(db, state, {"choice": choice, **data}, f"fixture-{sequence}", {})

        apply("awaken", title={"journals": "Linden", "reading": "Reed", "projects": "Cedar"}[scenario],
              body="I have been learning this place and keeping a few notes about it.")
        if scenario == "journals":
            for index in range(24):
                apply("reflect", title="Light and attention", body=(
                    "The reading table faces the shelves. I have thought about light on wood and on the pond. "
                    f"I put away the notebook after entry {index}."))
        elif scenario == "reading":
            event = store.event(db, state, "owner", "library_add", "Stocked a synthetic three-part work.")
            db.execute("INSERT INTO library_works VALUES (?,?,?,?,?,?,?)",
                       ("fixture-reading", "Notes on an artificial habitat", "Nature",
                        "The first section considers sheltered banks.\n\n"
                        "The second section describes the structure of a nest.\n\n"
                        "The final section compares the two habitats.", "Test fixture", "Original fixture", event))
            state["recent_readings"].append("fixture-reading")
            for _ in range(4):
                apply("read:fixture-reading")
            from yggdrasil.research import identifier, source_url
            key = "fixture-eligible"
            identifier(key)
            info = {"id": key, "title": "Public-domain fixture", "author": "Example", "subject": "Nature",
                    "description": "Synthetic cached text", "published": "1890", "publisher": "Example",
                    "rights": "public domain", "url": source_url(key), "provenance": "Qualification fixture"}
            db.execute("INSERT INTO ia_books(id,info,rights_verified,updated) VALUES (?,?,1,0)", (key, json.dumps(info)))
            db.executemany("INSERT INTO ia_text VALUES (?,?,?)",
                           [(key, 0, "An illustrative first passage."), (key, 1, "A distinct second passage.")])
            db.execute("UPDATE ia_runtime SET active=? WHERE id=1", (key,))
        else:
            draft = apply("draft", title="Measurements for a bench", body="I can revise the measurements later.")
            apply("profile", category="project", title="Bench measurements",
                  body="An unfinished draft on bench measurements.", evidence=draft.event)
        store.save(db, state)


def trial(path, seconds, ollama_port, output, cpu_threads):
    from yggdrasil.inference import Ollama
    from yggdrasil.knowledge import LocalArchive
    from yggdrasil.simulation import Simulation
    from yggdrasil.store import Store

    class MeasuredOllama(Ollama):
        def complete(self, system, observation, schema, config):
            context = json.loads(observation)
            memory = context.get("recalled_memory", [])
            categories = []
            with db.lock:
                for item in memory:
                    source = db.db.execute("SELECT kind FROM events WHERE id=?", (item["event_id"],)).fetchone()
                    categories.append(item.get("category", "journal" if source and source[0] == "reflect" else item["basis"]))
            sample = {
                "memory": dict(Counter(categories)), "choices": len(context.get("choices", {})),
                "section_bytes": {key: len(json.dumps(value, ensure_ascii=False).encode())
                                  for key, value in context.items()},
            }
            try:
                response, metrics = super().complete(system, observation, schema, config)
                sample["prompt_tokens"] = metrics.get("prompt_eval_count")
            except Exception as error:
                sample["failure"] = type(error).__name__
                raise
            finally:
                observations.write(json.dumps(sample, separators=(",", ":")) + "\n")
                observations.flush()
            return response, metrics

    with (output / "context.jsonl").open("x", encoding="utf-8") as observations:
        with closing(Store(path, create=False)) as db:
            before = db.db.execute("SELECT COALESCE(max(id),0) FROM events").fetchone()[0]
            provider = MeasuredOllama(ollama_port, cpu_threads=cpu_threads)
            sim = Simulation(db, provider, LocalArchive())
            try:
                start = monotonic()
                sim.admin("resume", {})
                while monotonic() - start < seconds:
                    if not sim.worker.is_alive():
                        raise RuntimeError("The cognition worker exited during qualification.")
                    sleep(.25)
                sim.admin("pause", {})
                original = sim.snapshot()["identity"]
                elapsed = round(monotonic() - start, 3)
            finally:
                sim.stop()
        with closing(Store(path, create=False)) as reopened:
            verified = reopened.state(reopened.db)
            if verified["identity"] != original or not verified["config"]["paused"]:
                raise RuntimeError("Identity or pause state differed after reopening the trial.")
    (output / "window.json").write_text(json.dumps({"after_event": before, "elapsed_seconds": elapsed,
                                                  "identity_preserved_on_reopen": True}), encoding="utf-8")


def run(args):
    from tools.preserve import capture

    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    candidate = Path(__file__).resolve().parent.parent
    baseline = root / "baseline-runtime"
    baseline.mkdir()
    bundle = root / "baseline.tar"
    subprocess.run(["git", "archive", "--format=tar", "-o", str(bundle), BASELINE, "yggdrasil", "web"],
                   cwd=candidate, timeout=30, check=True)
    with tarfile.open(bundle) as archive:
        archive.extractall(baseline, filter="data")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=candidate, text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=candidate, text=True).strip())
    env = os.environ | {"YGG_MIMIR_HARNESS": str(Path(__file__).resolve()), "PYTHONDONTWRITEBYTECODE": "1"}
    cases = SCENARIOS[:1] if args.smoke else SCENARIOS
    for scenario in cases:
        case = root / scenario
        case.mkdir()
        fixture = case / "source.sqlite3"
        subprocess.run([sys.executable, "-c", WORKER, "--fixture", scenario, str(fixture)],
                       cwd=baseline, env=env, timeout=45, check=True)
        capture(fixture, case / "matched-source")
        for arm in ("baseline", "candidate"):
            destination = case / arm
            sealed = case / "matched-source" / "world.sqlite3"
            if arm == "candidate":
                capture(sealed, destination, operation="upgrade")
            else:
                destination.mkdir()
                shutil.copy2(sealed, destination / "world.sqlite3")
    if args.fixtures_only:
        print("Matched fixture copies verified. No model requests were made.")
        return
    run_pairs(root, candidate, baseline, cases, env, args, revision, dirty)


def run_pairs(root, candidate, baseline, cases, env, args, revision, dirty):
    from tools.mimir_baseline import measure
    from tools.qualify_cpu_ollama import CPU_THREADS, QualificationJob, cpu_ollama, observational_sample
    from tools.release_switch_qualify import port
    from tools.smoke import request

    owner = request(8765, "/api/ready")
    if not owner["ready"] or owner["model"] != MODEL:
        raise RuntimeError("The expected production backend is unavailable.")
    provider_port = port()
    report = {"baseline": BASELINE, "candidate": revision, "candidate_dirty": dirty, "smoke": args.smoke,
              "hardware": "isolated CPU", "model": MODEL, "pairs": {}, "network": "disabled in autonomous worlds"}
    with QualificationJob() as job:
        if job.available_memory_gib() < 52:
            raise RuntimeError("The host does not meet the free-memory floor for concurrent CPU-only qualification.")
        with cpu_ollama(job, root, provider_port) as (provider, _, version):
            report["ollama"] = version
            for index, scenario in enumerate(cases):
                report["pairs"][scenario] = {}
                order = ("candidate", "baseline") if index % 2 else ("baseline", "candidate")
                for arm in order:
                    out = root / scenario / arm
                    world = out / "world.sqlite3"
                    working = baseline if arm == "baseline" else candidate
                    argv = [sys.executable, "-u", "-c", WORKER, "--trial", str(world), str(args.seconds),
                            str(provider_port), str(out), str(CPU_THREADS)]
                    with (out / "worker.log").open("wb") as log:
                        process = job.launch(argv, log, env=env, cwd=working)
                        deadline = monotonic() + args.seconds + 60
                        while process.poll() is None:
                            sample = observational_sample(job, provider, owner["pid"])
                            if not sample["genesis_ready_on_original_process"] or monotonic() > deadline:
                                raise RuntimeError("The bounded trial lost its production safety condition.")
                            sleep(10)
                    if process.returncode:
                        raise RuntimeError(f"The {scenario} {arm} trial failed. Review its worker log.")
                    bounds = json.loads((out / "window.json").read_text())
                    context = [json.loads(line) for line in (out / "context.jsonl").read_text().splitlines()]
                    prompt_sizes = [sum(row["section_bytes"].values()) for row in context]
                    report["pairs"][scenario][arm] = bounds | measure(world, bounds["after_event"]) | {
                        "measured_attempts": len(context),
                        "prompts_with_three_or_more_journal_excerpts": sum(row["memory"].get("journal", 0) >= 3
                                                                         for row in context),
                        "median_context_section_bytes": median(prompt_sizes) if prompt_sizes else 0,
                    }
                    (root / "comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--fixture":
        setup_fixture(Path(sys.argv[3]), sys.argv[2])
        return
    if len(sys.argv) > 1 and sys.argv[1] == "--trial":
        trial(Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), Path(sys.argv[5]), int(sys.argv[6]))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true", help="Run one short pair, without claiming full qualification.")
    parser.add_argument("--fixtures-only", action="store_true")
    parser.add_argument("--seconds", type=int, help="Use a shorter interval for smoke only.")
    args = parser.parse_args()
    if args.seconds is not None and (not args.smoke or not 60 <= args.seconds <= 240):
        parser.error("A smoke arm may run for 60–240 seconds. Full arms are fixed at 45 minutes.")
    args.seconds = args.seconds or (150 if args.smoke else 2700)
    run(args)


if __name__ == "__main__":
    main()
