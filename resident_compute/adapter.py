"""Versioned, identity-bound computing adapter backed by SQLite and CPython-WASI."""

from __future__ import annotations

import base64
import difflib
import hashlib
import json
import os
import re
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .runtime import Limits, RunningProgram, RuntimeBusy, SandboxUnavailable, WasiRuntime, safe_path
from .reference import ReferenceLibrary


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _hash(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _safe_path(value: str) -> str:
    try:
        return safe_path(value)
    except ValueError:
        raise AdapterError("invalid_path", "Invalid virtual path") from None


class AdapterError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class _Lease:
    def __init__(self, path: Path):
        self.handle = path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt
                if self.handle.seek(0, os.SEEK_END) == 0:
                    self.handle.write(b"0"); self.handle.flush()
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.handle.close()
            raise AdapterError("environment_busy", "Environment is open in another service") from None

    def close(self):
        self.handle.close()


@dataclass(frozen=True)
class Identity:
    installation_id: str
    world_id: str
    resident_id: str
    environment_id: str
    request_id: str
    runtime_incarnation: str | None = None


def _identifier(value: str) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}", value))


class ExecutionAdapterV1:
    contract_version = 1

    @classmethod
    def create_environment(cls, root: Path, installation_id: str, world_id: str,
                           resident_id: str, runtime: WasiRuntime | None = None,
                           limits: Limits = Limits(), *, disposable: bool = True,
                           request_id: str | None = None, runtime_incarnation: str | None = None):
        for value in (installation_id, world_id, resident_id):
            if not _identifier(value):
                raise AdapterError("invalid_identity", "Invalid synthetic identity")
        request_id = request_id or uuid.uuid4().hex
        if not _identifier(request_id):
            raise AdapterError("invalid_request", "Invalid creation request ID")
        root = Path(root).resolve()
        root.mkdir(parents=True, exist_ok=True)
        env_id = uuid.uuid5(uuid.NAMESPACE_URL, _json([str(root), installation_id, world_id,
                                                       resident_id, request_id])).hex
        path = root / f"{env_id}.sqlite3"
        if path.is_file():
            instance = cls.open_environment(root, env_id, installation_id, world_id, resident_id,
                                            runtime=runtime, limits=limits,
                                            runtime_incarnation=runtime_incarnation)
            instance.creation_receipt = instance._receipt(instance._unbound_context(request_id),
                "create_environment", {"disposable": disposable},
                lambda: {"created": True, "environment_id": env_id})
            return instance
        connection = sqlite3.connect(path, check_same_thread=False)
        try:
            connection.executescript("""
                PRAGMA foreign_keys=ON;
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=FULL;
                CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE projects(id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE,
                    created_utc TEXT NOT NULL, closed INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE directories(project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    path TEXT NOT NULL, PRIMARY KEY(project_id,path));
                CREATE TABLE files(project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    path TEXT NOT NULL, body BLOB NOT NULL, sha256 TEXT NOT NULL,
                    modified_utc TEXT NOT NULL, PRIMARY KEY(project_id,path));
                CREATE TABLE revisions(id TEXT PRIMARY KEY, project_id TEXT NOT NULL
                    REFERENCES projects(id) ON DELETE CASCADE, created_utc TEXT NOT NULL,
                    label TEXT NOT NULL, snapshot TEXT NOT NULL, sha256 TEXT NOT NULL);
                CREATE TABLE operations(request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
                    response TEXT NOT NULL);
                CREATE TABLE executions(id TEXT PRIMARY KEY, project_id TEXT NOT NULL
                    REFERENCES projects(id) ON DELETE CASCADE, entry TEXT NOT NULL,
                    started_utc TEXT NOT NULL, ended_utc TEXT, state TEXT NOT NULL,
                    output TEXT NOT NULL, usage TEXT NOT NULL);
                CREATE TABLE bookmarks(topic TEXT PRIMARY KEY, saved_utc TEXT NOT NULL);
            """)
            values = {"schema": "1", "installation_id": installation_id, "world_id": world_id,
                      "resident_id": resident_id, "environment_id": env_id,
                      "disposable": "1" if disposable else "0"}
            connection.executemany("INSERT INTO meta VALUES (?,?)", values.items())
            connection.commit()
        except BaseException:
            connection.close()
            path.unlink(missing_ok=True)
            raise
        connection.close()
        instance = cls.open_environment(root, env_id, installation_id, world_id, resident_id,
                                        runtime=runtime, limits=limits,
                                        runtime_incarnation=runtime_incarnation)
        instance.creation_receipt = instance._receipt(instance._unbound_context(request_id),
            "create_environment", {"disposable": disposable},
            lambda: {"created": True, "environment_id": env_id})
        return instance

    @classmethod
    def open_environment(cls, root: Path, environment_id: str, installation_id: str,
                         world_id: str, resident_id: str, runtime: WasiRuntime | None = None,
                         limits: Limits = Limits(), *, request_id: str | None = None,
                         runtime_incarnation: str | None = None):
        if not re.fullmatch(r"[0-9a-f]{32}", environment_id):
            raise AdapterError("invalid_identity", "Invalid environment ID")
        path = Path(root).resolve() / f"{environment_id}.sqlite3"
        if not path.is_file():
            raise AdapterError("not_found", "Environment does not exist")
        instance = cls(path, runtime, limits)
        expected = (installation_id, world_id, resident_id, environment_id)
        actual = tuple(instance.meta[key] for key in ("installation_id", "world_id", "resident_id", "environment_id"))
        if expected != actual:
            instance.close_environment()
            raise AdapterError("identity_mismatch", "Environment identity does not match")
        instance.runtime_incarnation = runtime_incarnation or uuid.uuid4().hex
        instance._recover_interrupted()
        if request_id is not None:
            instance.open_receipt = instance._receipt(instance.context(request_id, runtime_incarnation),
                "open_environment", {}, lambda: {"opened": True, "environment_id": environment_id})
        return instance

    def __init__(self, path: Path, runtime: WasiRuntime | None, limits: Limits):
        self.path = path
        self.runtime = runtime
        self.limits = limits
        self.lease = _Lease(path.with_name(path.name + ".lock"))
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS execution_sources(execution_id TEXT PRIMARY KEY
                REFERENCES executions(id) ON DELETE CASCADE, project_sha256 TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS project_activity(event_id TEXT PRIMARY KEY,
                project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                kind TEXT NOT NULL, recorded_utc TEXT NOT NULL, request_id TEXT NOT NULL,
                resident_id TEXT NOT NULL, runtime_incarnation TEXT, project_sha256 TEXT NOT NULL);
        """)
        if self.db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            self.db.close()
            self.lease.close()
            raise AdapterError("corrupt_environment", "Environment integrity check failed")
        self.meta = {row["key"]: row["value"] for row in self.db.execute("SELECT * FROM meta")}
        if self.meta.get("schema") != "1":
            self.db.close()
            self.lease.close()
            raise AdapterError("unsupported_schema", "Unsupported computing schema")
        self.runtime_incarnation = uuid.uuid4().hex
        self.lock = threading.RLock()
        self.active: dict[str, RunningProgram] = {}
        self.admission = None
        self.admission_owner = (self.meta["installation_id"], self.meta["world_id"],
                                self.meta["resident_id"], self.meta.get("runtime_incarnation", "local"))
        self.reservations: dict[str, str] = {}
        self._heartbeat_stops: dict[str, threading.Event] = {}
        self._heartbeat_threads: dict[str, threading.Thread] = {}
        self.closed = False

    def _recover_interrupted(self):
        with self.db:
            self.db.execute("UPDATE executions SET state='service_interruption',ended_utc=? "
                            "WHERE state IN ('starting','running','waiting_for_input','suspended')", (_now(),))

    def context(self, request_id: str | None = None, runtime_incarnation: str | None = None) -> Identity:
        return Identity(*(self.meta[key] for key in ("installation_id", "world_id", "resident_id", "environment_id")),
                        request_id or uuid.uuid4().hex,
                        self.runtime_incarnation if runtime_incarnation is None else runtime_incarnation)

    def _unbound_context(self, request_id: str) -> Identity:
        return Identity(*(self.meta[key] for key in ("installation_id", "world_id", "resident_id", "environment_id")),
                        request_id, None)

    def bind_runtime_incarnation(self, runtime_incarnation: str):
        if not _identifier(runtime_incarnation):
            raise AdapterError("invalid_request", "Invalid runtime incarnation")
        with self.lock:
            self.runtime_incarnation = runtime_incarnation

    def _check(self, ctx: Identity):
        if self.closed:
            raise AdapterError("closed", "Environment is closed")
        if not isinstance(ctx, Identity) or not _identifier(ctx.request_id):
            raise AdapterError("invalid_request", "Invalid request attribution")
        actual = (ctx.installation_id, ctx.world_id, ctx.resident_id, ctx.environment_id)
        expected = tuple(self.meta[key] for key in ("installation_id", "world_id", "resident_id", "environment_id"))
        if actual != expected:
            raise AdapterError("identity_mismatch", "Request identity does not match")
        if ctx.runtime_incarnation != self.runtime_incarnation:
            raise AdapterError("stale_runtime", "Request belongs to an inactive runtime incarnation")

    def _receipt(self, ctx: Identity, operation: str, args: dict, callback):
        if operation == "create_environment" and ctx.runtime_incarnation is None:
            # Creation receipt identity is stable across service restarts; it is
            # not authority to perform any subsequent computing operation.
            if self.closed or not isinstance(ctx, Identity) or not _identifier(ctx.request_id):
                raise AdapterError("invalid_request", "Invalid environment creation receipt")
        else:
            self._check(ctx)
        fingerprint = _hash(_json([operation, args, ctx.runtime_incarnation]).encode())
        with self.lock:
            try:
                row = self.db.execute("SELECT fingerprint,response FROM operations WHERE request_id=?",
                                      (ctx.request_id,)).fetchone()
                if row:
                    if row["fingerprint"] != fingerprint:
                        raise AdapterError("request_conflict", "Request ID was used with different arguments")
                    return json.loads(row["response"]) | {"replayed": True}
                with self.db:
                    payload = callback()
                    result = {"contract_version": 1, "operation": operation, "operation_id": uuid.uuid4().hex,
                              "request_id": ctx.request_id, "installation_id": ctx.installation_id,
                              "world_id": ctx.world_id, "resident_id": ctx.resident_id,
                              "environment_id": ctx.environment_id, "runtime_incarnation": ctx.runtime_incarnation,
                              **payload}
                    self.db.execute("INSERT INTO operations VALUES (?,?,?)",
                                    (ctx.request_id, fingerprint, _json(result)))
                return result
            except sqlite3.Error as exc:
                if getattr(exc, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
                    raise AdapterError("storage_unavailable", "Resident storage volume is full") from exc
                raise

    def _project(self, project_id: str):
        row = self.db.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if not row:
            raise AdapterError("not_found", "Project does not exist in this environment")
        return row

    def _files(self, project_id: str) -> dict[str, bytes]:
        files = {}
        for row in self.db.execute("SELECT path,body,sha256 FROM files WHERE project_id=? ORDER BY path", (project_id,)):
            body = bytes(row["body"])
            if _hash(body) != row["sha256"]:
                raise AdapterError("corrupt_project", "Project file checksum failed")
            files[row["path"]] = body
        return files

    def _quota(self, files: dict[str, bytes]):
        folded = [name.casefold() for name in files]
        if len(folded) != len(set(folded)):
            raise AdapterError("path_conflict", "Project paths collide on Windows")
        if (len(files) > self.limits.file_count or sum(len(body) for body in files.values()) > self.limits.storage_bytes
                or any(len(body) > self.limits.file_bytes for body in files.values())):
            raise AdapterError("storage_limit", "Project storage quota exceeded")

    def _replace_files(self, project_id: str, files: dict[str, bytes]):
        self._quota(files)
        self.db.execute("SAVEPOINT publish_project_snapshot")
        try:
            self.db.execute("DELETE FROM files WHERE project_id=?", (project_id,))
            self.db.executemany("INSERT INTO files VALUES (?,?,?,?,?)",
                                [(project_id, name, body, _hash(body), _now()) for name, body in files.items()])
        except BaseException:
            self.db.execute("ROLLBACK TO publish_project_snapshot")
            self.db.execute("RELEASE publish_project_snapshot")
            raise
        self.db.execute("RELEASE publish_project_snapshot")

    def capabilities(self, ctx: Identity):
        return self._receipt(ctx, "capabilities", {}, lambda: {
            "runtime": "cpython-wasi/3.13.15", "sandbox_available": bool(self.runtime and self.runtime.available()),
            "limits": self.limits.__dict__, "world_api": False, "interpreter_snapshots": False,
            "input_protocol": "Python input()", "reference_version": ReferenceLibrary.version})

    def create_project(self, ctx: Identity, name: str):
        if _safe_path(name) != name or "/" in name:
            raise AdapterError("invalid_path", "Project name must be one path segment")
        def action():
            if self.db.execute("SELECT count(*) FROM projects").fetchone()[0] >= 32:
                raise AdapterError("storage_limit", "Project count limit reached")
            pid = uuid.uuid4().hex
            try:
                self.db.execute("INSERT INTO projects VALUES (?,?,?,0)", (pid, name, _now()))
            except sqlite3.IntegrityError:
                raise AdapterError("already_exists", "Project name already exists") from None
            return {"project_id": pid, "name": name}
        return self._receipt(ctx, "create_project", {"name": name}, action)

    def list_projects(self, ctx: Identity):
        return self._receipt(ctx, "list_projects", {}, lambda: {"projects": [dict(row) for row in
            self.db.execute("SELECT * FROM projects ORDER BY name LIMIT 32")]})

    def open_project(self, ctx: Identity, project_id: str):
        def action():
            project=dict(self._project(project_id));files=self._list_files(project_id);project_sha256=self.project_hash(project_id)
            event_id=uuid.uuid4().hex
            self.db.execute("INSERT INTO project_activity VALUES (?,?,?,?,?,?,?,?)",
                (event_id,project_id,"voluntary_resumption",_now(),ctx.request_id,ctx.resident_id,
                 ctx.runtime_incarnation,project_sha256))
            return {"project":project,"files":files,"project_sha256":project_sha256,
                "revisions":self.db.execute("SELECT count(*) FROM revisions WHERE project_id=?",(project_id,)).fetchone()[0],
                "resumption_event_id":event_id}
        return self._receipt(ctx, "open_project", {"project_id": project_id}, action)

    def mark_project_abandoned(self,ctx:Identity,project_id:str):
        def action():
            self._project(project_id);event_id=uuid.uuid4().hex;digest=self.project_hash(project_id)
            self.db.execute("INSERT INTO project_activity VALUES (?,?,?,?,?,?,?,?)",
                (event_id,project_id,"abandoned",_now(),ctx.request_id,ctx.resident_id,ctx.runtime_incarnation,digest))
            return {"project_id":project_id,"abandoned":True,"event_id":event_id,"project_sha256":digest}
        return self._receipt(ctx,"mark_project_abandoned",{"project_id":project_id},action)

    def close_project(self, ctx: Identity, project_id: str):
        def action():
            self._project(project_id)
            self.db.execute("UPDATE projects SET closed=1 WHERE id=?", (project_id,))
            return {"project_id": project_id, "closed": True}
        return self._receipt(ctx, "close_project", {"project_id": project_id}, action)

    def create_directory(self, ctx: Identity, project_id: str, path: str):
        _safe_path(path)
        def action():
            self._project(project_id)
            parts = path.split("/")
            for index in range(1, len(parts) + 1):
                self.db.execute("INSERT OR IGNORE INTO directories VALUES (?,?)",
                                (project_id, "/".join(parts[:index])))
            return {"project_id": project_id, "path": path}
        return self._receipt(ctx, "create_directory", {"project_id": project_id, "path": path}, action)

    def _list_files(self, project_id: str):
        self._project(project_id)
        self._files(project_id)
        return [dict(row) for row in self.db.execute(
            "SELECT path,sha256,length(body) AS bytes,modified_utc FROM files WHERE project_id=? ORDER BY path LIMIT ?",
            (project_id, self.limits.file_count))]

    def list_files(self, ctx: Identity, project_id: str):
        return self._receipt(ctx, "list_files", {"project_id": project_id}, lambda: {
            "project_id": project_id, "files": self._list_files(project_id),
            "directories": [row[0] for row in self.db.execute(
                "SELECT path FROM directories WHERE project_id=? ORDER BY path", (project_id,))]})

    def read_file(self, ctx: Identity, project_id: str, path: str, *, start_line: int = 1,
                  end_line: int | None = None, budget: int = 4096):
        _safe_path(path)
        if type(start_line) is not int or start_line < 1 or (end_line is not None and
                (type(end_line) is not int or end_line < start_line)) or not 1 <= budget <= 8192:
            raise AdapterError("invalid_range", "Invalid excerpt range")
        def action():
            self._project(project_id)
            row = self.db.execute("SELECT body,sha256 FROM files WHERE project_id=? AND path=?",
                                  (project_id, path)).fetchone()
            if not row:
                raise AdapterError("not_found", "File does not exist")
            if _hash(bytes(row["body"])) != row["sha256"]:
                raise AdapterError("corrupt_project", "Project file checksum failed")
            try:
                lines = bytes(row["body"]).decode("utf-8").splitlines(keepends=True)
            except UnicodeError:
                raise AdapterError("binary_file", "Use export_file for binary content") from None
            text = "".join(lines[start_line - 1:end_line])
            encoded = text.encode("utf-8")
            excerpt = encoded[:budget].decode("utf-8", errors="ignore")
            return {"project_id": project_id, "path": path, "sha256": row["sha256"],
                    "start_line": start_line, "end_line": min(end_line or len(lines), len(lines)),
                    "total_lines": len(lines), "text": excerpt, "truncated": len(encoded) > budget}
        return self._receipt(ctx, "read_file", {"project_id": project_id, "path": path,
            "start_line": start_line, "end_line": end_line, "budget": budget}, action)

    def write_file(self, ctx: Identity, project_id: str, path: str, text: str,
                   *, expected_sha256: str | None = None):
        _safe_path(path)
        if not isinstance(text, str):
            raise AdapterError("invalid_content", "Expected UTF-8 text")
        body = text.encode("utf-8")
        if len(body) > self.limits.file_bytes:
            raise AdapterError("storage_limit", "File size limit exceeded")
        def action():
            self._project(project_id)
            files = self._files(project_id)
            old = files.get(path)
            if expected_sha256 is not None and ("" if old is None else _hash(old)) != expected_sha256:
                raise AdapterError("revision_mismatch", "File content changed")
            files[path] = body
            self._quota(files)
            self.db.execute("INSERT INTO files VALUES (?,?,?,?,?) ON CONFLICT(project_id,path) "
                            "DO UPDATE SET body=excluded.body,sha256=excluded.sha256,modified_utc=excluded.modified_utc",
                            (project_id, path, body, _hash(body), _now()))
            return {"project_id": project_id, "path": path, "sha256": _hash(body), "bytes": len(body)}
        return self._receipt(ctx, "write_file", {"project_id": project_id, "path": path,
            "text": text, "expected_sha256": expected_sha256}, action)

    def edit_file(self, ctx: Identity, project_id: str, path: str, expected_sha256: str,
                  start_line: int, end_line: int, replacement: str):
        _safe_path(path)
        if (type(start_line) is not int or type(end_line) is not int or start_line < 1
                or end_line < start_line - 1 or not isinstance(replacement, str)):
            raise AdapterError("invalid_range", "Invalid replacement range")
        def action():
            self._project(project_id)
            row = self.db.execute("SELECT body,sha256 FROM files WHERE project_id=? AND path=?",
                                  (project_id, path)).fetchone()
            if not row:
                raise AdapterError("not_found", "File does not exist")
            if _hash(bytes(row["body"])) != row["sha256"]:
                raise AdapterError("corrupt_project", "Project file checksum failed")
            if row["sha256"] != expected_sha256:
                raise AdapterError("revision_mismatch", "File content changed")
            lines = bytes(row["body"]).decode("utf-8").splitlines(keepends=True)
            if start_line > len(lines) + 1 or end_line > len(lines):
                raise AdapterError("invalid_range", "Replacement is outside the file")
            body = ("".join(lines[:start_line - 1]) + replacement + "".join(lines[end_line:])).encode()
            files = self._files(project_id) | {path: body}
            self._quota(files)
            self.db.execute("UPDATE files SET body=?,sha256=?,modified_utc=? WHERE project_id=? AND path=?",
                            (body, _hash(body), _now(), project_id, path))
            return {"project_id": project_id, "path": path, "sha256": _hash(body), "bytes": len(body)}
        return self._receipt(ctx, "edit_file", {"project_id": project_id, "path": path,
            "expected_sha256": expected_sha256, "start_line": start_line,
            "end_line": end_line, "replacement": replacement}, action)

    def rename_file(self, ctx: Identity, project_id: str, source: str, destination: str):
        _safe_path(source); _safe_path(destination)
        def action():
            self._project(project_id)
            files = self._files(project_id)
            if source in files:
                files[destination] = files.pop(source)
                self._quota(files)
            row = self.db.execute("SELECT 1 FROM files WHERE project_id=? AND path=?", (project_id, source)).fetchone()
            if not row:
                raise AdapterError("not_found", "Source file does not exist")
            if self.db.execute("SELECT 1 FROM files WHERE project_id=? AND path=?", (project_id, destination)).fetchone():
                raise AdapterError("already_exists", "Destination exists")
            self.db.execute("UPDATE files SET path=?,modified_utc=? WHERE project_id=? AND path=?",
                            (destination, _now(), project_id, source))
            return {"project_id": project_id, "path": destination}
        return self._receipt(ctx, "rename_file", {"project_id": project_id,
            "source": source, "destination": destination}, action)

    def delete_file(self, ctx: Identity, project_id: str, path: str, expected_sha256: str):
        _safe_path(path)
        def action():
            self._project(project_id)
            row = self.db.execute("SELECT body,sha256 FROM files WHERE project_id=? AND path=?",
                                  (project_id, path)).fetchone()
            if not row:
                raise AdapterError("not_found", "File does not exist")
            if _hash(bytes(row["body"])) != row["sha256"]:
                raise AdapterError("corrupt_project", "Project file checksum failed")
            if row["sha256"] != expected_sha256:
                raise AdapterError("revision_mismatch", "File content changed")
            self.db.execute("DELETE FROM files WHERE project_id=? AND path=?", (project_id, path))
            return {"project_id": project_id, "path": path, "deleted": True}
        return self._receipt(ctx, "delete_file", {"project_id": project_id, "path": path,
            "expected_sha256": expected_sha256}, action)

    def export_file(self, ctx: Identity, project_id: str, path: str):
        _safe_path(path)
        def action():
            self._project(project_id)
            row = self.db.execute("SELECT body,sha256 FROM files WHERE project_id=? AND path=?",
                                  (project_id, path)).fetchone()
            if not row:
                raise AdapterError("not_found", "File does not exist")
            if len(row["body"]) > 8192:
                raise AdapterError("result_limit", "Export this file in bounded chunks")
            if _hash(bytes(row["body"])) != row["sha256"]:
                raise AdapterError("corrupt_project", "Project file checksum failed")
            return {"project_id": project_id, "path": path, "base64": base64.b64encode(row["body"]).decode(),
                    "sha256": row["sha256"], "auto_execute": False}
        return self._receipt(ctx, "export_file", {"project_id": project_id, "path": path}, action)

    def import_file(self, ctx: Identity, project_id: str, path: str, base64_data: str,
                    expected_sha256: str | None = None):
        _safe_path(path)
        try:
            body = base64.b64decode(base64_data, validate=True)
        except ValueError:
            raise AdapterError("invalid_content", "Invalid import encoding") from None
        if len(body) > 8192:
            raise AdapterError("result_limit", "Import must be at most 8192 bytes")
        def action():
            self._project(project_id)
            files = self._files(project_id)
            old = files.get(path)
            if expected_sha256 is not None and ("" if old is None else _hash(old)) != expected_sha256:
                raise AdapterError("revision_mismatch", "File content changed")
            files[path] = body
            self._quota(files)
            self.db.execute("INSERT INTO files VALUES (?,?,?,?,?) ON CONFLICT(project_id,path) "
                            "DO UPDATE SET body=excluded.body,sha256=excluded.sha256,modified_utc=excluded.modified_utc",
                            (project_id, path, body, _hash(body), _now()))
            return {"project_id": project_id, "path": path, "sha256": _hash(body), "auto_execute": False}
        return self._receipt(ctx, "import_file", {"project_id": project_id, "path": path,
            "base64": base64_data, "expected_sha256": expected_sha256}, action)

    def save_revision(self, ctx: Identity, project_id: str, label: str = ""):
        if not isinstance(label, str) or len(label) > 80:
            raise AdapterError("invalid_label", "Revision label is too long")
        def action():
            self._project(project_id)
            files = self._files(project_id)
            snapshot = {name: base64.b64encode(body).decode() for name, body in files.items()}
            raw = _json(snapshot)
            count, used = self.db.execute("SELECT count(*),coalesce(sum(length(snapshot)),0) FROM revisions "
                                          "WHERE project_id=?", (project_id,)).fetchone()
            if count >= 32 or used + len(raw.encode()) > self.limits.history_bytes:
                raise AdapterError("storage_limit", "Revision history quota exceeded")
            rid = uuid.uuid4().hex
            self.db.execute("INSERT INTO revisions VALUES (?,?,?,?,?,?)",
                            (rid, project_id, _now(), label, raw, _hash(raw.encode())))
            return {"project_id": project_id, "revision_id": rid, "sha256": _hash(raw.encode()),
                    "file_count": len(files)}
        return self._receipt(ctx, "save_revision", {"project_id": project_id, "label": label}, action)

    def list_revisions(self, ctx: Identity, project_id: str):
        def action():
            self._project(project_id)
            return {"project_id": project_id, "revisions": [dict(row) for row in self.db.execute(
                "SELECT id,created_utc,label,sha256 FROM revisions WHERE project_id=? ORDER BY created_utc,id LIMIT 100",
                (project_id,))]}
        return self._receipt(ctx, "list_revisions", {"project_id": project_id}, action)

    def _revision(self, project_id: str, revision_id: str) -> dict[str, bytes]:
        row = self.db.execute("SELECT snapshot,sha256 FROM revisions WHERE project_id=? AND id=?",
                              (project_id, revision_id)).fetchone()
        if not row:
            raise AdapterError("not_found", "Revision does not exist")
        if _hash(row["snapshot"].encode()) != row["sha256"]:
            raise AdapterError("corrupt_revision", "Revision checksum failed")
        try:
            return {name: base64.b64decode(body, validate=True) for name, body in json.loads(row["snapshot"]).items()}
        except (ValueError, TypeError, AttributeError):
            raise AdapterError("corrupt_revision", "Revision contents are invalid") from None

    def compare_revisions(self, ctx: Identity, project_id: str, older_id: str, newer_id: str,
                          *, path: str, budget: int = 8192):
        _safe_path(path)
        if not 256 <= budget <= 8192:
            raise AdapterError("result_limit", "Invalid diff budget")
        def action():
            old = self._revision(project_id, older_id).get(path, b"").decode("utf-8", errors="replace")
            new = self._revision(project_id, newer_id).get(path, b"").decode("utf-8", errors="replace")
            diff = "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                                 fromfile=older_id, tofile=newer_id))
            return {"project_id": project_id, "path": path, "diff": diff[:budget],
                    "truncated": len(diff) > budget}
        return self._receipt(ctx, "compare_revisions", {"project_id": project_id, "older_id": older_id,
            "newer_id": newer_id, "path": path, "budget": budget}, action)

    def restore_revision(self, ctx: Identity, project_id: str, revision_id: str,
                         *, expected_current_sha256: str):
        def action():
            self._project(project_id)
            current = self._files(project_id)
            current_hash = _hash(_json({name: base64.b64encode(body).decode() for name, body in current.items()}).encode())
            if current_hash != expected_current_sha256:
                raise AdapterError("revision_mismatch", "Project files changed")
            files = self._revision(project_id, revision_id)
            self._replace_files(project_id, files)
            return {"project_id": project_id, "revision_id": revision_id, "restored": True,
                    "sha256": _hash(_json({name: base64.b64encode(body).decode() for name, body in files.items()}).encode())}
        return self._receipt(ctx, "restore_revision", {"project_id": project_id, "revision_id": revision_id,
            "expected_current_sha256": expected_current_sha256}, action)

    def project_hash(self, project_id: str) -> str:
        with self.lock:
            files = self._files(project_id)
            return _hash(_json({name: base64.b64encode(body).decode() for name, body in files.items()}).encode())

    def configure_admission(self, admission, *, installation_id=None, world_id=None,
                            resident_id=None, runtime_incarnation=None):
        """Attach the shared host ledger before any execution starts."""
        if self.active:
            raise AdapterError("service_busy", "Admission cannot change while programs are active")
        self.admission = admission
        self.admission_owner = (installation_id or self.meta["installation_id"],
            world_id or self.meta["world_id"], resident_id or self.meta["resident_id"],
            runtime_incarnation or "local")

    def execute(self, ctx: Identity, project_id: str, entry: str, *, wait_kind="resident_inference"):
        _safe_path(entry)
        if wait_kind not in {"resident_inference", "owner_interaction"}:
            raise AdapterError("invalid_wait_kind", "Execution wait kind is not supported")
        return self._receipt(ctx, "execute", {"project_id": project_id, "entry": entry, "wait_kind":wait_kind},
                             lambda: self._start_execution(project_id, entry, wait_kind=wait_kind))

    def _start_execution(self, project_id: str, entry: str, *, wait_kind="resident_inference"):
        self._project(project_id)
        if len(self.active) >= self.limits.concurrent_programs:
            raise AdapterError("concurrency_limit", "Concurrent execution limit reached")
        if any(self.db.execute("SELECT project_id FROM executions WHERE id=?", (eid,)).fetchone()[0] == project_id
               for eid in self.active):
            raise AdapterError("project_busy", "Project already has a running program")
        if self.runtime is None or not self.runtime.available():
            raise AdapterError("sandbox_unavailable", "Pinned WASI runtime is unavailable")
        files = self._files(project_id)
        if entry not in files or not entry.endswith(".py"):
            raise AdapterError("invalid_entry", "Choose an existing Python source file")
        eid = uuid.uuid4().hex
        reservation = None
        if self.admission is not None:
            installation, world, resident, incarnation = self.admission_owner
            reservation = self.admission.admit(installation, world, resident, incarnation)
        try:
            program = self.runtime.start(files, entry, eid, wait_kind=wait_kind)
        except SandboxUnavailable:
            if reservation: self.admission.release(reservation, incarnation)
            raise AdapterError("sandbox_unavailable", "Pinned WASI runtime is unavailable") from None
        except RuntimeBusy:
            if reservation: self.admission.release(reservation, incarnation)
            raise AdapterError("concurrency_limit", "Concurrent runtime limit reached") from None
        except OSError:
            if reservation: self.admission.release(reservation, incarnation)
            raise AdapterError("sandbox_unavailable", "The WASI supervisor could not start") from None
        except BaseException:
            if reservation: self.admission.release(reservation, incarnation)
            raise
        self.active[eid] = program
        if reservation:
            self.reservations[eid] = reservation
            stop = threading.Event()
            self._heartbeat_stops[eid] = stop
            interval = max(1.0, self.admission.stale_after / 3.0)
            thread = threading.Thread(target=self._heartbeat_loop,
                args=(eid,reservation,incarnation,interval,stop),name="compute-admission-heartbeat",daemon=True)
            self._heartbeat_threads[eid] = thread
            thread.start()
        self.db.execute("INSERT INTO executions VALUES (?,?,?,?,NULL,'starting','[]','{}')",
                        (eid, project_id, entry, _now()))
        self.db.execute("INSERT INTO execution_sources VALUES (?,?)",(eid,self.project_hash(project_id)))
        return {"project_id": project_id, "execution_id": eid, "state": "starting"}

    def _heartbeat_loop(self, execution_id, reservation, incarnation, interval, stop):
        while not stop.wait(interval):
            try:
                self.admission.heartbeat(reservation,incarnation)
            except AdapterError:
                # Keep reservation failure visible to supervisor; do not silently
                # admit new work when ownership could not be refreshed.
                self._heartbeat_stops[execution_id].set()
                return

    def _release_admission(self, execution_id):
        stop = self._heartbeat_stops.pop(execution_id,None)
        thread = self._heartbeat_threads.pop(execution_id,None)
        if stop: stop.set()
        if thread and thread is not threading.current_thread(): thread.join(timeout=2)
        reservation = self.reservations.pop(execution_id,None)
        if reservation and self.admission:
            self.admission.release(reservation,self.admission_owner[3])

    def _execution(self, execution_id: str):
        row = self.db.execute("SELECT * FROM executions WHERE id=?", (execution_id,)).fetchone()
        if not row:
            raise AdapterError("not_found", "Execution does not exist in this environment")
        return row

    def _refresh(self, execution_id: str):
        row = self._execution(execution_id)
        program = self.active.get(execution_id)
        if not program:
            return row["state"]
        state = program.poll()
        terminal = state not in {"starting", "running", "waiting_for_input", "suspended"}
        if terminal:
            program.drain()
            state = program.poll()
            try:
                if state not in {"output_limit", "storage_limit"}:
                    files = program.files()
                    self._replace_files(row["project_id"], files)
            except (ValueError, AdapterError):
                state = "storage_limit"
            except sqlite3.Error as exc:
                state = "snapshot_failure"
                failure = str(exc).replace("\r", " ").replace("\n", " ")[:160]
            else:
                failure = None
            events = _json(program.events)
            program.close()
            usage = program.usage()
            if state == "snapshot_failure":
                usage["snapshot_failure"] = failure
            self.db.execute("UPDATE executions SET state=?,ended_utc=?,output=?,usage=? WHERE id=?",
                            (state, _now(), events, _json(usage), execution_id))
            self.active.pop(execution_id, None)
            self._release_admission(execution_id)
        else:
            self.db.execute("UPDATE executions SET state=? WHERE id=?", (state, execution_id))
        return state

    def inspect_execution(self, ctx: Identity, execution_id: str):
        def action():
            state = self._refresh(execution_id)
            row = self._execution(execution_id)
            program=self.active.get(execution_id)
            return {"execution_id": execution_id, "project_id": row["project_id"], "state": state,
                    "started_utc": row["started_utc"], "ended_utc": row["ended_utc"],
                    "usage": program.usage() if program else json.loads(row["usage"])}
        return self._receipt(ctx, "inspect_execution", {"execution_id": execution_id}, action)

    def read_output(self, ctx: Identity, execution_id: str, *, after: int = 0, budget: int = 4096):
        if type(after) is not int or after < 0 or not 1024 <= budget <= self.limits.output_bytes:
            raise AdapterError("invalid_range", "Invalid output cursor or budget")
        def action():
            self._refresh(execution_id)
            program = self.active.get(execution_id)
            if program:
                result = program.output(after, budget)
            else:
                events = json.loads(self._execution(execution_id)["output"])
                selected, size = [], 0
                for event in events:
                    if event["sequence"] <= after:
                        continue
                    length = len(event["text"].encode("utf-8"))
                    if size + length > budget:
                        break
                    selected.append(event); size += length
                next_cursor = selected[-1]["sequence"] if selected else after
                result = {"events": selected, "next": next_cursor,
                          "more": bool(events and events[-1]["sequence"] > next_cursor)}
            return {"execution_id": execution_id, **result}
        return self._receipt(ctx, "read_output", {"execution_id": execution_id,
            "after": after, "budget": budget}, action)

    def supply_input(self, ctx: Identity, execution_id: str, value: str):
        def action():
            state = self._refresh(execution_id)
            if state != "waiting_for_input":
                raise AdapterError("not_waiting", "Program is not waiting for Python input()")
            try:
                self.active[execution_id].supply_input(value)
            except ValueError as exc:
                state = self._refresh(execution_id)
                raise AdapterError("not_waiting", f"Program stopped accepting input ({state})") from exc
            return {"execution_id": execution_id, "accepted": True}
        return self._receipt(ctx, "supply_input", {"execution_id": execution_id, "value": value}, action)

    def suspend_program(self, ctx: Identity, execution_id: str):
        def action():
            state=self._refresh(execution_id)
            if state not in {"waiting_for_input","running"}:raise AdapterError("not_suspendable","Program must be running or waiting for input")
            try:self.active[execution_id].suspend()
            except (ValueError,OSError) as exc:raise AdapterError("suspend_failed",str(exc)) from None
            return {"execution_id":execution_id,"state":"suspended","mode":"supervised_process_suspension"}
        return self._receipt(ctx,"suspend_program",{"execution_id":execution_id},action)

    def resume_suspended_program(self, ctx: Identity, execution_id: str, *, wait_kind=None):
        if wait_kind is not None and wait_kind not in {"resident_inference","owner_interaction"}:
            raise AdapterError("invalid_wait_kind","Resume wait kind is not supported")
        def action():
            state=self._refresh(execution_id)
            if state!="suspended":raise AdapterError("not_suspended","Program is not explicitly suspended")
            try:self.active[execution_id].resume_suspension(wait_kind)
            except (ValueError,OSError) as exc:raise AdapterError("resume_failed",str(exc)) from None
            state=self.active[execution_id].poll()
            return {"execution_id":execution_id,"state":state,"wait_kind":self.active[execution_id].wait_kind}
        return self._receipt(ctx,"resume_suspended_program",{"execution_id":execution_id,"wait_kind":wait_kind},action)

    def terminate(self, ctx: Identity, execution_id: str, *, actor: str = "user"):
        if actor not in {"user", "resident"}:
            raise AdapterError("invalid_actor", "Unknown cancellation actor")
        def action():
            self._execution(execution_id)
            program = self.active.get(execution_id)
            if program:
                program.terminate("user_cancelled" if actor == "user" else "resident_cancelled")
                state = self._refresh(execution_id)
            else:
                state = self._execution(execution_id)["state"]
            return {"execution_id": execution_id, "state": state}
        return self._receipt(ctx, "terminate", {"execution_id": execution_id, "actor": actor}, action)

    def interrupt(self, ctx: Identity, execution_id: str, *, actor: str = "user"):
        if actor not in {"user", "resident"}:
            raise AdapterError("invalid_actor", "Unknown cancellation actor")
        def action():
            self._execution(execution_id)
            program = self.active.get(execution_id)
            if program:
                program.terminate("user_cancelled" if actor == "user" else "resident_cancelled")
            return {"execution_id": execution_id, "state": self._refresh(execution_id)}
        return self._receipt(ctx, "interrupt", {"execution_id": execution_id, "actor": actor}, action)

    def resource_usage(self, ctx: Identity, execution_id: str):
        def action():
            state = self._refresh(execution_id)
            program = self.active.get(execution_id)
            return {"execution_id": execution_id, "state": state,
                    "usage": program.usage() if program else json.loads(self._execution(execution_id)["usage"])}
        return self._receipt(ctx, "resource_usage", {"execution_id": execution_id}, action)

    def save_program_state(self, ctx: Identity, project_id: str, path: str):
        _safe_path(path)
        def action():
            files = self._files(project_id)
            if path not in files:
                raise AdapterError("not_found", "Game-authored save file does not exist")
            snapshot = _json({name: base64.b64encode(body).decode() for name, body in files.items()})
            count, used = self.db.execute("SELECT count(*),coalesce(sum(length(snapshot)),0) FROM revisions "
                                          "WHERE project_id=?", (project_id,)).fetchone()
            if count >= 32 or used + len(snapshot.encode()) > self.limits.history_bytes:
                raise AdapterError("storage_limit", "Revision history quota exceeded")
            rid = uuid.uuid4().hex
            self.db.execute("INSERT INTO revisions VALUES (?,?,?,?,?,?)",
                            (rid, project_id, _now(), f"save:{path}", snapshot, _hash(snapshot.encode())))
            return {"project_id": project_id, "path": path, "revision_id": rid,
                    "kind": "game_authored_file"}
        return self._receipt(ctx, "save_program_state", {"project_id": project_id, "path": path}, action)

    def resume_program_state(self, ctx: Identity, project_id: str, entry: str, state_path: str):
        _safe_path(state_path)
        _safe_path(entry)
        def action():
            if state_path not in self._files(project_id):
                raise AdapterError("not_found", "Game-authored state file does not exist")
            return {**self._start_execution(project_id, entry), "state_path": state_path,
                    "kind": "game_authored_file"}
        return self._receipt(ctx, "resume_program_state", {"project_id": project_id,
            "entry": entry, "state_path": state_path}, action)

    def list_reference_topics(self, ctx: Identity):
        return self._receipt(ctx, "list_reference_topics", {}, lambda: {
            "version": ReferenceLibrary.version, "topics": ReferenceLibrary.topics()})

    def search_reference(self, ctx: Identity, keyword: str):
        def action():
            try:
                matches = ReferenceLibrary.search(keyword)
            except ValueError:
                raise AdapterError("invalid_search", "Search term must be 1 to 80 characters") from None
            return {"version": ReferenceLibrary.version, "matches": matches}
        return self._receipt(ctx, "search_reference", {"keyword": keyword}, action)

    def get_reference(self, ctx: Identity, topic: str):
        def action():
            try:
                reference = ReferenceLibrary.get(topic)
            except ValueError:
                raise AdapterError("not_found", "Reference topic does not exist") from None
            return {"version": ReferenceLibrary.version, "reference": reference}
        return self._receipt(ctx, "get_reference", {"topic": topic}, action)

    def bookmark_reference(self, ctx: Identity, topic: str):
        def action():
            try:
                ReferenceLibrary.get(topic)
            except ValueError:
                raise AdapterError("not_found", "Reference topic does not exist") from None
            self.db.execute("INSERT OR IGNORE INTO bookmarks VALUES (?,?)", (topic, _now()))
            return {"topic": topic, "bookmarked": True}
        return self._receipt(ctx, "bookmark_reference", {"topic": topic}, action)

    def list_bookmarks(self, ctx: Identity):
        return self._receipt(ctx, "list_bookmarks", {}, lambda: {
            "topics": [row[0] for row in self.db.execute("SELECT topic FROM bookmarks ORDER BY topic LIMIT 32")]})

    def close_environment(self, ctx: Identity | None = None):
        if self.closed:
            return
        with self.lock:
            receipt = (self._receipt(ctx, "close_environment", {},
                                     lambda: {"environment_id": self.meta["environment_id"], "closed": True})
                       if ctx is not None else None)
            for execution_id, program in list(self.active.items()):
                program.terminate("service_interruption")
                self._refresh(execution_id)
            self.db.close()
            self.lease.close()
            self.closed = True
            return receipt

    def destroy_disposable_environment(self, ctx: Identity | None = None):
        if self.meta["disposable"] != "1":
            raise AdapterError("preservation_required", "Only disposable environments may be destroyed")
        receipt = (self._receipt(ctx, "destroy_disposable_environment", {},
                                 lambda: {"environment_id": self.meta["environment_id"], "destroyed": True})
                   if ctx is not None and not self.closed else None)
        self.close_environment()
        for suffix in ("", "-wal", "-shm", ".lock"):
            self.path.with_name(self.path.name + suffix).unlink(missing_ok=True)
        return receipt
