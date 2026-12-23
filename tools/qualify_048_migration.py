"""Rehearse installed schema 18 through 20 and rollback on disposable replicas."""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import zipfile

from tests.support import MockProvider
from tools.mimir_accelerated import VirtualClock
from tools.preserve import capture
from yggdrasil import migrations
from yggdrasil.knowledge import LocalArchive
from yggdrasil.simulation import Simulation
from yggdrasil.store import Store


INSTALLED_SOURCE = "01e8a3d3e36b5bc5807ff3e58d41a47b91e51532"
NEW_TABLES = ("association_retrievals", "association_links", "association_revisions", "associations",
              "prospective_retrievals", "prospective_revisions", "prospective_intentions")


def fixture(path):
    with closing(Store(path, terrain_seed=48048)) as store:
        provider = MockProvider()
        sim = Simulation(store, provider, LocalArchive(store), clock=VirtualClock(), controlled=True)
        try:
            for proposal in ({"choice": "awaken", "title": "Alder", "body": "I am beginning."},
                             {"choice": "reflect", "title": "A first note", "body": "A quiet morning."},
                             {"choice": "write", "title": "A letter to myself", "body": "I saw a bird."},
                             {"choice": "idle"}):
                provider.outputs.append(proposal)
                sim.advance_to_ready()
                sim.controlled_decision()
        finally:
            sim.stop()
    with closing(sqlite3.connect(path)) as db:
        db.execute("PRAGMA foreign_keys=OFF")
        for table in NEW_TABLES:
            db.execute(f"DROP TABLE {table}")
        db.execute("DELETE FROM schema_migrations WHERE version IN (19,20)")
        db.execute("PRAGMA user_version=18")
        db.commit()
        migrations.verify(db, expected=18, full=True)


def extract_old_source(path):
    path.mkdir()
    subprocess.run(["git", "archive", "--format=tar", "-o", str(path / "source.tar"), INSTALLED_SOURCE,
                    "yggdrasil", "resident_compute"], check=True)
    with tarfile.open(path / "source.tar") as archive:
        for member in archive.getmembers():
            target = (path / member.name).resolve()
            if path.resolve() not in target.parents and target != path.resolve():
                raise RuntimeError("Source archive contains a path outside its extraction directory.")
        archive.extractall(path, filter="data")


def extract_candidate(package, path):
    path.mkdir()
    with zipfile.ZipFile(package) as archive:
        if archive.testzip():
            raise RuntimeError("Candidate package failed ZIP integrity.")
        prefix = archive.namelist()[0].split("/")[0] + "/"
        manifest = json.loads(archive.read(prefix + "release.json"))
        for name, record in manifest["files"].items():
            payload = archive.read(prefix + name)
            if hashlib.sha256(payload).hexdigest() != record["sha256"]:
                raise RuntimeError("Candidate package manifest hash mismatch: " + name)
            if name.startswith(("yggdrasil/", "resident_compute/")):
                target = path / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
    return manifest["source_commit"]


def cold_open(source_dir, database, expected):
    probe = database.parent / "cold-open.sqlite3"
    shutil.copy2(database, probe)
    command = "from yggdrasil.store import Store; from yggdrasil.migrations import version; " \
              "s=Store(__import__('sys').argv[1],create=False); " \
              "assert version(s.db)==int(__import__('sys').argv[2]); s.close()"
    completed = subprocess.run([sys.executable, "-c", command, str(probe), str(expected)],
                               cwd=source_dir, capture_output=True, text=True)
    if completed.returncode:
        raise RuntimeError(f"Schema {expected} runtime cold-open failed: {completed.stderr}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--package", type=Path, required=True)
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=False)
    source = root / "synthetic-schema18.sqlite3"
    fixture(source)
    old = root / "old-source"
    new = root / "candidate-source"
    extract_old_source(old)
    candidate_commit = extract_candidate(args.package.resolve(), new)
    baseline = capture(source, root / "baseline", operation="baseline")
    cold_open(old, root / "baseline" / "world.sqlite3", 18)
    upgraded = capture(root / "baseline" / "world.sqlite3", root / "upgraded", operation="upgrade")
    cold_open(new, root / "upgraded" / "world.sqlite3", 20)
    rollback = capture(root / "baseline" / "world.sqlite3", root / "rollback", operation="rollback")
    cold_open(old, root / "rollback" / "world.sqlite3", 18)
    repeated = capture(root / "baseline" / "world.sqlite3", root / "repeat-upgrade", operation="upgrade")
    cold_open(new, root / "repeat-upgrade" / "world.sqlite3", 20)
    comparable = lambda manifest: {name: rows for name, rows in manifest["application_tables"].items()
                                   if name != "schema_migrations"}
    if comparable(upgraded) != comparable(repeated):
        raise RuntimeError("Repeat upgrade produced different application rows.")
    summary = {"installed_source_commit": INSTALLED_SOURCE, "candidate_source_commit": candidate_commit,
               "schemas": [baseline["verified_schema"], upgraded["verified_schema"],
                           rollback["verified_schema"], repeated["verified_schema"]],
               "world_id_preserved": len({item["world_id"] for item in (baseline, upgraded, rollback, repeated)}) == 1,
               "resident_preserved": len({json.dumps(item["resident"], sort_keys=True)
                                          for item in (baseline, upgraded, rollback, repeated)}) == 1,
               "association_rows_after_upgrade": sqlite3.connect(root / "upgraded" / "world.sqlite3").execute(
                   "SELECT count(*) FROM associations").fetchone()[0],
               "event_high_water": [item["event_high_water"] for item in (baseline, upgraded, rollback, repeated)]}
    (root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
