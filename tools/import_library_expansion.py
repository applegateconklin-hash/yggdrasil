"""Append the verified library release to an existing world in one SQLite transaction."""
import argparse
from contextlib import closing
from pathlib import Path
import json
import re
import sqlite3

from tools.prepare_library_expansion import digest, words
from tools.preserve import file_digest
from yggdrasil.knowledge import BUILTIN
from yggdrasil.migrations import CURRENT_VERSION, valid_world_id
from yggdrasil.store import utc

RELEASE = "vesper-library-expansion-001"
ID = re.compile(r"library-001-(?:pg-[1-9][0-9]*|ia-[a-zA-Z0-9_-]{4,80})")
COLUMNS = "id,title,subject,body,provenance,license"


def open_bundle(root):
    raw = (root / "manifest.json").read_bytes()
    manifest = json.loads(raw)
    entries = manifest["books"]
    if (manifest["release"] != RELEASE or manifest["distinct_books"] != 100 or len(entries) != 100
            or len({book["id"] for book in entries}) != 100
            or len({words(book["title"]) for book in entries}) != 100):
        raise ValueError("The release must contain exactly 100 distinct titles and identifiers.")
    rows = []
    for book in entries:
        key = book["id"]
        if not ID.fullmatch(key):
            raise ValueError(f"Invalid imported reading identifier {key!r}.")
        path = root / "texts" / f"{key}.txt"
        if path.resolve(strict=True) != path:
            raise ValueError("The verified text directory was redirected.")
        body = path.read_bytes()
        if len(body) != book["installed_bytes"] or digest(body) != book["installed_sha256"]:
            raise ValueError(f"Verified book bytes disagree with the manifest for {key}.")
        category = " · ".join(book[field] for field in ("shelf", "subject", "author", "difficulty"))
        provenance = f"{book['edition']}. Source {book['source_url']}. {book['historical_note']}"
        rows.append((key, book["title"], category, body.decode("utf-8"), provenance, book["license"]))
    if sum(book["installed_bytes"] for book in entries) != manifest["installed_payload_bytes"]:
        raise ValueError("The source bundle byte count does not match its manifest.")
    return rows, digest(raw)


def check_backup(manifest, world_id):
    with manifest.open(encoding="utf8") as content:
        result = json.load(content)
    snapshot = manifest.parent / "world.sqlite3"
    if (result.get("world_id") != world_id or result.get("verified_schema") != CURRENT_VERSION
            or file_digest(snapshot) != result.get("backup_sha256")):
        raise ValueError("The sealed backup does not match the expected world and schema.")


def import_library(database, bundle, world_id, backup_manifest):
    if not valid_world_id(world_id):
        raise ValueError("Enter the expected existing world identity.")
    check_backup(backup_manifest, world_id)
    rows, manifest_sha = open_bundle(bundle.resolve(strict=True))
    database = database.resolve(strict=True)
    pending = {row[0]: row for row in rows}
    with closing(sqlite3.connect(database.as_uri() + "?mode=rw", timeout=3, uri=True)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        actual = db.execute("SELECT world_id FROM world_metadata WHERE id=1").fetchone()
        if version != CURRENT_VERSION or actual != (world_id,):
            raise RuntimeError("The selected database changed or its schema is unsupported.")
        placeholders = ",".join("?" for _ in pending)
        found = db.execute(f"SELECT {COLUMNS},event_id FROM library_works WHERE id IN ({placeholders})",
                           tuple(pending)).fetchall()
        if found:
            if len(found) != len(rows) or any(row[:-1] != pending[row[0]] for row in found):
                raise RuntimeError("Existing import identifiers disagree with this release.")
            return {"added": 0, "verified": len(found), "event_id": found[0][-1], "manifest_sha256": manifest_sha}

        existing = db.execute("SELECT title FROM library_works").fetchall()
        used = {words(row[0]) for row in existing} | {words(item.title) for item in BUILTIN.values()}
        title_conflicts = {row[1] for row in rows if words(row[1]) in used}
        if title_conflicts:
            raise ValueError(f"Found duplicate existing titles: {sorted(title_conflicts)}")
        if len(existing) + len(rows) > 240:
            raise ValueError("The existing offline catalog would hide readings above its supported capacity.")
        tick = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])["tick"]
        when = utc()
        event = db.execute(
            "INSERT INTO events(tick,utc,origin,kind,summary,details) VALUES(?,?,?,?,?,?)",
            (tick, when, "admin", "library_import",
             f"Added {len(rows)} introductory readings to the local library.",
             json.dumps({"release": RELEASE, "added": len(rows), "manifest_sha256": manifest_sha})),
        ).lastrowid
        # The runtime lists the most recently inserted rows first.
        db.executemany(f"INSERT INTO library_works({COLUMNS},event_id) VALUES(?,?,?,?,?,?,?)",
                       [(*row, event) for row in reversed(rows)])
    return {"added": len(rows), "event_id": event, "activated_utc": when, "manifest_sha256": manifest_sha}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--expected-world", required=True)
    parser.add_argument("--backup-manifest", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(import_library(args.database, args.bundle, args.expected_world, args.backup_manifest), indent=2))


if __name__ == "__main__":
    main()
