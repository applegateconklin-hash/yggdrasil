"""Select an offline, verified release pair through an existing Windows shortcut."""

import argparse
from contextlib import ExitStack, closing
import ctypes
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
from tempfile import NamedTemporaryFile

from tools.preserve import application_rows, connect_readonly, file_digest
from yggdrasil.desktop import load_settings
from yggdrasil.migrations import CURRENT_VERSION, verify, version
from yggdrasil.store import FileLease
from yggdrasil.world_manager import selected_world


def read_shortcut(path):
    script = """
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($env:YGGDRASIL_RELEASE_LINK)
[pscustomobject]@{target=$link.TargetPath; arguments=$link.Arguments; root=$link.WorkingDirectory} | ConvertTo-Json -Compress
"""
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                            env=os.environ | {"YGGDRASIL_RELEASE_LINK": str(path)}, capture_output=True,
                            creationflags=subprocess.CREATE_NO_WINDOW, encoding="utf-8", timeout=8, check=True)
    return json.loads(result.stdout)


def parse_arguments(command):
    count = ctypes.c_int()
    parse = ctypes.windll.shell32.CommandLineToArgvW
    parse.argtypes = (ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_int))
    parse.restype = ctypes.POINTER(ctypes.c_wchar_p)
    values = parse("pythonw.exe " + command, ctypes.byref(count))
    if not values:
        raise RuntimeError("Cannot parse the release shortcut arguments.")
    local_free = ctypes.windll.kernel32.LocalFree
    local_free.argtypes = (ctypes.c_void_p,)
    local_free.restype = ctypes.c_void_p
    try:
        return values[1:count.value]
    finally:
        local_free(values)


def runtime_digest(root):
    digest = hashlib.sha256()
    launcher = next((root / name for name in ("Launch-Yggdrasil.pyw", "Launch-World-Lab.pyw")
                     if (root / name).is_file()), None)
    if launcher is None:
        raise RuntimeError("The release has no recognized YGGDRASIL launcher.")
    files = [launcher, *sorted((root / "yggdrasil").rglob("*.py")),
             *sorted(path for path in (root / "web").rglob("*") if path.is_file())]
    if not (root / "yggdrasil" / "__main__.py").is_file() or not (root / "web" / "index.html").is_file():
        raise RuntimeError("The shortcut does not point to a complete YGGDRASIL runtime.")
    for path in files:
        digest.update(json.dumps([path.relative_to(root).as_posix(), file_digest(path)]).encode("ascii") + b"\n")
    return digest.hexdigest()


def inspect_pair(link):
    properties = read_shortcut(link)
    target = Path(properties["target"])
    root = Path(properties["root"]).resolve(strict=True)
    args = parse_arguments(properties["arguments"])
    launcher = next((root / name for name in ("Launch-Yggdrasil.pyw", "Launch-World-Lab.pyw")
                     if (root / name).is_file() and args and Path(args[0]) == root / name), None)
    if (not target.is_file() or target.name.lower() != "pythonw.exe" or launcher is None
            or len(args) not in {1, 3} or (len(args) == 3 and
            (launcher.name != "Launch-Yggdrasil.pyw" or args[1] != "--config"))):
        raise RuntimeError("Expected a native shortcut to the YGGDRASIL desktop launcher.")
    config = Path(args[2]).resolve(strict=True) if len(args) == 3 else root / "data" / "desktop.json"
    settings = load_settings(config, optional=len(args) == 1)
    values = json.loads(config.read_text(encoding="utf-8-sig")) if config.is_file() else {}
    base = (root / values.get("world", "data/world.sqlite3")).resolve()
    world, world_id = selected_world(base, settings.world_id)
    with closing(connect_readonly(world)) as db:
        schema = version(db)
        verify(db, expected=schema, full=True)
        actual_id = db.execute("SELECT world_id FROM world_metadata").fetchone()[0] if schema >= 2 else None
        if world_id is not None and actual_id != world_id:
            raise RuntimeError("The selected world does not match the shortcut configuration.")
    watchtower = [settings.watchtower_origin, settings.watchtower_port] if settings.watchtower_origin else None
    return {"root": str(root), "runtime": runtime_digest(root), "shortcut_sha256": file_digest(link),
            "configuration": file_digest(config) if config.is_file() else None,
            "world": str(world), "world_id": actual_id, "schema": schema,
            "port": settings.port, "ollama_port": settings.ollama_port,
            "start_ollama": settings.start_ollama, "watchtower": watchtower}


def atomic_write(path, data):
    with NamedTemporaryFile(dir=path.parent, prefix=".yggdrasil-release-", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def journal(work, record):
    atomic_write(work / "selection.json", (json.dumps(record, indent=2) + "\n").encode("utf-8"))


def offline(pairs, scope):
    locks = set()
    ports = set()
    for pair in pairs:
        root = Path(pair["root"]) / "data" / "desktop"
        root.mkdir(parents=True, exist_ok=True)
        world = Path(pair["world"])
        locks.update((root / "launch.lock", world.with_suffix(world.suffix + ".lock")))
        ports.add(pair["port"])
        if pair["watchtower"]:
            ports.add(pair["watchtower"][1])
    for path in sorted(locks):
        lock = FileLease(path)
        scope.callback(lock.close)
    for port in sorted(ports):
        listener = scope.enter_context(socket.socket())
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", port))


def data_proof(pair, past_event=None):
    with closing(connect_readonly(pair["world"])) as db:
        verify(db, expected=pair["schema"], full=True)
        horizon = db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
        return {"head": horizon, "rows": application_rows(db, through_event=past_event),
                "later_life_events": bool(past_event is not None and db.execute(
                    "SELECT 1 FROM events WHERE id>? AND NOT "
                    "((origin='system' AND kind IN ('start','stop')) OR (origin='admin' AND kind='shutdown')) LIMIT 1",
                    (past_event,)).fetchone())}


def verify_staging(previous, candidate):
    if Path(previous["world"]).samefile(candidate["world"]) or previous["root"] == candidate["root"]:
        raise RuntimeError("Release switching requires distinct runtime directories and databases.")
    if candidate["schema"] != CURRENT_VERSION:
        raise RuntimeError("The staged release must use this qualification tool's target world schema.")
    for key in ("port", "ollama_port", "start_ollama", "watchtower"):
        if previous[key] != candidate[key]:
            raise RuntimeError("The release pair must retain the existing desktop, Ollama and WATCHTOWER settings.")
    before, after = data_proof(previous), data_proof(candidate)
    with closing(connect_readonly(candidate["world"])) as db:
        state = verify(db, expected=CURRENT_VERSION)
        if not state["config"]["paused"] or state["visitor"]["active"]:
            raise RuntimeError("Stage from a paused world with no active visitor.")
        if db.execute("SELECT 1 FROM ia_jobs WHERE status IN ('queued','running') LIMIT 1").fetchone():
            raise RuntimeError("Drain pending Archive requests before staging the release.")
        old_rows = application_rows(db, before["rows"], through_schema=previous["schema"])
    if before["rows"] != old_rows:
        raise RuntimeError("The candidate does not reproduce the previous world's records.")
    return before, after


def actual_side(record):
    shortcut = Path(record["shortcut"])
    if shortcut.is_symlink():
        raise RuntimeError("The active shortcut was redirected.")
    digest = file_digest(shortcut)
    for side in ("previous", "candidate"):
        if record[side]["shortcut_sha256"] == digest:
            return side
    raise RuntimeError("The selected shortcut does not match either verified release.")


def prepare(shortcut, proposed, work):
    if shortcut.is_symlink():
        raise RuntimeError("The active shortcut was redirected.")
    shortcut, proposed = shortcut.resolve(strict=True), proposed.resolve(strict=True)
    previous, candidate = inspect_pair(shortcut), inspect_pair(proposed)
    work.mkdir(parents=True, exist_ok=False)
    for pair, path, name in ((previous, shortcut, "previous"), (candidate, proposed, "candidate")):
        saved = work / f"{name}.lnk"
        atomic_write(saved, path.read_bytes())
        if pair != inspect_pair(saved):
            raise RuntimeError("The shortcut changed while staging, or it has relative targets.")
    with ExitStack() as scope:
        offline((previous, candidate), scope)
        before, after = verify_staging(previous, candidate)
        record = {"shortcut": str(shortcut), "previous": previous, "candidate": candidate,
                  "before": before, "after": after, "pending": None}
        if actual_side(record) != "previous":
            raise RuntimeError("The active shortcut changed while staging.")
        journal(work, record)


def status(work):
    record = json.loads((work / "selection.json").read_text(encoding="utf-8"))
    return {"active": actual_side(record), "pending": record["pending"]}


def switch(work, operation):
    if operation not in {"activate", "recover", "rollback"}:
        raise ValueError("Choose activate, recover or rollback.")
    with ExitStack() as scope:
        lease = FileLease(work / "release.lock")
        scope.callback(lease.close)
        record = json.loads((work / "selection.json").read_text(encoding="utf-8"))
        active, pending = actual_side(record), record["pending"]
        if pending and operation != "recover":
            raise RuntimeError("The previous switch was interrupted. Inspect status and run recover first.")
        if operation == "recover" and not pending:
            return {"active": active, "pending": None}
        previous, candidate = record["previous"], record["candidate"]
        offline((previous, candidate), scope)
        for side in ("previous", "candidate"):
            if inspect_pair(work / f"{side}.lnk") != record[side]:
                raise RuntimeError("A staged runtime, shortcut, configuration or world identity changed.")
        if operation == "activate":
            if active == "candidate":
                return {"active": active, "pending": None}
            if verify_staging(previous, candidate) != (record["before"], record["after"]):
                raise RuntimeError("World records changed after staging. Prepare a fresh snapshot and release pair.")
            destination = "candidate"
        else:
            if active == "candidate":
                expected = record["after"]
                current = data_proof(candidate, past_event=expected["head"])
                if current["later_life_events"] or current["rows"] != expected["rows"]:
                    raise RuntimeError("The candidate contains newer world changes. Both releases have been kept for reconciliation.")
            if data_proof(previous) != record["before"]:
                raise RuntimeError("The previous world changed after staging. Both releases have been kept.")
            destination = "previous"
        if active != destination:
            record["pending"] = {"from": active, "to": destination}
            journal(work, record)
            if actual_side(record) != active:
                raise RuntimeError("The active shortcut changed during the operation.")
            payload = (work / f"{destination}.lnk").read_bytes()
            if hashlib.sha256(payload).hexdigest() != record[destination]["shortcut_sha256"]:
                raise RuntimeError("A saved shortcut changed during the operation.")
            atomic_write(Path(record["shortcut"]), payload)
            if actual_side(record) != destination:
                raise RuntimeError("Could not verify the shortcut replacement.")
        record["pending"] = None
        journal(work, record)
        return {"active": destination, "pending": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="operation", required=True)
    for name in ("prepare", "status", "activate", "rollback", "recover"):
        command = commands.add_parser(name)
        command.add_argument("work", type=Path)
        if name == "prepare":
            command.add_argument("current", type=Path, help="The already selected Windows shortcut.")
            command.add_argument("candidate", type=Path, help="A separate shortcut to the staged runtime and database.")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("Release shortcut selection requires Windows.")
    if args.operation == "prepare":
        prepare(args.current, args.candidate, args.work)
        result = status(args.work)
    elif args.operation == "status":
        result = status(args.work)
    else:
        result = switch(args.work, args.operation)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
