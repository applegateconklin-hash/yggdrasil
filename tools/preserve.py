"""Capture, migrate or roll back to verified copies in a new local directory."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from yggdrasil.migrations import CURRENT_VERSION, LEGACY_TABLES, upgrade, verify, version


def connect_readonly(path):
    return sqlite3.connect(Path(path).resolve(strict=True).as_uri() + "?mode=ro", uri=True, timeout=0.25)


def legacy_rows(db):
    """Hash all original fields, ordered by stable primary key."""
    result = {}
    for table in LEGACY_TABLES:
        digest = hashlib.sha256()
        count = 0
        for row in db.execute(f"SELECT * FROM {table} ORDER BY id"):
            digest.update(json.dumps(tuple(row), ensure_ascii=True, separators=(",", ":")).encode("ascii") + b"\n")
            count += 1
        result[table] = {"count": count, "sha256": digest.hexdigest()}
    return result


def file_digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def copy_world(source, target, *, seconds=15):
    """Use a read-only database connection, including committed WAL pages."""
    deadline = time.monotonic() + seconds

    def watch(_status, _remaining, _total):
        if time.monotonic() >= deadline:
            raise TimeoutError("SQLite backup reached its time limit.")

    with closing(connect_readonly(source)) as origin, closing(sqlite3.connect(target)) as destination:
        origin.backup(destination, pages=32, progress=watch, sleep=0.025)
    with closing(connect_readonly(target)) as db:
        current = version(db)
        state = verify(db, expected=1 if current == 1 else CURRENT_VERSION, full=True)
        return state, legacy_rows(db), current


def capture(source, directory, *, resident=None, operation="baseline"):
    """Publish a result only after its preservation checks pass."""
    source = Path(source).resolve(strict=True)
    if not source.is_file():
        raise ValueError("Select an existing world database.")
    if operation not in {"baseline", "upgrade", "rollback"}:
        raise ValueError("Unknown preservation operation.")
    reference = None
    if operation != "baseline":
        manifest_path = source.parent / "manifest.json"
        if source.name != "world.sqlite3" or not manifest_path.is_file():
            raise RuntimeError("Select world.sqlite3 from a verified preservation directory.")
        reference = json.loads(manifest_path.read_text(encoding="utf-8"))
        if file_digest(source) != reference["backup_sha256"]:
            raise RuntimeError("Backup file does not match its verified manifest.")
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=False)
    temporary = directory / "staging.pending"
    state, original, previous = copy_world(source, temporary)
    if reference and (original != reference["legacy_tables"] or previous != reference["verified_schema"]):
        raise RuntimeError("Snapshot records do not match their verified manifest.")
    identity = state["identity"]
    if resident is not None and (not identity or identity["name"] != resident):
        raise RuntimeError("The resident does not match the expected identity.")
    if operation == "upgrade":
        with closing(sqlite3.connect(temporary)) as db:
            upgrade(db)
            if legacy_rows(db) != original:
                raise RuntimeError("Migration changed original records.")
    with closing(connect_readonly(temporary)) as db:
        final = version(db)
        verify(db, expected=final, full=True)
        if legacy_rows(db) != original:
            raise RuntimeError("Verification did not reproduce the original records.")
        head = db.execute("SELECT max(id) FROM events").fetchone()[0]
        lineage = db.execute("SELECT world_id FROM world_metadata").fetchone()[0] if final >= 2 else None
    manifest = {
        "operation": operation, "captured_utc": datetime.now(timezone.utc).isoformat(),
        "source_path_hash": hashlib.sha256(str(source).encode()).hexdigest(),
        "source_schema": previous, "verified_schema": final,
        "resident": {key: identity[key] for key in ("id", "name")} if identity else None,
        "backup_sha256": file_digest(temporary), "legacy_tables": original,
        "event_high_water": head, "world_id": lineage,
    }
    # File creation is confined to the fresh directory. A missing manifest signals incomplete output.
    temporary.rename(directory / "world.sqlite3")
    pending_manifest = directory / "manifest.pending"
    with pending_manifest.open("x", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)
    pending_manifest.rename(directory / "manifest.json")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("baseline", "upgrade", "rollback"))
    parser.add_argument("source", type=Path, help="Existing source. Use the verified baseline for upgrade or rollback.")
    parser.add_argument("directory", type=Path, help="New private output directory.")
    parser.add_argument("--resident", help="Optional expected name. Verify deployment and resident ID separately.")
    args = parser.parse_args()
    manifest = capture(args.source, args.directory, resident=args.resident, operation=args.operation)
    print(f"{args.operation}: SQLite integrity and legacy-record checks passed "
          f"(schema {manifest['source_schema']} to {manifest['verified_schema']}).")


if __name__ == "__main__":
    main()
