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
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def request(port, path, body=None):
    origin = f"http://127.0.0.1:{port}"
    payload = json.dumps(body).encode() if body is not None else None
    with urlopen(Request(origin + path, payload, {"Origin": origin, "Content-Type": "application/json"}),
                 timeout=8) as response:
        return json.load(response)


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
            return request(port, "/api/state")
        except (URLError, TimeoutError):
            time.sleep(0.25)
    raise RuntimeError("Backend readiness timeout.")


def start_server(port, world, output, ollama_port=11434):
    return subprocess.Popen([sys.executable, "-m", "yggdrasil", "--port", str(port),
                             "--data", str(world), "--ollama-port", str(ollama_port)],
                            stdout=output, stderr=subprocess.STDOUT, cwd=ROOT,
                            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                            | getattr(subprocess, "CREATE_NO_WINDOW", 0))


def stop_server(port, process):
    if process.poll() is None:
        request(port, "/api/admin/shutdown", {})
    process.wait(timeout=15)
    if process.returncode:
        raise RuntimeError(f"Backend exited with code {process.returncode}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=1800)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    revision = command(["git", "rev-parse", "HEAD"])
    dirty = bool(command(["git", "status", "--porcelain"]))
    world = (args.output / "world.sqlite3").resolve()
    with (args.output / "server.log").open("w", encoding="utf-8") as server_log, (
            args.output / "samples.jsonl").open("w", encoding="utf-8") as samples:
        process = start_server(args.port, world, server_log)
        try:
            initial = wait_for_server(args.port, process)
            start = time.monotonic()
            while True:
                elapsed = time.monotonic() - start
                state = request(args.port, "/api/state")
                sample = {"elapsed_seconds": round(elapsed, 2), "phase": state["status"]["phase"],
                          "activity": state["activity"]["label"], "place": state["place"],
                          "visitor_present": state["visitor"]["active"],
                          "event_head": state["events"][0]["id"], "model": state["config"]["model"],
                          "gpu": command(["nvidia-smi",
                              "--query-gpu=name,memory.total,memory.used,utilization.gpu,temperature.gpu",
                              "--format=csv,noheader,nounits"]),
                          "ollama_ps": command(["ollama", "ps"])}
                print(json.dumps(sample), file=samples, flush=True)
                print(f'{elapsed:7.1f}s {sample["phase"]:<12} {sample["activity"]}', flush=True)
                if elapsed >= args.seconds:
                    break
                time.sleep(min(30, args.seconds - elapsed))
            runtime = time.monotonic() - start
        finally:
            stop_server(args.port, process)
    with closing(sqlite3.connect(world)) as db:
        db.row_factory = sqlite3.Row
        events = [dict(row) | {"details": json.loads(row["details"])}
                  for row in db.execute("SELECT * FROM events ORDER BY id")]
        state = json.loads(db.execute("SELECT state FROM world").fetchone()[0])
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    counts = collections.Counter(event["kind"] for event in events if event["origin"] == "inhabitant")
    failures = collections.Counter(event["kind"] for event in events
                                   if event["kind"] in ("rejected", "malformed", "inference_error", "internal_error"))
    summary = {"source_commit": revision, "working_tree_dirty_at_start": dirty, "runtime_seconds": round(runtime, 2),
               "host": os.name, "model": initial["config"]["model"], "name": (state["identity"] or {}).get("name"),
               "decision_counts": dict(counts), "completed_decisions": sum(counts.values()),
               "failure_counts": dict(failures), "world_ended_at": state["place"], "integrity": integrity,
               "last_event": events[-1]["kind"]}
    (args.output / "events.json").write_text(json.dumps(events, indent=2, ensure_ascii=False), encoding="utf-8")
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
