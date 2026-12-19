"""Run matched disposable V1 worlds using one guarded local inference endpoint."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import timedelta
import hashlib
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
FAILED_CANDIDATE = "0b8c4b7e02bcb431bb89b8af0ae5b15f13ceb0e0"
SCENARIOS = ("journals", "reading", "projects")
DIAGNOSTIC_SCENARIOS = (*SCENARIOS, "intentions_v2")
MODEL = "qwen3.8:27b"
SEEDED_NAMES = {"journals": "Linden", "reading": "Reed", "projects": "Cedar", "intentions_v2": "Ash"}
SEEDED_DESCRIPTION = "I have been learning this place and keeping a few notes about it."
WORKER = "import os,runpy; runpy.run_path(os.environ['YGG_MIMIR_HARNESS'],run_name='__main__')"


def wire_response(reply, schema):
    """Keep exact model-selected JSON, excluding reasoning and other response fields."""
    result = {field: reply[field] for field in ("done", "done_reason", "model", "total_duration",
                                               "prompt_eval_count", "eval_count", "eval_duration") if field in reply}
    message = reply.get("message", {})
    raw = message.get("content") if isinstance(message, dict) else None
    if isinstance(raw, str):
        try:
            value = json.loads(raw)
        except ValueError:
            value = None
        forms = schema.get("anyOf", [schema])
        permitted = isinstance(value, dict) and isinstance(value.get("choice"), str) and any(
            set(form.get("required", ())) <= value.keys() <= form.get("properties", {}).keys()
            and value["choice"] in form["properties"].get("choice", {}).get("enum", ())
            for form in forms
        )
        if permitted and not any(marker in raw.casefold() for marker in ("<think", "</think", "<analysis", "</analysis")):
            result["selected_json"] = raw
        else:
            result["unretained_content_sha256"] = hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()
    return result


def preserve_hashes(root):
    files = sorted(path for path in root.rglob("*") if path.is_file()
                   and (path.suffix in {".json", ".jsonl", ".sqlite3", ".tar", ".log", ".py"}
                        or path.name.endswith(("-wal", "-shm"))))
    with (root / "sha256.json").open("x", encoding="ascii") as result:
        values = {}
        for file in files:
            with file.open("rb") as content:
                values[file.relative_to(root).as_posix()] = hashlib.file_digest(content, "sha256").hexdigest()
        json.dump(values, result, indent=2)
        result.write("\n")


def audit_wire(path, scenario, model, config, *, allow_cpu_threads=False):
    expected = {"num_ctx": config["context"], "num_predict": config["tokens"], "temperature": 0.65}
    count = 0
    with path.open(encoding="utf-8") as source:
        for line in source:
            row = json.loads(line)
            request = row["input"]
            options = dict(request.get("options") or {})
            if allow_cpu_threads:
                options.pop("num_thread", None)
                options.pop("num_gpu", None)
            if (request.get("model") != model or request.get("think") is not False
                    or options != expected):
                raise RuntimeError("The recorded model request drifted from the matched inference profile.")
            message = next((item.get("content") for item in request.get("messages", ())
                            if item.get("role") == "user"), None)
            observed = json.loads(message) if isinstance(message, str) else {}
            identity = observed.get("identity") or {}
            if (identity.get("name") != SEEDED_NAMES[scenario]
                    or identity.get("authored_self_description", identity.get("description")) != SEEDED_DESCRIPTION):
                raise RuntimeError("The recorded resident identity drifted from the matched fixture.")
            count += 1
    if not count:
        raise RuntimeError("The trial captured no model requests.")
    return {"chat_requests_verified": count, "request_options": expected, "think": False,
            "seeded_resident_name": SEEDED_NAMES[scenario], "seeded_self_description": SEEDED_DESCRIPTION}


def require_arm_window(gpu, arm_seconds):
    from tools.mimir_gpu import now

    if now() + timedelta(seconds=arm_seconds + 900) > gpu.end:
        raise RuntimeError("The short GPU window lacks an arm and 15-minute restoration margin.")


def setup_fixture(path, scenario):
    from yggdrasil.actions import Actions
    from yggdrasil.knowledge import LocalArchive
    from yggdrasil.store import Store

    seed = 400 + DIAGNOSTIC_SCENARIOS.index(scenario)
    with closing(Store(path, terrain_seed=seed)) as store, store.transaction() as db:
        state = store.state(db)
        state["config"].update(model=MODEL, interval=11, context=4096, tokens=640, timeout=180, retries=1,
                               paused=True, welcome_letter=False)
        from yggdrasil.welcome import startup_parameters
        db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1",
                   (json.dumps(startup_parameters(False)),))
        profile_options = os.environ.get("YGG_MIMIR_INFERENCE_OPTIONS")
        if profile_options:
            state["config"].update(json.loads(profile_options))
        state["place"] = "home" if scenario in {"projects", "intentions_v2"} else "library"
        store.save(db, state)
        actions = Actions(store, LocalArchive(store))
        sequence = 0

        def apply(choice, **data):
            nonlocal sequence
            sequence += 1
            return actions.execute(db, state, {"choice": choice, **data}, f"fixture-{sequence}", {})

        apply("awaken", title=SEEDED_NAMES[scenario], body=SEEDED_DESCRIPTION)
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
            if scenario == "intentions_v2":
                apply("intent_start", title="Bench measurements", body="I may revise the draft when I choose.",
                      link=f"artifact:draft-{draft.event}")
        store.save(db, state)


def trial(path, seconds, ollama_port, output, cpu_threads):
    from tests.test_internet_archive import FixtureReader
    from tools.local_api import local_request
    from yggdrasil.inference import Ollama
    from yggdrasil.knowledge import LocalArchive
    from yggdrasil.research import Research
    from yggdrasil.simulation import Simulation
    from yggdrasil.store import Store

    production = json.loads(os.environ.get("YGG_MIMIR_GPU_OWNER", "null"))

    class MeasuredOllama(Ollama):
        def request(self, path, payload=None, timeout=3, inference=False):
            if path != "/api/chat":
                return super().request(path, payload, timeout, inference)
            # Fixture inputs are synthetic. Do not serialize provider configuration,
            # OS data, HTTP headers, or any reasoning channel.
            record = {"input": payload}
            try:
                if production:
                    owner = local_request(production["origin"], "/api/state", mode="admin")["status"]
                    if not owner["paused"] or owner["busy"] or owner["stopping"]:
                        raise RuntimeError("Production resumed. Do not submit another GPU request.")
                    if Ollama(production["ollama_port"]).request("/api/ps", timeout=3)["models"]:
                        raise RuntimeError("Production GPU residency returned. Do not submit another GPU request.")
                reply = super().request(path, payload, timeout, inference)
                if isinstance(reply, dict):
                    record["output"] = wire_response(reply, payload.get("format", {}))
                return reply
            except Exception as error:
                record["failure"] = type(error).__name__
                raise
            finally:
                wire.write(json.dumps(record, ensure_ascii=True, separators=(",", ":")) + "\n")
                wire.flush()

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

    class MatchedArchive(FixtureReader):
        def book(self, key, model):
            return super().book(key, model) | {"sections": [
                "A glass prism separates colors into a broad band.",
                "An angled mirror redirects light toward another room.",
                "A drawing can record the light as it moves across the wall.",
            ]}

    with ((output / "context.jsonl").open("x", encoding="utf-8") as observations,
          (output / "provider-wire.jsonl").open("x", encoding="utf-8") as wire):
        with closing(Store(path, create=False)) as db:
            before = db.db.execute("SELECT COALESCE(max(id),0) FROM events").fetchone()[0]
            provider = MeasuredOllama(ollama_port, cpu_threads=cpu_threads)
            sim = Simulation(db, provider, LocalArchive(),
                             research_factory=lambda store, settings: Research(
                                 store, settings, client_factory=MatchedArchive))
            try:
                sim.admin("archive-access", {"enabled": True})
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


def peek(path):
    from tests.support import MockProvider
    from yggdrasil.actions import offer
    from yggdrasil.knowledge import LocalArchive
    from yggdrasil.simulation import Simulation
    from yggdrasil.store import Store

    with closing(Store(path, create=False)) as store:
        provider = MockProvider()
        archive = LocalArchive()
        sim = Simulation(store, provider, archive, held=True)
        try:
            with store.transaction() as db:
                state = sim.world(db)
                choices = offer(state, db, store, archive, sim.habitat, sim.presence, sim.research)
                view = json.loads(sim.observation(db, state, choices))
                journal = sum(db.execute("SELECT kind FROM events WHERE id=?", (item["event_id"],)).fetchone()[0]
                              == "reflect" for item in view["recalled_memory"])
                print(json.dumps({"journal_excerpts": journal, "recall_slots_used": len(view["recalled_memory"]),
                                  "offered_actions": sorted(view["choices"]),
                                  "recorded_outcomes": len(view.get("recent_outcomes", ())),
                                  "model_calls": len(provider.calls)}))
        finally:
            sim.stop()


def run(args):
    from tools.preserve import capture
    from tools.mimir_gpu import GPUWindow

    root = args.output.resolve()
    cases = (DIAGNOSTIC_SCENARIOS if args.short_diagnostic else SCENARIOS[:1] if args.smoke else SCENARIOS)
    reference = FAILED_CANDIDATE if args.short_diagnostic else BASELINE
    gpu = (GPUWindow(args.gpu_profile, args.gpu_window, 2 * len(cases) * args.seconds)
           if args.gpu_window else None)
    root.mkdir(parents=True, exist_ok=False)
    candidate = Path(__file__).resolve().parent.parent
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=candidate, text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=candidate, text=True).strip())
    if dirty and not args.fixtures_only:
        raise RuntimeError("Commit the qualification candidate before running model trials.")
    for name, ref in (("baseline", reference), ("candidate", revision)):
        bundle = root / f"{name}.tar"
        subprocess.run(["git", "archive", "--format=tar", "-o", str(bundle), ref, "yggdrasil", "web",
                        "tests", "tools"], cwd=candidate, timeout=30, check=True)
        with tarfile.open(bundle) as archive:
            archive.extractall(root / f"{name}-runtime", filter="data")
    baseline = root / "baseline-runtime"
    staged_candidate = root / "candidate-runtime"
    runner = root / "matched-runner.py"
    shutil.copy2(Path(__file__), runner)
    env = os.environ | {"YGG_MIMIR_HARNESS": str(runner), "PYTHONDONTWRITEBYTECODE": "1"}
    if gpu:
        env["YGG_MIMIR_INFERENCE_OPTIONS"] = json.dumps(gpu.profile.get("trial_options", gpu.profile["options"]))
        env["YGG_MIMIR_GPU_OWNER"] = json.dumps({"origin": gpu.origin, "ollama_port": gpu.profile["ollama_port"]})
        shutil.copy2(args.gpu_profile, root / "approved-production-profile.json")
        shutil.copy2(args.gpu_window, root / "authorized-window.json")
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
        report = {"baseline": reference, "candidate": revision, "fixtures": {}}
        for scenario in cases:
            report["fixtures"][scenario] = outcomes = {}
            for arm, working in (("baseline", baseline), ("candidate", staged_candidate)):
                initial = root / scenario / arm / "world.sqlite3"
                inspection = initial.with_name("prompt-inspection.sqlite3")
                shutil.copy2(initial, inspection)
                output = subprocess.check_output([sys.executable, "-c", WORKER, "--peek", str(inspection)],
                                                 cwd=working, env=env, text=True, timeout=30)
                outcomes[arm] = json.loads(output)
            lost = set(outcomes["baseline"]["offered_actions"]) - set(outcomes["candidate"]["offered_actions"])
            if lost:
                raise RuntimeError(f"The corrected {scenario} fixture lost existing choices: {sorted(lost)}")
        (root / "paired-prompt-audit.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        preserve_hashes(root)
        print("Matched fixture copies and offered actions verified.")
        return
    try:
        run_pairs(root, staged_candidate, baseline, cases, env, args, revision, dirty, gpu, reference)
    finally:
        preserve_hashes(root)


def run_pairs(root, candidate, baseline, cases, env, args, revision, dirty, gpu=None, reference=BASELINE):
    from tools.mimir_baseline import measure
    from tools.mimir_gpu import tag_digest
    from tools.qualify_cpu_ollama import CPU_THREADS, QualificationJob, isolated_ollama, observational_sample
    from tools.release_switch_qualify import port
    from tools.smoke import request

    model = gpu.profile.get("trial_options", gpu.profile["options"])["model"] if gpu else MODEL
    owner = gpu.check_production(require_idle=False) if gpu else request(8765, "/api/ready")
    if not owner["ready"] or owner["model"] != model:
        raise RuntimeError("The expected production backend is unavailable.")
    provider_port = port()
    report = {"baseline": reference, "candidate": revision, "candidate_dirty": dirty, "smoke": args.smoke,
              "diagnostic_only": args.short_diagnostic,
              "hardware": "isolated production-matched GPU" if gpu else "isolated CPU", "model": model, "pairs": {},
              "network": "matched local Archive replies; no outbound traffic from trial worlds"}
    with QualificationJob(**({"cpu_limit_percent": None} if gpu else {})) as job:
        if job.available_memory_gib() < 52:
            raise RuntimeError("The host does not meet the qualification free-memory floor.")
        if gpu:
            gpu.wait_idle()
        with isolated_ollama(job, root, provider_port, cpu_only=not gpu, model=model) as (provider, _, version):
            report["ollama"] = version
            if gpu and (version != gpu.profile["ollama_version"]
                        or tag_digest(provider, model) != gpu.profile["tag_digest"]):
                raise RuntimeError("The isolated GPU runner does not match the production provider and model tag.")
            for index, scenario in enumerate(cases):
                report["pairs"][scenario] = {}
                order = ("candidate", "baseline") if index % 2 else ("baseline", "candidate")
                for arm in order:
                    if gpu and args.short_diagnostic:
                        require_arm_window(gpu, args.seconds)
                    out = root / scenario / arm
                    world = out / "world.sqlite3"
                    working = baseline if arm == "baseline" else candidate
                    provider_before = (tag_digest(provider, model), provider.request("/api/version", timeout=3)["version"])
                    if gpu and provider_before != (gpu.profile["tag_digest"], gpu.profile["ollama_version"]):
                        raise RuntimeError("The model digest or Ollama version changed before an arm.")
                    argv = [sys.executable, "-u", "-c", WORKER, "--trial", str(world), str(args.seconds),
                            str(provider_port), str(out), "default" if gpu else str(CPU_THREADS)]
                    gpu_samples = 0
                    with (out / "worker.log").open("wb") as log:
                        process = job.launch(argv, log, env=env, cwd=working)
                        deadline = monotonic() + args.seconds + 60
                        while process.poll() is None:
                            if gpu and args.short_diagnostic:
                                require_arm_window(gpu, 0)
                            if gpu:
                                monitored = job.available_memory_gib() >= 24
                                gpu_samples += gpu.sample(provider)
                            else:
                                monitored = observational_sample(job, provider, owner["pid"])["genesis_ready_on_original_process"]
                            if not monitored or monotonic() > deadline:
                                raise RuntimeError("The bounded trial lost its production safety condition.")
                            sleep(2 if gpu else 10)
                    if process.returncode:
                        raise RuntimeError(f"The {scenario} {arm} trial failed. Review its worker log.")
                    provider_after = (tag_digest(provider, model), provider.request("/api/version", timeout=3)["version"])
                    if provider_after != provider_before:
                        raise RuntimeError("The model digest or Ollama version changed during an arm.")
                    bounds = json.loads((out / "window.json").read_text())
                    context = [json.loads(line) for line in (out / "context.jsonl").read_text().splitlines()]
                    prompt_sizes = [sum(row["section_bytes"].values()) for row in context]
                    actual = measure(world, bounds["after_event"])
                    if args.short_diagnostic and actual["actions"] < 20:
                        raise RuntimeError("The short diagnostic arm did not complete 20 accepted decisions.")
                    wire = audit_wire(out / "provider-wire.jsonl", scenario, model,
                                      gpu.profile.get("trial_options", gpu.profile["options"]) if gpu else {
                        "context": 4096, "tokens": 640}, allow_cpu_threads=not gpu)
                    report["pairs"][scenario][arm] = bounds | actual | wire | {
                        "measured_attempts": len(context),
                        "model_digest_before_and_after": provider_before[0],
                        "ollama_version_before_and_after": provider_before[1],
                        "prompts_with_three_or_more_journal_excerpts": sum(row["memory"].get("journal", 0) >= 3
                                                                         for row in context),
                        "median_context_section_bytes": median(prompt_sizes) if prompt_sizes else 0,
                    }
                    if gpu:
                        report["pairs"][scenario][arm]["matched_gpu_samples"] = gpu_samples
                    (root / "comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    expected = DIAGNOSTIC_SCENARIOS if args.short_diagnostic else SCENARIOS
    minimum = 20 if args.short_diagnostic else 30
    report["sample_size_gate"] = (not args.smoke and len(report["pairs"]) == len(expected)
                                  and all(len(pair) == 2 and all(arm["actions"] >= minimum
                                               and (not gpu or arm["matched_gpu_samples"] > 0) for arm in pair.values())
                                          for pair in report["pairs"].values()))
    (root / "comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--peek":
        peek(Path(sys.argv[2]))
        return
    if len(sys.argv) > 1 and sys.argv[1] == "--fixture":
        setup_fixture(Path(sys.argv[3]), sys.argv[2])
        return
    if len(sys.argv) > 1 and sys.argv[1] == "--trial":
        trial(Path(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), Path(sys.argv[5]),
              None if sys.argv[6] == "default" else int(sys.argv[6]))
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--smoke", action="store_true", help="Run one short pair, without claiming full qualification.")
    parser.add_argument("--short-diagnostic", action="store_true",
                        help="Eight 10-minute failed-versus-revised candidate arms; not production qualification.")
    parser.add_argument("--fixtures-only", action="store_true")
    parser.add_argument("--gpu-profile", type=Path, help="Private captured production model and context profile.")
    parser.add_argument("--gpu-window", type=Path, help="Explicit owner-approved UTC window bound to the profile.")
    parser.add_argument("--seconds", type=int, help="Use a shorter interval for smoke only.")
    args = parser.parse_args()
    if args.smoke and args.short_diagnostic:
        parser.error("Choose either smoke or the short diagnostic gate.")
    if args.seconds is not None and not ((args.smoke and 60 <= args.seconds <= 240)
                                         or (args.short_diagnostic and args.seconds == 600)):
        parser.error("A smoke arm may run for 60–240 seconds. Full arms are fixed at 45 minutes.")
    if bool(args.gpu_profile) != bool(args.gpu_window) or (args.fixtures_only and args.gpu_window):
        parser.error("GPU trials require a verified production profile and an authorized GPU window.")
    args.seconds = args.seconds or (600 if args.short_diagnostic else 150 if args.smoke else 2700)
    run(args)


if __name__ == "__main__":
    main()
