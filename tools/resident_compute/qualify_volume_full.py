"""Exercise SQLite snapshot publication on a disposable, mounted 64 MiB VHDX."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from resident_compute.adapter import AdapterError, ExecutionAdapterV1


class CompletedWorker:
    events = []

    def poll(self):
        return "completed"

    def drain(self):
        pass

    def files(self):
        return {"main.py": b"# unpublished replacement\n" + b"x" * (128 * 1024)}

    def close(self):
        pass

    def terminate(self, _reason):
        pass

    def usage(self):
        return {"active_seconds": 0.1}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mount", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    mount = args.mount.resolve(strict=True)
    capacity = shutil.disk_usage(mount)
    if not 60 * 1024 * 1024 <= capacity.total <= 70 * 1024 * 1024:
        raise RuntimeError(f"Refusing to fill a volume of {capacity.total} bytes")
    existing = {item.name for item in mount.iterdir()}
    if any(not name.startswith("synthetic-environment") for name in existing):
        raise RuntimeError("The disposable mount contains unexpected data")
    if not args.run_id.isalnum() or len(args.run_id) > 32:
        raise RuntimeError("Run ID must be a short alphanumeric value")
    environment = mount / ("synthetic-environment-" + args.run_id)
    if environment.exists():
        raise RuntimeError("Run ID has already been used")
    filler = mount / "capacity-filler.bin"
    adapter = None
    report = {"contract": "YGG-046-06C-REAL-VOLUME-FULL-1", "synthetic": True,
              "volume_total_bytes": capacity.total, "volume_free_initial_bytes": capacity.free}
    try:
        adapter = ExecutionAdapterV1.create_environment(
            environment, "synthetic-installation", "synthetic-world", "synthetic-resident")
        identity = adapter.meta["environment_id"]
        project = adapter.create_project(adapter.context(), "last-valid-project")["project_id"]
        original = adapter.write_file(adapter.context(), project, "main.py", "print('previous valid')\n")
        revision = adapter.save_revision(adapter.context(), project, "previous valid")["revision_id"]
        execution = "synthetic-volume-full-publication"
        with adapter.db:
            adapter.db.execute("INSERT INTO executions VALUES (?,?,?,?,?,?,?,?)",
                (execution, project, "main.py", "2026-01-01T00:00:00Z", None, "running", "[]", "{}"))
        adapter.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        adapter.active[execution] = CompletedWorker()
        written = 0
        with filler.open("wb", buffering=0) as stream:
            for chunk_size in (1024 * 1024, 4096, 512, 1):
                block = b"x" * chunk_size
                while True:
                    try:
                        stream.write(block)
                        stream.flush()
                        written += len(block)
                    except OSError as exc:
                        report["filler_error"] = {"type": type(exc).__name__,
                                                  "winerror": getattr(exc, "winerror", None),
                                                  "errno": exc.errno, "message": str(exc)[:160]}
                        break
        report["filler_bytes_written"] = written
        report["volume_free_at_attempt_bytes"] = shutil.disk_usage(mount).free
        if "filler_error" not in report:
            raise RuntimeError("The disposable VHDX never reported full")
        try:
            state = adapter.inspect_execution(adapter.context(), execution)
            report["publication_result"] = {"kind": "receipt", "state": state["state"],
                                            "usage": state["usage"]}
        except (OSError, sqlite3.Error, RuntimeError, AdapterError) as exc:
            report["publication_result"] = {"kind": "error", "type": type(exc).__name__,
                                            "code": getattr(exc, "code", None),
                                            "message": str(exc)[:160]}
        filler.unlink()
        report["volume_free_after_release_bytes"] = shutil.disk_usage(mount).free
        try:
            adapter.close_environment()
        except (OSError, sqlite3.Error) as exc:
            report["close_error"] = f"{type(exc).__name__}: {exc}"[:160]
        adapter = None
        recovered = ExecutionAdapterV1.open_environment(
            environment, identity, "synthetic-installation", "synthetic-world", "synthetic-resident")
        try:
            recovered_file = recovered.read_file(recovered.context(), project, "main.py")
            report["last_valid_file_preserved"] = recovered_file["sha256"] == original["sha256"]
            report["last_valid_revision_readable"] = bool(recovered.compare_revisions(
                recovered.context(), project, revision, revision, path="main.py")["diff"] == "")
            report["sqlite_integrity_check"] = recovered.db.execute("PRAGMA integrity_check").fetchone()[0]
            report["execution_state_after_restart"] = recovered.inspect_execution(
                recovered.context(), execution)["state"]
            post_recovery = recovered.write_file(
                recovered.context(), project, "after-recovery.txt", "storage is writable again\n")
            report["write_after_recovery"] = {"success": True, "path": post_recovery["path"],
                                              "sha256": post_recovery["sha256"]}
            revision_after = recovered.save_revision(
                recovered.context(), project, "write after volume recovery")["revision_id"]
            report["revision_after_recovery"] = revision_after
            final_read = recovered.read_file(recovered.context(), project, "after-recovery.txt")
            report["read_after_recovery"] = final_read["text"] == "storage is writable again\n"
            report["sqlite_integrity_after_write"] = recovered.db.execute(
                "PRAGMA integrity_check").fetchone()[0]
        finally:
            recovered.close_environment()
        report["restart_recovered"] = True
        if (report["volume_free_at_attempt_bytes"] != 0
                or report["publication_result"].get("code") != "storage_unavailable"
                or not report["last_valid_file_preserved"]
                or not report["last_valid_revision_readable"]
                or report["sqlite_integrity_check"] != "ok"
                or not report["write_after_recovery"]["success"]
                or not report["read_after_recovery"]
                or report["sqlite_integrity_after_write"] != "ok"):
            raise RuntimeError("Volume-full publication qualification failed")
    finally:
        if filler.exists():
            filler.unlink()
        if adapter is not None:
            adapter.close_environment()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
