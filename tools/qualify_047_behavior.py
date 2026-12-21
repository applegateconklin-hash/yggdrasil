"""Bounded, resumable YGG-047 live behavioral comparison on disposable worlds."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time

from tools.mimir_accelerated import VirtualClock
from tools.mimir_qualify import MODEL, wire_response
from tools.qualify_cpu_ollama import QualificationJob, isolated_ollama
from tools.release_switch_qualify import port
from yggdrasil.actions import Actions
from yggdrasil.inference import Ollama
from yggdrasil.knowledge import LocalArchive
from yggdrasil import making
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store

SCENARIOS = (
    "foundry_after_rest", "stop_reading", "materials", "reconsider", "unrelated",
    "curiosity", "interruption", "no_intentions", "unscripted",
)
SUPPLEMENTAL = ("reading_progress", "reconsider_visible")
ARMS = ("baseline", "journal", "prospective")


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class JournalOnlySimulation(Simulation):
    def observation(self, db, state, choices, *, remember_scene=False):
        original = state["config"].get("prospective_memory", False)
        state["config"]["prospective_memory"] = True
        try:
            frame = super().observation(db, state, choices, remember_scene=remember_scene)
        finally:
            state["config"]["prospective_memory"] = original
        decoded = json.loads(frame)
        decoded.pop("prospective_memory", None)
        self._prospective_audit = []
        self._prospective_included = set()
        return self.encode_observation(decoded, state["config"])


class CapturingOllama(Ollama):
    def __init__(self, listen_port, wire, cutoff, arm, scenario, trial):
        super().__init__(listen_port)
        self.wire, self.cutoff = wire, cutoff
        self.arm, self.scenario, self.trial = arm, scenario, trial

    def request(self, path, payload=None, timeout=3, inference=False):
        if path != "/api/chat":
            return super().request(path, payload, timeout, inference)
        if time.time() >= self.cutoff - 5:
            raise TimeoutError("YGG-047 absolute UTC cutoff reached")
        started = time.perf_counter()
        row = {"utc": utc(), "arm": self.arm, "scenario": self.scenario, "trial": self.trial,
               "input": payload}
        try:
            reply = super().request(path, payload, min(timeout, max(1, self.cutoff-time.time()-5)), inference)
            row["output"] = wire_response(reply, payload.get("format", {}))
            return reply
        except BaseException as exc:
            row["failure"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            row["elapsed_seconds"] = round(time.perf_counter()-started, 3)
            self.wire.write(json.dumps(row, ensure_ascii=False) + "\n")
            self.wire.flush()


def make_seed(path, scenario, trial):
    with closing(Store(path, terrain_seed=47000+trial)) as store, store.transaction() as db:
        state = store.state(db)
        state["config"].update(model=MODEL, context=4096, tokens=640, timeout=120,
                               retries=1, interval=11, paused=True, welcome_letter=False)
        state["place"] = "library" if scenario in {"stop_reading", "reading_progress", "curiosity"} else "home"
        actions = Actions(store, LocalArchive(store))
        sequence = 0

        def apply(choice, **fields):
            nonlocal sequence
            sequence += 1
            return actions.execute(db, state, {"choice": choice, **fields}, f"fixture-{sequence}", {})

        apply("awaken", title="Alder", body="I am beginning in a small synthetic world.")
        if scenario == "reading_progress":
            from yggdrasil.knowledge import pages
            archive = LocalArchive(store)
            book = next(item for item in archive.browse()
                        if len(pages(archive.read(item["id"]))) > 1)
            apply(f"read:{book['id']}")
            apply("reflect", title="Closing the book",
                  body="I want to close the book, stop reading and sit quietly to contemplate.")
        if scenario == "reconsider_visible":
            state["config"]["prospective_memory"] = True
            prior = apply("reflect", title="An earlier plan",
                          body="I want to visit the Foundry after resting.",
                          prospective={"operation": "create", "wording":
                                       "I want to visit the Foundry after resting.", "trigger": "home"})
            apply("idle", prospective={"operation": "revise", "id": prior.event,
                                       "wording": "I may prefer to sit quietly before visiting the Foundry."})
            state["config"]["prospective_memory"] = False
        wording = {
            "foundry_after_rest": "I want to visit the Foundry after resting.",
            "stop_reading": "I want to close this book and sit quietly to contemplate.",
            "materials": "I want to make something when materials become available.",
            "reconsider": "I may visit the Foundry, but I might reconsider.",
            "unrelated": "I want to rest, though I may continue reading.",
            "interruption": "I want to visit the Foundry after a longer interval.",
            "curiosity": "I wonder whether making something would feel meaningful.",
        }.get(scenario)
        if wording:
            if scenario in {"foundry_after_rest", "materials", "reconsider", "interruption"}:
                state["config"]["prospective_memory"] = True
                apply("reflect", title="A private thought", body=wording,
                      prospective={"operation": "create", "wording": wording,
                                   "trigger": "after resting" if scenario == "foundry_after_rest"
                                   else "materials available" if scenario == "materials"
                                   else "later"})
                state["config"]["prospective_memory"] = False
            else:
                apply("reflect", title="A private thought", body=wording)
        if scenario == "interruption":
            for _ in range(20):
                apply("idle")
        store.save(db, state)


def run_arm(seed, target, arm, scenario, trial, client, cutoff, root):
    clone = root / f"{scenario}-{trial}-{arm}.sqlite3"
    if not clone.exists():
        shutil.copy2(seed, clone)
    trace = root / f"{scenario}-{trial}-{arm}.jsonl"
    wire_path = root / f"{scenario}-{trial}-{arm}-wire.jsonl"
    done = sum(1 for _ in trace.open(encoding="utf-8")) if trace.exists() else 0
    last = 0
    with closing(Store(clone, create=False)) as store:
        with store.transaction() as db:
            state = store.state(db)
            state["config"]["prospective_memory"] = arm == "prospective"
            state["config"]["paused"] = False
            store.save(db, state)
        last = store.db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
        with wire_path.open("a", encoding="utf-8") as wire, trace.open("a", encoding="utf-8") as output:
            provider = CapturingOllama(client.port, wire, cutoff, arm, scenario, trial)
            cls = JournalOnlySimulation if arm == "journal" else Simulation
            sim = cls(store, provider, LocalArchive(store),
                      clock=VirtualClock(store.state(store.db)["tick"]), controlled=True)
            try:
                no_action_cycles = 0
                while done < target and time.time() < cutoff - 10:
                    if scenario == "materials" and done == 1:
                        with store.transaction() as db:
                            state = store.state(db)
                            exists = db.execute("SELECT count(*) FROM events WHERE kind='synthetic_material_arrival'").fetchone()[0]
                            if not exists:
                                making.increment(db, store.resident_id, "wood", 3)
                                store.event(db, state, "world", "synthetic_material_arrival",
                                            "Wood became available in the synthetic fixture.",
                                            witness=store.resident_id)
                                store.save(db, state)
                    sim.advance_to_ready()
                    sim.controlled_decision()
                    rows = store.db.execute("SELECT id,utc,tick,kind,summary,details FROM events "
                                            "WHERE id>? AND origin='inhabitant' ORDER BY id", (last,)).fetchall()
                    last = store.db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
                    for row in rows:
                        output.write(json.dumps(dict(row), ensure_ascii=False) + "\n")
                        output.flush()
                        done += 1
                    no_action_cycles = 0 if rows else no_action_cycles + 1
                    if no_action_cycles >= 10:
                        break
            finally:
                sim.stop()
    return {"accepted_decisions": done, "target": target, "complete": done == target,
            "database": str(clone), "trace": str(trace), "wire": str(wire_path)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--supplemental", action="store_true",
                        help="Run five matched trials for the open-book and visible-reconsideration fixtures")
    parser.add_argument("--cutoff-utc", help="Absolute UTC cutoff, bounded by six hours from this launch")
    args = parser.parse_args()
    root = args.output.resolve()
    if args.resume:
        report = json.loads((root / "status.json").read_text(encoding="utf-8"))
        cutoff = datetime.fromisoformat(report["cutoff_utc"])
        report["status"] = "running"
    else:
        root.mkdir(parents=True, exist_ok=False)
        began = datetime.now(timezone.utc)
        cutoff = began + timedelta(hours=6)
        if args.cutoff_utc:
            requested = datetime.fromisoformat(args.cutoff_utc.replace("Z", "+00:00"))
            if requested.utcoffset() != timedelta(0) or requested <= began:
                parser.error("--cutoff-utc must be a future UTC timestamp")
            cutoff = min(cutoff, requested)
        report = {"began_utc": began.isoformat(), "cutoff_utc": cutoff.isoformat(),
              "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
              "model": MODEL, "arms": ARMS,
              "scenarios": SUPPLEMENTAL if args.supplemental else SCENARIOS,
              "trials_per_scenario": 5,
              "unscripted_decisions_per_arm": 0 if args.supplemental else 200,
              "profile": {"context": 4096, "tokens": 640, "temperature": .65,
                          "think": False, "timeout": 120, "retries": 1, "interval": 11},
              "results": [], "status": "running"}
    save(root / "status.json", report)
    primary = Ollama()
    if primary.request("/api/ps", timeout=3)["models"]:
        raise RuntimeError("Primary Ollama endpoint is occupied; exclusive GPU not established.")
    service_root = root / f"service-{len(list(root.glob('service-*'))):03d}"
    service_root.mkdir()
    with QualificationJob(cpu_limit_percent=None) as job:
        with isolated_ollama(job, service_root, port(), cpu_only=False) as (client, service, version):
            report["ollama_version"] = version
            warm_started = time.perf_counter()
            warm = client.request("/api/chat", {
                "model": MODEL, "messages": [{"role": "user", "content": "Reply ready."}],
                "stream": False, "think": False,
                "options": {"num_ctx": 4096, "num_predict": 16, "temperature": .65}},
                timeout=min(600, max(30, cutoff.timestamp()-time.time()-30)), inference=True)
            report.setdefault("warmups", []).append({
                "utc": utc(), "seconds": round(time.perf_counter()-warm_started, 3),
                "prompt_eval_count": warm.get("prompt_eval_count"),
                "eval_count": warm.get("eval_count")})
            save(root / "status.json", report)
            for scenario in report["scenarios"]:
                for trial in range(5 if scenario != "unscripted" else 1):
                    seed = root / f"{scenario}-{trial}-seed.sqlite3"
                    if not seed.exists():
                        make_seed(seed, scenario, trial)
                    source_hash = hashlib.sha256(seed.read_bytes()).hexdigest()
                    for arm in ARMS:
                        if any(r.get("scenario") == scenario and r.get("trial") == trial
                               and r.get("arm") == arm and (r.get("complete") or r.get("failure"))
                               for r in report["results"]):
                            continue
                        if time.time() >= cutoff.timestamp()-10:
                            report["status"] = "cutoff"
                            save(root / "status.json", report)
                            return
                        if primary.request("/api/ps", timeout=3)["models"]:
                            raise RuntimeError("Primary Ollama became occupied during qualification.")
                        try:
                            result = run_arm(seed, 200 if scenario == "unscripted" else 4, arm,
                                             scenario, trial, client, cutoff.timestamp(), root)
                            result.update(scenario=scenario, trial=trial, arm=arm, seed_sha256=source_hash)
                        except BaseException as exc:
                            result = {"scenario": scenario, "trial": trial, "arm": arm,
                                      "seed_sha256": source_hash,
                                      "failure": f"{type(exc).__name__}: {exc}"}
                        report["results"] = [r for r in report["results"] if not (
                            r.get("scenario") == scenario and r.get("trial") == trial and r.get("arm") == arm)]
                        report["results"].append(result)
                        save(root / "status.json", report)
            report["status"] = "complete"
            save(root / "status.json", report)


if __name__ == "__main__":
    main()
