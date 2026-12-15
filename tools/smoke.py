"""Run an unattended real-model smoke on an isolated Windows world."""

import argparse
import collections
import json
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from urllib.error import URLError
from .local_api import local_request
from yggdrasil.inference import InferenceError, Ollama
from yggdrasil.simulation import RANGES
from yggdrasil.store import DEFAULTS, Store

ROOT = Path(__file__).resolve().parents[1]


def request(port, path, body=None, *, mode=None):
    return local_request(f"http://127.0.0.1:{port}", path, body, mode=mode)


def command(args):
    try:
        process = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=True, timeout=8,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return process.stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return f"{type(exc).__name__}: {exc}"


def wait_for_server(port, process):
    for _ in range(80):
        if process.poll() is not None:
            raise RuntimeError(f"Backend exited during launch with code {process.returncode}.")
        try:
            ready = request(port, "/api/ready")
            if ready.get("pid") != process.pid:
                raise RuntimeError("The qualification port belongs to another process.")
            if ready.get("application") == "YGGDRASIL" and ready.get("ready"):
                return request(port, "/api/state")
        except (URLError, TimeoutError):
            time.sleep(0.25)
    raise RuntimeError("Backend readiness timeout.")


def start_server(port, world, output, ollama_port=11434, *, cpu_threads=None):
    # Use the same base interpreter as the desktop launcher. The Windows
    # venv executable redirects to a child, whose PID the API would report.
    python = sys._base_executable if os.name == "nt" else sys.executable
    argv = [python, "-m", "yggdrasil", "--port", str(port),
            "--data", str(world), "--require-existing", "--ollama-port", str(ollama_port)]
    if cpu_threads is not None:
        argv.extend(["--ollama-cpu-threads", str(cpu_threads)])
    return subprocess.Popen(argv,
                            stdout=output, stderr=subprocess.STDOUT, cwd=ROOT,
                            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                            | getattr(subprocess, "CREATE_NO_WINDOW", 0))


def stop_server(port, process):
    if process.poll() is None:
        try:
            ready = request(port, "/api/ready")
        except (URLError, TimeoutError):
            ready = {}
        if ready.get("pid") == process.pid:
            request(port, "/api/admin/shutdown", {})
    try:
        process.wait(timeout=15)
    except subprocess.TimeoutExpired as exc:
        process.terminate()
        process.wait(timeout=5)
        raise RuntimeError("The disposable backend did not shut down gracefully and was terminated.") from exc
    if process.returncode:
        raise RuntimeError(f"Backend exited with code {process.returncode}.")


def monitor(port, process, initial, seconds, world, samples, ollama_port):
    start = time.monotonic()
    runtime = initial["world_runtime"]
    count = 0
    worst_gap = 0
    previous = 0
    provider = Ollama(ollama_port)
    while True:
        sampled = time.monotonic()
        elapsed = sampled - start
        before_read = time.monotonic()
        state = request(port, "/api/state")
        state_ms = (time.monotonic() - before_read) * 1000
        if process.poll() is not None or state["world_runtime"] != runtime:
            raise RuntimeError("The original qualification scheduler stopped or was replaced.")
        if state["status"]["paused"] or state["visitor"]["active"] or state["config"]["model"] != initial["config"]["model"]:
            raise RuntimeError("The unattended world was paused, visited, or switched to another model.")
        wal = world.with_suffix(".sqlite3-wal")
        try:
            wal_bytes = wal.stat().st_size
        except FileNotFoundError:
            wal_bytes = 0
        try:
            local_models = provider.request("/api/ps", timeout=2)
        except InferenceError as exc:
            local_models = {"unavailable": str(exc)}
        sample = {"elapsed_seconds": round(elapsed, 3), "phase": state["status"]["phase"], "tick": state["tick"],
                  "activity": state["activity"]["label"], "place": state["place"],
                  "event_head": state["events"][0]["id"], "model": state["config"]["model"],
                  "state_read_ms": round(state_ms, 2),
                  "state_compact_bytes": len(json.dumps(state, separators=(",", ":"), ensure_ascii=False).encode()),
                  "animal_transitions": state["ecology"]["transitions"],
                  "updates_in_ecology_window": state["ecology"]["recent_updates"],
                  "peak_ecology_update_ms": state["ecology"]["peak_update_ms"],
                  "gpu": command(["nvidia-smi",
                      "--query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu",
                      "--format=csv,noheader,nounits"]),
                  "ollama_ps": local_models, "database_bytes": world.stat().st_size,
                  "wal_bytes": wal_bytes, "backend_process": None}
        if os.name == "nt":
            sample["backend_process"] = command(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                f"Get-Process -Id {process.pid} | Select-Object CPU,WorkingSet64 | ConvertTo-Json -Compress"])
        print(json.dumps(sample), file=samples, flush=True)
        print(f'{elapsed:7.1f}s {sample["phase"]:<12} {sample["activity"]}', flush=True)
        count += 1
        worst_gap = max(worst_gap, elapsed - previous)
        previous = elapsed
        if elapsed >= seconds:
            return {"runtime_seconds": round(elapsed, 3), "sample_count": count,
                    "largest_sample_gap_seconds": round(worst_gap, 3),
                    "animal_transitions": state["ecology"]["transitions"] - initial["ecology"]["transitions"]}
        deadline = min(start + seconds, sampled + 30)
        time.sleep(max(0, deadline - time.monotonic()))


def saved_results(world):
    with closing(sqlite3.connect(world.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        events = [dict(row) | {"details": json.loads(row["details"])}
                  for row in db.execute("SELECT * FROM events ORDER BY id")]
        state = json.loads(db.execute("SELECT state FROM world").fetchone()[0])
        counts = {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                  for table in ("decisions", "visits", "messages", "mail", "foundry_deliveries")}
        return events, state, counts, db.execute("PRAGMA integrity_check").fetchone()[0], len(
            db.execute("PRAGMA foreign_key_check").fetchall())


def restart_check(args, world, first_pid, before, remembered, anchor, log):
    # Hold cognition after the measurement so the restart comparison cannot race a new action.
    with closing(Store(world, create=False)) as store, store.transaction() as db:
        state = store.state(db)
        state["config"]["paused"] = True
        store.save(db, state)
    process = start_server(args.port, world, log, ollama_port=args.ollama_port, cpu_threads=args.cpu_threads)
    try:
        restored = wait_for_server(args.port, process)
        ready = request(args.port, "/api/ready")
        prior = next((event for event in restored["events"] if event["id"] == anchor), None)
        return {"backend_replaced": process.pid != first_pid, "same_world": ready["world_id"] == remembered,
                "identity_and_location": restored["identity"] == before["identity"] and
                                         restored["place"] == before["place"],
                "prior_stop_event_present": bool(prior and prior["kind"] == "stop")}
    finally:
        stop_server(args.port, process)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=1800)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--ollama-port", type=int, default=11434)
    parser.add_argument("--cpu-threads", type=int, help="Force CPU-only generation with this Ollama thread count.")
    parser.add_argument("--decision-timeout", type=int, default=DEFAULTS["timeout"],
                        help="Configure the disposable world's inference timeout in seconds.")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", help="Use an existing local Ollama model in this disposable world.")
    parser.add_argument("--internet-archive", action="store_true", help="Offer optional public reading during the unattended run.")
    args = parser.parse_args()
    if not 1 <= args.seconds <= 14400 or any(not 1 <= port <= 65535 for port in (args.port, args.ollama_port)) \
            or args.port == args.ollama_port:
        parser.error("Select a duration between 1 and 14400 seconds and two distinct valid ports.")
    timeout_min, timeout_max = RANGES["timeout"]
    if not timeout_min <= args.decision_timeout <= timeout_max:
        parser.error(f"Decision timeout must be between {timeout_min} and {timeout_max} seconds.")
    args.output.mkdir(parents=True, exist_ok=False)
    world = (args.output / "world.sqlite3").resolve()
    summary = {"source_commit": command(["git", "rev-parse", "HEAD"]),
               "runtime_trees": command(["git", "rev-parse", "HEAD:yggdrasil", "HEAD:web"]).splitlines(),
               "working_tree_dirty_at_start": bool(command(["git", "status", "--porcelain"])),
               "requested_seconds": args.seconds, "internet_archive_enabled": args.internet_archive,
               "ollama_port": args.ollama_port, "cpu_threads": args.cpu_threads,
               "decision_timeout_seconds": args.decision_timeout, "measurement_completed": False}
    try:
        with closing(Store(world)) as store, store.transaction() as db:
            state = store.state(db)
            state["config"]["paused"] = True
            state["config"]["timeout"] = args.decision_timeout
            store.save(db, state)
            world_id = store.world_id
        with (args.output / "server.log").open("w", encoding="utf-8") as log, (
                args.output / "samples.jsonl").open("w", encoding="utf-8") as samples:
            process = start_server(args.port, world, log, ollama_port=args.ollama_port, cpu_threads=args.cpu_threads)
            try:
                initial = wait_for_server(args.port, process)
                selected = args.model or initial["config"]["model"]
                installed = request(args.port, "/api/models")
                if not installed["reachable"] or selected not in installed["models"]:
                    raise RuntimeError("The requested model is unavailable on the selected local Ollama endpoint.")
                if args.model:
                    request(args.port, "/api/admin/configure", {"model": selected})
                if args.internet_archive:
                    request(args.port, "/api/admin/archive-access", {"enabled": True})
                request(args.port, "/api/admin/resume", {})
                summary["model"] = selected
                initial = request(args.port, "/api/state")
                summary.update(monitor(args.port, process, initial, args.seconds, world, samples, args.ollama_port))
            finally:
                stop_server(args.port, process)
            events, state, counts, integrity, foreign_keys = saved_results(world)
            (args.output / "events.json").write_text(json.dumps(events, indent=2, ensure_ascii=False), encoding="utf-8")
            decisions = [event for event in events if event["origin"] == "inhabitant"]
            activity = collections.Counter(event["kind"] for event in decisions)
            failures = collections.Counter(event["kind"] for event in events)
            tokens = collections.Counter()
            for event in decisions:
                for metric, value in event["details"].get("metrics", {}).items():
                    if metric in {"prompt_eval_count", "eval_count"} and type(value) is int:
                        tokens[metric] += value
            summary.update({"completed_decisions": len(decisions), "decision_counts": dict(activity),
                            "archive_decisions": {kind: count for kind, count in activity.items() if kind.startswith("ia_")},
                            "archive_results": failures["archive_result"], "archive_failures": failures["archive_unavailable"],
                            "failure_counts": {kind: failures[kind] for kind in (
                                "rejected", "malformed", "inference_error", "internal_error")},
                            "token_counts": {key: tokens.get(key) for key in ("prompt_eval_count", "eval_count")},
                            "durable_counts": counts, "name": (state["identity"] or {}).get("name"),
                            "world_ended_at": state["place"], "integrity": integrity, "foreign_key_errors": foreign_keys,
                            "last_event_id": events[-1]["id"], "last_event": events[-1]["kind"]})
            if integrity != "ok" or foreign_keys or events[-1]["kind"] != "stop":
                raise RuntimeError("Shutdown did not leave a verified world.")
            summary["restart_checks"] = restart_check(args, world, process.pid, state, world_id, events[-1]["id"], log)
            if not all(summary["restart_checks"].values()):
                raise RuntimeError("The restarted world did not preserve the measured run.")
            if not decisions or state["identity"] is None:
                raise RuntimeError("The run did not observe a resident awakening and committing a decision.")
            summary["measurement_completed"] = True
    except (RuntimeError, OSError, AssertionError, subprocess.SubprocessError) as exc:
        summary["error"] = str(exc)
        raise
    finally:
        summary["source_commit_at_finish"] = command(["git", "rev-parse", "HEAD"])
        summary["working_tree_dirty_at_finish"] = bool(command(["git", "status", "--porcelain"]))
        (args.output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
