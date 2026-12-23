"""Verify a sealed YGG-048 run, then optionally continue it in a new GPU window.

Verification is CPU-only. Execution requires a healthy GPU, a separately coordinated
reservation, and an output directory that does not already exist. The sealed input
is never changed; the original cutoff is retained in the continuation provenance.
"""

import argparse
from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from tools.qualify_048_live import CONFOUND_ARMS, INSTALLED_SOURCE, MODEL, SCENARIOS


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def archive_members(archive, expected_hash):
    if sha256(archive.read_bytes()) != expected_hash:
        raise RuntimeError("Sealed evidence package SHA-256 differs from the published seal.")
    with ZipFile(archive) as bundle:
        if bundle.testzip():
            raise RuntimeError("Sealed evidence ZIP CRC failed.")
        manifest = json.loads(bundle.read("MANIFEST.json"))
        names = {item.filename for item in bundle.infolist()}
        if names != set(manifest) | {"MANIFEST.json"}:
            raise RuntimeError("Sealed evidence members differ from the manifest.")
        for item in bundle.infolist():
            path = PurePosixPath(item.filename)
            if (path.is_absolute() or ".." in path.parts or ":" in path.parts[0]
                    or item.is_dir() or stat.S_ISLNK(item.external_attr >> 16)):
                raise RuntimeError(f"Unsafe sealed evidence member: {item.filename}")
            if item.filename == "MANIFEST.json":
                continue
            payload = bundle.read(item)
            if len(payload) != manifest[item.filename]["bytes"] or sha256(payload) != manifest[item.filename]["sha256"]:
                raise RuntimeError(f"Sealed evidence member differs: {item.filename}")
        return {name: bundle.read(name) for name in manifest}


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def database(path, expected_schema):
    with closing(sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] != expected_schema:
            raise RuntimeError(f"Wrong schema in {path.name}.")
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok" or db.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError(f"SQLite integrity or foreign keys failed in {path.name}.")
        identity = db.execute("SELECT world_id,resident_id FROM world_metadata").fetchall()
        if len(identity) != 1:
            raise RuntimeError(f"World identity is missing in {path.name}.")
        high = db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
        return identity[0], high


def verify_world(root, scenario, trial, arm, *, target, complete, seed_hash):
    stem = f"{scenario}-{trial}-{arm}"
    seed = root / f"{scenario}-{trial}-seed.sqlite3"
    world = root / f"{stem}.sqlite3"
    trace = root / f"{stem}.jsonl"
    wire = root / f"{stem}-wire.jsonl"
    if not all(path.is_file() for path in (seed, world, trace, wire)):
        raise RuntimeError(f"An arm evidence file is missing for {stem}.")
    if sha256(seed.read_bytes()) != seed_hash:
        raise RuntimeError(f"Seed hash differs for {stem}.")
    seed_identity, seed_high = database(seed, 20)
    world_identity, _ = database(world, 18 if arm == "A_installed_compatible" else 20)
    if world_identity != seed_identity:
        raise RuntimeError(f"World or resident identity differs for {stem}.")
    with closing(sqlite3.connect(f"file:{world.as_posix()}?mode=ro", uri=True)) as db:
        events = db.execute("SELECT id FROM events WHERE id>? AND origin='inhabitant' ORDER BY id",
                            (seed_high,)).fetchall()
    event_ids = [row[0] for row in events]
    traced = lines(trace)
    wires = lines(wire)
    trace_ids = [item.get("id") for item in traced]
    if trace_ids != event_ids[:len(trace_ids)] or len(wires) < len(traced):
        raise RuntimeError(f"Trace or wire does not match committed events for {stem}.")
    if complete:
        if len(event_ids) != target or len(traced) != target or len(wires) < target:
            raise RuntimeError(f"A claimed complete arm has incomplete evidence: {stem}.")
    elif len(event_ids) >= target:
        raise RuntimeError(f"An unrecorded arm already reached its target: {stem}.")
    return {"accepted_decisions": len(event_ids), "trace_rows": len(traced), "wire_rows": len(wires)}


def verify_checkpoint(archive, expected_hash, source_checkout, release_package, release_hash):
    source_checkout = source_checkout.resolve()
    if subprocess.check_output(["git", "-C", str(source_checkout), "status", "--porcelain"], text=True).strip():
        raise RuntimeError("The source checkout is not clean.")
    source_commit = subprocess.check_output(["git", "-C", str(source_checkout), "rev-parse", "HEAD"], text=True).strip()
    if sha256(release_package.read_bytes()) != release_hash:
        raise RuntimeError("Candidate release package hash differs.")
    with ZipFile(release_package) as release:
        release_name = next((name for name in release.namelist() if name.endswith("/release.json")), None)
        if not release_name or json.loads(release.read(release_name))["source_commit"] != source_commit:
            raise RuntimeError("Source checkout differs from the candidate release package.")
    members = archive_members(archive, expected_hash)
    with TemporaryDirectory() as temporary:
        root = Path(temporary)
        for name, payload in members.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
        status = json.loads((root / "status.json").read_text(encoding="utf-8"))
        if (status["source_commit"] != source_commit or status["installed_source_commit"] != INSTALLED_SOURCE
                or status["model"] != MODEL
                or status["arms"] != list(CONFOUND_ARMS) or status["scenarios"] != list(SCENARIOS)
                or status["status"] == "complete"):
            raise RuntimeError("The checkpoint is not the sealed candidate A-H comparison.")
        target_for = lambda scenario: (status["unscripted_decisions"] if scenario == "unscripted"
                                       else status["scenario_decisions"])
        complete = {}
        recorded = set()
        for row in status["results"]:
            key = (row["scenario"], row["trial"], row["arm"])
            if key in recorded or key[0] not in status["scenarios"] or key[1] not in range(status["trials"]) or key[2] not in status["arms"]:
                raise RuntimeError(f"Invalid arm record: {key}.")
            recorded.add(key)
            if row.get("complete") is True:
                if row.get("failure") or row.get("accepted_decisions") != target_for(row["scenario"]):
                    raise RuntimeError(f"Invalid completed-arm record: {key}.")
                complete[key] = verify_world(root, *key, target=target_for(row["scenario"]),
                                             complete=True, seed_hash=row["seed_sha256"])
            elif row.get("complete") not in (None, False):
                raise RuntimeError(f"Invalid complete flag for {key}.")
        remaining = []
        partial = []
        for scenario in status["scenarios"]:
            for trial in range(status["trials"]):
                seed = root / f"{scenario}-{trial}-seed.sqlite3"
                for arm in status["arms"]:
                    key = (scenario, trial, arm)
                    if key in complete:
                        continue
                    stem = f"{scenario}-{trial}-{arm}"
                    row = {"scenario": scenario, "trial": trial, "arm": arm}
                    if (root / f"{stem}.sqlite3").exists():
                        if not seed.is_file():
                            raise RuntimeError(f"Partial arm seed is missing: {stem}.")
                        row.update(verify_world(root, *key, target=target_for(scenario), complete=False,
                                                seed_hash=sha256(seed.read_bytes())))
                        partial.append(row)
                    remaining.append(row)
        plan = {"source_commit": source_commit, "original_began_utc": status["began_utc"],
                "original_cutoff_utc": status["cutoff_utc"], "seal_sha256": expected_hash,
                "completed_arms": len(complete), "remaining_arms": len(remaining),
                "partial_arms": partial, "remaining": remaining,
                "trials": status["trials"], "scenario_decisions": status["scenario_decisions"],
                "unscripted_decisions": status["unscripted_decisions"]}
        return plan


def execute(args, plan):
    if not args.reservation_id or not args.output:
        raise RuntimeError("Execution requires a new reservation ID and output directory.")
    output = args.output.resolve()
    if output.exists():
        raise RuntimeError("The continuation output directory must be new.")
    health = subprocess.run(["nvidia-smi", "--query-gpu=uuid,memory.total", "--format=csv,noheader"],
                            capture_output=True, text=True, timeout=10)
    if health.returncode or not health.stdout.strip():
        raise RuntimeError(f"GPU health check failed: {health.stderr.strip() or health.stdout.strip()}")
    members = archive_members(args.archive, args.archive_sha256)
    output.mkdir(parents=True)
    for name, payload in members.items():
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
    status = json.loads((output / "status.json").read_text(encoding="utf-8"))
    began = datetime.now(timezone.utc)
    cutoff = began + timedelta(hours=args.hours)
    status.update(began_utc=began.isoformat(), cutoff_utc=cutoff.isoformat(),
                  authorized_hours=args.hours, status="running",
                  continued_from={"source_seal_sha256": args.archive_sha256,
                                  "original_began_utc": plan["original_began_utc"],
                                  "original_cutoff_utc": plan["original_cutoff_utc"],
                                  "verified_completed_arms": plan["completed_arms"],
                                  "partial_arms": plan["partial_arms"],
                                  "reservation_id": args.reservation_id})
    for row in status["results"]:
        stem = f"{row['scenario']}-{row['trial']}-{row['arm']}"
        row.update(trace=str(output / f"{stem}.jsonl"),
                   wire=str(output / f"{stem}-wire.jsonl"),
                   database=str(output / f"{stem}.sqlite3"))
    (output / "status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
    command = [sys.executable, "-m", "tools.qualify_048_live", str(output), "--resume", "--confounds",
               "--hours", str(args.hours), "--trials", str(plan["trials"]),
               "--scenario-decisions", str(plan["scenario_decisions"]),
               "--unscripted-decisions", str(plan["unscripted_decisions"])]
    print(json.dumps({"new_began_utc": status["began_utc"], "new_cutoff_utc": status["cutoff_utc"],
                      "verified_completed_arms": plan["completed_arms"],
                      "remaining_arms": plan["remaining_arms"], "command": command}, indent=2), flush=True)
    return subprocess.call(command, cwd=args.source_checkout.resolve())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--archive-sha256", required=True)
    parser.add_argument("--source-checkout", required=True, type=Path)
    parser.add_argument("--release-package", required=True, type=Path)
    parser.add_argument("--release-sha256", required=True)
    parser.add_argument("--plan-output", type=Path)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--reservation-id")
    parser.add_argument("--hours", type=float, default=5.75)
    args = parser.parse_args()
    if not 0 < args.hours <= 6:
        parser.error("A new authorized window must be at most six hours.")
    try:
        plan = verify_checkpoint(args.archive.resolve(), args.archive_sha256,
                                 args.source_checkout, args.release_package.resolve(), args.release_sha256)
        if args.plan_output:
            args.plan_output.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({key: value for key, value in plan.items() if key != "remaining"}, indent=2), flush=True)
        if args.execute:
            sys.exit(execute(args, plan))
    except (OSError, ValueError, KeyError, RuntimeError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
