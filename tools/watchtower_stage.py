"""Prepare an offline WATCHTOWER candidate from verified read-only copies."""

import argparse
from contextlib import ExitStack, closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tarfile
import time

from tools.local_api import local_request
from tools.preserve import application_rows, connect_readonly, file_digest
from tools.release_switch import inspect_pair, offline, parse_arguments, read_shortcut
from yggdrasil.desktop import load_settings, windows_desktop
from yggdrasil.migrations import verify
from yggdrasil.server import world_key
from yggdrasil.store import Store
from yggdrasil.world_manager import checked_path, load_record, registry_path, selected_world


def seal_database(source, destination):
    source = Path(source)
    if source.resolve(strict=True) != source or destination.exists():
        raise RuntimeError("A database copy must use an original source and a new destination.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + 15

    def progress(*_):
        if time.monotonic() >= deadline:
            raise TimeoutError("The read-only SQLite copy exceeded its deadline.")

    with closing(connect_readonly(source)) as original, closing(sqlite3.connect(destination)) as copy:
        original.execute("BEGIN")
        expected = application_rows(original)
        original.backup(copy, pages=32, progress=progress, sleep=.025)
        if copy.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
            raise RuntimeError("The database copy did not seal in standalone form.")
        if (copy.execute("PRAGMA integrity_check").fetchone() != ("ok",)
                or copy.execute("PRAGMA foreign_key_check").fetchone()
                or expected != application_rows(copy)):
            raise RuntimeError("The copied database did not match its verified source snapshot.")
    return expected


def copy_verified_file(source, destination, digest):
    if source.resolve(strict=True) != source or destination.exists():
        raise RuntimeError("A checkpoint source or destination is unsafe.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    if file_digest(destination) != digest:
        raise RuntimeError("A copied checkpoint did not match its durable registry digest.")


def make_shortcut(link, root, target):
    command = """
$ErrorActionPreference = 'Stop'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($env:YGGDRASIL_STAGE_LINK)
$shortcut.TargetPath = $env:YGGDRASIL_STAGE_PYTHON
$shortcut.Arguments = $env:YGGDRASIL_STAGE_ARGS
$shortcut.WorkingDirectory = $env:YGGDRASIL_STAGE_ROOT
$shortcut.IconLocation = (Join-Path $env:YGGDRASIL_STAGE_ROOT 'web/yggdrasil.ico') + ',0'
$shortcut.Description = 'Launch the local YGGDRASIL world.'
$shortcut.Save()
"""
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command], check=True,
                   timeout=12, creationflags=subprocess.CREATE_NO_WINDOW, env=os.environ | {
                       "YGGDRASIL_STAGE_LINK": str(link), "YGGDRASIL_STAGE_ROOT": str(root),
                       "YGGDRASIL_STAGE_PYTHON": target,
                       "YGGDRASIL_STAGE_ARGS": subprocess.list2cmdline([str(root / "Launch-Yggdrasil.pyw")]),
                   })


def stage(shortcut, bundle, bundle_sha, output, control_port, *, stopped_source=False):
    if file_digest(bundle) != bundle_sha.lower():
        raise RuntimeError("The runtime bundle does not match the qualified archive digest.")
    if not 1 <= control_port <= 65535:
        raise RuntimeError("The phone controller needs a valid loopback port.")
    link = shortcut.resolve(strict=True)
    original_link_digest = file_digest(link)
    original = inspect_pair(link)
    shortcut_target = read_shortcut(link)
    args = parse_arguments(shortcut_target["arguments"])
    installed = Path(original["root"])
    config = Path(args[2]).resolve(strict=True) if len(args) == 3 else installed / "data" / "desktop.json"
    config_digest = file_digest(config)
    settings = json.loads(config.read_text(encoding="utf-8-sig"))
    base = (installed / settings.get("world", "data/world.sqlite3")).resolve(strict=True)
    catalog = registry_path(base)
    old_world, old_id = selected_world(base, settings["world_id"])
    if str(old_world) != original["world"] or old_id != original["world_id"] or not original["watchtower"]:
        raise RuntimeError("The installed world and phone route must agree before staging.")
    ready_url = f"http://127.0.0.1:{original['port']}"
    ready = None if stopped_source else local_request(ready_url, "/api/ready")
    if ready is not None and (not ready["ready"] or ready["world_id"] != old_id or ready["world"] != world_key(old_world)
            or ready["schema_version"] != original["schema"]):
        raise RuntimeError("Staging needs a verified running installation which matches its shortcut.")

    with ExitStack() as scope:
        if stopped_source:
            offline((original,), scope)
            with closing(connect_readonly(old_world)) as db:
                state = verify(db, expected=original["schema"])
                if not state["config"]["paused"] or state["visitor"]["active"]:
                    raise RuntimeError("Stop the source after pausing and ending the active visitor.")
                if db.execute("SELECT 1 FROM ia_jobs WHERE status IN ('queued','running') LIMIT 1").fetchone():
                    raise RuntimeError("Drain pending Archive requests before staging.")
        return copy_verified_stage(bundle, output, control_port, link, original_link_digest, original,
                                   shortcut_target, config, config_digest, settings, base, catalog,
                                   old_world, old_id, ready_url, ready)


def copy_verified_stage(bundle, output, control_port, link, original_link_digest, original,
                        shortcut_target, config, config_digest, settings, base, catalog,
                        old_world, old_id, ready_url, ready):
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    staged = output / "runtime"
    staged.mkdir()
    with tarfile.open(bundle) as archive:
        archive.extractall(staged, filter="data")
    if not (staged / "yggdrasil" / "host_control.py").is_file():
        raise RuntimeError("The qualified phone controller was not found in the bundle.")
    new_base = staged / "data" / "world.sqlite3"
    new_catalog = registry_path(new_base)
    catalog_rows = seal_database(catalog, new_catalog)
    with closing(connect_readonly(new_catalog)) as db:
        worlds = [load_record(db, item[0]) for item in db.execute("SELECT id FROM saved_worlds ORDER BY id")]
        checkpoints = db.execute("SELECT world,id,digest FROM named_checkpoints ORDER BY world,id").fetchall()
    verified = {}
    for world in worlds:
        source, destination = checked_path(base, world), checked_path(new_base, world)
        seal_database(source, destination)
        with closing(connect_readonly(destination)) as db:
            verify(db, expected=original["schema"], full=True)
            if db.execute("SELECT world_id FROM world_metadata").fetchone() != (world.id,):
                raise RuntimeError("The staged world has a different lineage.")
        verified[world.id] = (source, destination)
        phone = base.parent / ".watchtower" / (world.id + ".sqlite3")
        if phone.is_file():
            target = new_base.parent / ".watchtower" / phone.name
            seal_database(phone, target)
            with closing(connect_readonly(target)) as db:
                if db.execute("SELECT world,origin FROM deployment").fetchall() != [(world.id, original["watchtower"][0])]:
                    raise RuntimeError("A copied phone grant is not bound to this deployment origin.")
    named = {(world_id, name): digest for world_id, name, digest in checkpoints}
    copied_checkpoints = set()
    for world_id, (old, new) in verified.items():
        for source in (old.parent / "backups" / world_id).glob("snapshot-*.sqlite3"):
            name = source.stem
            if not Store.valid_backup_id(name):
                continue
            destination = new.parent / "backups" / world_id / source.name
            key = (world_id, name)
            copy_verified_file(source, destination, named[key] if key in named else file_digest(source))
            copied_checkpoints.add(key)
    for world_id, name in named:
        if not Store.valid_backup_id(name) or (world_id, name) not in copied_checkpoints:
            raise RuntimeError("The catalog contains an invalid or missing checkpoint.")
    for name in ("sky.json", "internet-archive.json"):
        source = base.parent / name
        if source.is_file():
            payload = source.read_bytes()
            json.loads(payload)
            (new_base.parent / name).write_bytes(payload)
    for world_id in verified:
        sample = base.parent / ".shared-sky" / (world_id + ".json")
        if sample.is_file():
            cached = sample.read_bytes()
            json.loads(cached)
            target = new_base.parent / ".shared-sky" / sample.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(cached)

    selected_phone = new_base.parent / ".watchtower" / (old_id + ".sqlite3")
    if not selected_phone.is_file():
        raise RuntimeError("The existing phone grant store for the selected world was not found.")
    with closing(connect_readonly(selected_phone)) as db:
        grants = db.execute("SELECT count(*) FROM devices").fetchone()[0]
        if not grants:
            raise RuntimeError("Expected an existing paired phone in the copied grant store.")

    settings.update(world=str(new_base), watchtower_control_port=control_port)
    staged_config = staged / "data" / "desktop.json"
    staged_config.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    load_settings(staged_config)
    candidate_shortcut = output / ("Rehearsal only.lnk" if ready else "Staged release.lnk")
    make_shortcut(candidate_shortcut, staged, shortcut_target["target"])
    copied = inspect_pair(candidate_shortcut)
    end = local_request(ready_url, "/api/ready") if ready else None
    with closing(connect_readonly(catalog)) as db:
        if application_rows(db) != catalog_rows:
            raise RuntimeError("The live world catalog changed during the rehearsal. Retake the rehearsal.")
    if (end and (not end["ready"] or end["pid"] != ready["pid"] or end["world_id"] != old_id)):
        raise RuntimeError("The live source changed during the rehearsal.")
    if (file_digest(link) != original_link_digest or file_digest(config) != config_digest
            or copied["world_id"] != old_id
            or copied["schema"] != original["schema"] or copied["watchtower"] != original["watchtower"]
            or Path(copied["world"]) == old_world):
        raise RuntimeError("The owner runtime changed or the staged candidate did not match the expected world and route.")

    summary = {"captured_utc": datetime.now(timezone.utc).isoformat(), "schema": copied["schema"],
               "original_pid_unchanged": bool(ready), "source_locked_offline": ready is None,
               "selected_lineage_preserved": True,
               "registered_worlds_and_checkpoints_verified": True, "existing_phone_grants_and_sessions_verified": True,
               "candidate_control_port": control_port, "candidate_never_started": True,
               "live_shortcut_and_configuration_untouched": True, "rehearsal_only": ready is not None}
    (output / "read-only-stage-summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--control-port", type=int, default=8778)
    parser.add_argument("--stopped-source", action="store_true",
                        help="Stage a fresh cutover copy from a verified paused and offline source.")
    args = parser.parse_args()
    print(json.dumps(stage(windows_desktop() / "YGGDRASIL.lnk", args.bundle, args.sha256, args.output,
                           args.control_port, stopped_source=args.stopped_source), indent=2))


if __name__ == "__main__":
    main()
