"""Rehearse Windows release selection on disposable databases and endpoint fixtures."""

import argparse
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from os import environ
from pathlib import Path
import socket
import subprocess
import sys
import tarfile
from threading import Thread
import time
from urllib.error import URLError
from urllib.request import Request, urlopen

from tools.local_api import local_request
from tools.preserve import capture, connect_readonly
from tools.release_switch import inspect_pair, prepare, status, switch
from yggdrasil.server import world_key

PYTHON = Path(sys._base_executable)
HIDDEN = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
TITLE = "A note from the switched world"


class ModelFixture(BaseHTTPRequestHandler):
    calls = 0

    def log_message(self, *_args):
        pass

    def reply(self, data, status=200):
        content = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        if self.path == "/api/tags":
            self.reply({"models": [{"name": "qwen3.8:27b"}]})
        else:
            self.reply({}, 404)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/chat":
            choices = json.loads(payload["messages"][-1]["content"])["choices"]
            type(self).calls += 1
            action = {"choice": "write", "title": TITLE, "body": "Authored after release activation."}
            self.reply({"done": True, "message": {"content": json.dumps(action if "write" in choices else {})}})
        elif self.path == "/api/show":
            self.reply({"model_info": {"fixture": True}, "modelfile": "FROM C:/fixture/blobs/sha256-" + "a" * 64})
        else:
            self.reply({}, 404)


def until(callback, description, seconds=14):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            result = callback()
            if result:
                return result
        except (URLError, TimeoutError):
            pass
        time.sleep(0.15)
    raise RuntimeError("Timed out waiting for " + description)


def port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def archive(revision, directory):
    directory.mkdir()
    output = directory / "runtime.tar"
    available = set(subprocess.run(["git", "ls-tree", "--name-only", revision], check=True,
                                   timeout=30, capture_output=True, text=True).stdout.splitlines())
    paths = [name for name in ("Launch-Yggdrasil.pyw", "yggdrasil", "resident_compute", "web", "tools")
             if name in available]
    if not {"Launch-Yggdrasil.pyw", "yggdrasil", "web"} <= set(paths):
        raise RuntimeError(f"Release {revision} lacks required launcher/application assets.")
    subprocess.run(["git", "archive", "-o", str(output), revision, *paths],
                   check=True, timeout=30)
    with tarfile.open(output) as release:
        release.extractall(directory, filter="data")
    output.unlink()


def legacy_world(runtime, resident):
    script = """
import sys
from pathlib import Path
from yggdrasil.research import initialize
from yggdrasil.store import Store

store = Store(Path(sys.argv[1]))
try:
    with store.transaction() as db:
        initialize(db)
        state = store.state(db)
        state["config"]["paused"] = True
        # Reuse the existing resident identity so events, witnesses, memory
        # ownership, and world metadata retain their foreign-key lineage.
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        resident_id = (db.execute("SELECT id FROM actors WHERE kind='resident'").fetchone()[0]
                       if "actors" in tables else
                       db.execute("SELECT resident_id FROM world_metadata WHERE id=1").fetchone()[0])
        state["identity"] = {"id": resident_id, "name": sys.argv[2], "description": "A synthetic resident.",
                             **{key: [] for key in ("interest", "preference", "goal", "project", "relationship")}}
        # Keep synthetic state and world lineage consistent with the actor row.
        db.execute("UPDATE world_metadata SET resident_id=?,startup_parameters='{}' WHERE id=1",
                   (state["identity"]["id"],))
        event = store.event(db, state, "inhabitant", "reflect", "Synthetic journal entry.")
        store.remember(db, event, "interpretation", "The old garden had a row of pines.")
        db.execute("INSERT INTO artifacts VALUES('journal',?,?,'reflect','From Genesis','First entry','Journal',0)",
                   (event, event))
        db.execute("INSERT INTO ia_books(id,info,updated) VALUES ('fixture','{}',0)")
        db.execute("INSERT INTO ia_notes(event,book,page,title,body) "
                   "VALUES (?,'fixture',0,'Archive note','A durable discovery from Genesis.')", (event,))
        store.save(db, state)
finally:
    store.close()
    print(resident_id)
"""
    world = runtime / "data" / "world.sqlite3"
    result = subprocess.run([str(PYTHON), "-c", script, str(world), resident], cwd=runtime,
                            check=False, timeout=20, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"Could not create synthetic prior-release world: {result.stderr[-3000:]}")
    return world, result.stdout.strip()


def shortcut(link, runtime, world, app_port, ollama_port, world_id=None):
    configuration = link.with_suffix(".json")
    settings = {"world": str(world), "port": app_port, "ollama_port": ollama_port, "start_ollama": False}
    if world_id is not None:
        settings["world_id"] = world_id
    configuration.write_text(json.dumps(settings), encoding="utf-8")
    script = """
$ErrorActionPreference = "Stop"
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:YGG_FIXTURE_LINK)
$link.TargetPath = $env:YGG_FIXTURE_TARGET
$link.WorkingDirectory = $env:YGG_FIXTURE_ROOT
$link.Arguments = $env:YGG_FIXTURE_ARGS
$link.IconLocation = (Join-Path $env:YGG_FIXTURE_ROOT "web/yggdrasil.ico") + ",0"
$link.Save()
"""
    env = environ | {"YGG_FIXTURE_LINK": str(link), "YGG_FIXTURE_ROOT": str(runtime),
                     "YGG_FIXTURE_TARGET": str(PYTHON.with_name("pythonw.exe")),
                     "YGG_FIXTURE_ARGS": subprocess.list2cmdline(
                         [str(runtime / "Launch-Yggdrasil.pyw"), "--config", str(configuration)])}
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                   env=env, creationflags=HIDDEN, check=True, timeout=10)


def request(origin, path, data=None):
    payload = json.dumps(data).encode() if data is not None else None
    headers = {"Origin": origin, "Content-Type": "application/json"}
    with urlopen(Request(origin + path, payload, headers), timeout=2) as response:
        return json.load(response)


@contextmanager
def running(link, resident, log, schema, resident_id=None):
    pair = inspect_pair(link)
    if pair["schema"] != schema:
        raise RuntimeError("Shortcut selected the wrong schema.")
    path = Path(pair["world"])
    command = [str(PYTHON), "-m", "yggdrasil", "--port", str(pair["port"]),
               "--ollama-port", str(pair["ollama_port"]), "--data", str(path)]
    if schema > 1:
        command += ["--require-existing", "--world-id", pair["world_id"]]
    origin = f"http://127.0.0.1:{pair['port']}"
    with log.open("ab") as output:
        server = subprocess.Popen(command, cwd=pair["root"], stdout=output, stderr=subprocess.STDOUT,
                                  creationflags=HIDDEN)
        verified = False
        try:
            ready = until(lambda: request(origin, "/api/ready"), "release readiness")
            if ready["pid"] != server.pid or ready["world"] != world_key(path) or not ready["ready"]:
                raise RuntimeError("The responding backend is not the selected release.")
            if schema > 1 and (ready["world_id"], ready["schema_version"]) != (pair["world_id"], schema):
                raise RuntimeError("The responding backend has the wrong lineage or schema.")
            verified = True
            state = (local_request if schema > 1 else request)(origin, "/api/state")
            live_identity = state.get("identity")
            if (not live_identity or live_identity.get("name") != resident
                    or (resident_id is not None and live_identity.get("id") != resident_id)):
                raise RuntimeError("Backend did not load the existing resident.")
            yield origin
        finally:
            try:
                if verified and server.poll() is None:
                    (local_request if schema > 1 else request)(origin, "/api/admin/shutdown", {})
                    server.wait(timeout=18)
            finally:
                if server.poll() is None:
                    server.terminate()
                    server.wait(timeout=5)
        if server.returncode != 0:
            raise RuntimeError("The selected backend did not shut down cleanly.")


def durable(path):
    with closing(connect_readonly(path)) as db:
        return db.execute("SELECT id,origin,kind FROM events ORDER BY id DESC LIMIT 1").fetchone()


def fixture(root, previous, candidate, ollama_port, resident):
    root.mkdir()
    old, new = root / "genesis runtime", root / "v1 runtime"
    archive(previous, old)
    archive(candidate, new)
    old_world, resident_id = legacy_world(old, resident)
    active, proposed = root / "active.lnk", root / "proposed.lnk"
    app_port = port()
    shortcut(active, old, old_world, app_port, ollama_port)
    log = root / "backends.log"
    previous_schema = inspect_pair(active)["schema"]
    with running(active, resident, log, previous_schema, resident_id):
        pass
    baseline = root / "baseline"
    baseline_manifest = capture(old_world, baseline)
    staged = new / "staged"
    manifest = capture(baseline / "world.sqlite3", staged, operation="upgrade")
    new_world = staged / "world.sqlite3"
    shortcut(proposed, new, new_world, app_port, ollama_port, manifest["world_id"])
    work = root / "journal"
    prepare(active, proposed, work)
    candidate_schema = inspect_pair(proposed)["schema"]
    return (active, work, old_world, new_world, candidate_schema, previous_schema, resident_id,
            baseline_manifest, log)


def interruption(root, previous, candidate, ollama_port):
    resident = "Rowan"
    active, work, old_world, new_world, candidate_schema, previous_schema, resident_id, baseline, log = fixture(
        root, previous, candidate, ollama_port, resident)
    old_pointer = active.read_bytes()
    child = """
import os
from pathlib import Path
import sys
from tools import release_switch as release
atomic = release.atomic_write
def crash(path, data):
    atomic(path, data)
    if path == Path(sys.argv[2]):
        os._exit(71)
release.atomic_write = crash
release.switch(Path(sys.argv[1]), "activate")
"""
    result = subprocess.run([str(PYTHON), "-c", child, str(work), str(active)], timeout=30)
    if (result.returncode != 71 or
            status(work) != {"active": "candidate", "pending": {"from": "previous", "to": "candidate"}}):
        raise RuntimeError("Did not observe the interrupted activation.")
    with running(active, resident, log, candidate_schema, resident_id):
        pass
    started = time.monotonic()
    selected = switch(work, "recover")
    if selected != {"active": "previous", "pending": None} or active.read_bytes() != old_pointer:
        raise RuntimeError("Recovery did not restore the original pointer.")
    if durable(old_world)[0] != baseline["event_high_water"]:
        raise RuntimeError("The original world was modified during activation or reversal.")
    with running(active, resident, log, previous_schema, resident_id):
        reversal_seconds = round(time.monotonic() - started, 2)
    recovery = root / "empty-restore"
    started = time.monotonic()
    manifest = capture(root / "baseline" / "world.sqlite3", recovery, operation="rollback")
    if manifest["application_tables"] != baseline["application_tables"]:
        raise RuntimeError("Recovered database differs from the original backup.")
    restored = root / "restored.lnk"
    pair = inspect_pair(active)
    shortcut(restored, Path(pair["root"]), recovery / "world.sqlite3", pair["port"], ollama_port)
    with running(restored, resident, log, previous_schema, resident_id):
        restore_seconds = round(time.monotonic() - started, 2)
    return {"recovery_to_ready_seconds": reversal_seconds, "restore_to_ready_seconds": restore_seconds,
            "legacy_backup_head": baseline["event_high_water"], "candidate_last_event": durable(new_world),
            "final_legacy_event": durable(old_world), "restored_last_event": durable(recovery / "world.sqlite3"),
            "lost_uncommitted_work": 0}


def changed(root, previous, candidate, ollama_port):
    resident = "Aster"
    active, work, old_world, new_world, candidate_schema, previous_schema, resident_id, baseline, log = fixture(
        root, previous, candidate, ollama_port, resident)
    if switch(work, "activate") != {"active": "candidate", "pending": None}:
        raise RuntimeError("The initial switch failed.")

    def note_present():
        with closing(connect_readonly(new_world)) as db:
            return db.execute("SELECT event_id FROM artifacts WHERE title=?", (TITLE,)).fetchone()

    with running(active, resident, log, candidate_schema, resident_id) as origin:
        local_request(origin, "/api/admin/step", {})
        until(note_present, "the new authored document")
    started = time.monotonic()
    try:
        switch(work, "rollback")
    except RuntimeError as exc:
        if "newer world changes" not in str(exc):
            raise
    else:
        raise RuntimeError("Rollback would have hidden newly authored changes.")
    refusal_seconds = round(time.monotonic() - started, 2)
    if (status(work) != {"active": "candidate", "pending": None} or
            durable(old_world)[0] != baseline["event_high_water"] or not note_present()):
        raise RuntimeError("Rollback refusal failed to preserve both releases.")
    with running(active, resident, log, candidate_schema, resident_id):
        note = note_present()
        if not note:
            raise RuntimeError("The document did not survive the selected release restart.")
    return {"rollback_refusal_seconds": refusal_seconds, "legacy_backup_head": baseline["event_high_water"],
            "candidate_last_event": durable(new_world), "authored_event": note[0], "authored_document_reopened": True,
            "lost_uncommitted_work": 0}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New ignored local directory.")
    parser.add_argument("previous", help="Previous installed source revision.")
    parser.add_argument("candidate", help="Candidate source revision.")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("Windows is required for native shortcut resolution.")
    root = args.output.resolve()
    root.mkdir(parents=True)
    with ThreadingHTTPServer(("127.0.0.1", 0), ModelFixture) as fixture_server:
        thread = Thread(target=fixture_server.serve_forever, daemon=True)
        thread.start()
        started = time.monotonic()
        try:
            ollama_port = fixture_server.server_port
            results = {"previous": args.previous, "candidate": args.candidate,
                       "interrupted_switch": interruption(root / "interruption", args.previous, args.candidate, ollama_port),
                       "changed_candidate": changed(root / "changed", args.previous, args.candidate, ollama_port),
                       "local_fixture_decisions": ModelFixture.calls, "wall_seconds": round(time.monotonic() - started, 2)}
        finally:
            fixture_server.shutdown()
            thread.join()
    (root / "qualification.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
