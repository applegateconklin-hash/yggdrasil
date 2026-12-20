"""Persistent host admission policy and resource reservations for YGGDRASIL.

The database records YGGDRASIL-owned reservations only. It cannot reserve RAM
from Windows or coordinate unrelated Ollama clients. Measured process RSS is
monitoring data; admission is based on conservative per-worker reservations,
available host RAM, the configured aggregate budget, and the running-world cap.
"""
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import uuid

import psutil


MIB = 1024 * 1024
GIB = 1024 * MIB
DEFAULT_POLICY = {
    "version": 1,
    "max_running_worlds": 3,
    "world_memory_budget_bytes": 16 * GIB,
    "reservation_per_world_bytes": 1024 * MIB,
    "minimum_available_bytes": 16 * GIB,
    "max_inference_concurrency": 1,
    "inference_queue_limit": 64,
    "aging_seconds": 15,
    "class_priorities": {"permanent": 60, "test": 20, "test_lab": 0},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS policy(id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS priority_overrides(
  world TEXT PRIMARY KEY, priority INTEGER NOT NULL, updated_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reservations(
  id TEXT PRIMARY KEY, world TEXT NOT NULL, classification TEXT NOT NULL,
  owner_type TEXT NOT NULL, owner_pid INTEGER NOT NULL, owner_created REAL NOT NULL,
  process_pid INTEGER, process_created REAL, runtime TEXT, reserved_bytes INTEGER NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('admitting','active','unverified')),
  created_utc TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_reservation_per_world
ON reservations(world) WHERE state IN ('admitting','active','unverified');
"""


class AdmissionRefused(RuntimeError):
    def __init__(self, code, message, measurements=None):
        super().__init__(message)
        self.code = code
        self.measurements = measurements or {}


class ResourceGovernance:
    def __init__(self, path, *, telemetry=psutil, clock=None):
        self.path = Path(path).absolute()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.resolve() != self.path:
            raise RuntimeError("Resource policy storage cannot be redirected.")
        self.telemetry = telemetry
        self.clock = clock or (lambda: datetime.now(timezone.utc).isoformat())
        with closing(self.connect()) as db, db:
            db.executescript(SCHEMA)
            db.execute("INSERT OR IGNORE INTO policy VALUES(1,?)",
                       (json.dumps(DEFAULT_POLICY, sort_keys=True),))

    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @staticmethod
    def validate(policy):
        required = set(DEFAULT_POLICY)
        if not isinstance(policy, dict) or set(policy) != required or policy.get("version") != 1:
            raise ValueError("Resource policy must be a complete version 1 document.")
        ranges = {
            "max_running_worlds": (1, 32),
            "world_memory_budget_bytes": (512 * MIB, 256 * GIB),
            "reservation_per_world_bytes": (128 * MIB, 32 * GIB),
            "minimum_available_bytes": (1 * GIB, 96 * GIB),
            "max_inference_concurrency": (1, 4),
            "inference_queue_limit": (1, 256),
            "aging_seconds": (1, 3600),
        }
        for key, (low, high) in ranges.items():
            value = policy[key]
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"{key} must be an integer from {low} through {high}.")
        if policy["max_inference_concurrency"] != 1:
            raise ValueError("The shared Ollama broker currently supports exactly one active inference request.")
        priorities = policy["class_priorities"]
        if (not isinstance(priorities, dict) or set(priorities) != {"permanent", "test", "test_lab"}
                or any(type(v) is not int or not -1000 <= v <= 1000 for v in priorities.values())):
            raise ValueError("Set a valid priority from -1,000 through 1,000 for each world class.")
        if policy["reservation_per_world_bytes"] > policy["world_memory_budget_bytes"]:
            raise ValueError("One worker reservation cannot exceed the aggregate world-memory budget.")
        return json.loads(json.dumps(policy))

    def policy(self):
        with closing(self.connect()) as db:
            row = db.execute("SELECT body FROM policy WHERE id=1").fetchone()
        return self.validate(json.loads(row[0]))

    def configure(self, value):
        policy = self.validate(value)
        with closing(self.connect()) as db, db:
            count = db.execute("SELECT count(*) FROM reservations WHERE state IN ('admitting','active','unverified')").fetchone()[0]
            if policy["max_running_worlds"] < count:
                raise AdmissionRefused("active_worlds", "The new world limit is below the current active reservation count.",
                                       {"active_reservations": count})
            db.execute("UPDATE policy SET body=? WHERE id=1", (json.dumps(policy, sort_keys=True),))
        return self.status()

    def priority(self, world, classification):
        if classification not in {"permanent", "test", "test_lab"}:
            raise ValueError("World classification is not supported by resource governance.")
        with closing(self.connect()) as db:
            row = db.execute("SELECT priority FROM priority_overrides WHERE world=?", (world,)).fetchone()
        return row[0] if row else self.policy()["class_priorities"][classification]

    def effective_priority(self, world, classification, requested=0):
        if type(requested) is not int or not -1000 <= requested <= 1000:
            raise ValueError("Inference request priority is invalid.")
        with closing(self.connect()) as db:
            row = db.execute("SELECT priority FROM priority_overrides WHERE world=?", (world,)).fetchone()
        # An explicit world override is authoritative. Otherwise preserve an
        # existing per-world request setting while applying the class floor.
        return row[0] if row else max(requested, self.policy()["class_priorities"][classification])

    def set_priority(self, world, value):
        if not isinstance(world, str) or not world:
            raise ValueError("Choose a registered world.")
        if value is not None and (type(value) is not int or not -1000 <= value <= 1000):
            raise ValueError("Priority override must be auto or an integer from -1,000 through 1,000.")
        with closing(self.connect()) as db, db:
            if value is None:
                db.execute("DELETE FROM priority_overrides WHERE world=?", (world,))
            else:
                db.execute("INSERT INTO priority_overrides VALUES(?,?,?) ON CONFLICT(world) DO UPDATE SET "
                           "priority=excluded.priority,updated_utc=excluded.updated_utc",
                           (world, value, self.clock()))
        return {"world": world, "requested_override": value}

    def _process(self, pid, created):
        try:
            process = self.telemetry.Process(pid)
            actual = process.create_time()
            if abs(actual - created) > 0.01 or not process.is_running():
                return "gone", None
            return "live", {"rss_bytes": process.memory_info().rss,
                            "cpu_percent": process.cpu_percent(interval=None),
                            "threads": process.num_threads()}
        except getattr(self.telemetry, "NoSuchProcess", ProcessLookupError):
            return "gone", None
        except (getattr(self.telemetry, "AccessDenied", PermissionError), OSError, ValueError):
            return "unknown", None

    def reconcile(self):
        released = []
        with closing(self.connect()) as db:
            rows = db.execute("SELECT id,owner_pid,owner_created,process_pid,process_created FROM reservations ")
            for row in rows:
                pid, created = (row[3], row[4]) if row[3] is not None else (row[1], row[2])
                state, _ = self._process(pid, created)
                if state == "gone":
                    released.append(row[0])
            if released:
                with db:
                    db.executemany("DELETE FROM reservations WHERE id=?", ((identifier,) for identifier in released))
        return released

    def reserve(self, world, classification, owner_type="world-worker", *, reservation_bytes=None):
        if not isinstance(world, str) or not world or classification not in {"permanent", "test", "test_lab"}:
            raise ValueError("A valid world and classification are required for admission.")
        self.reconcile()
        policy = self.policy()
        amount = reservation_bytes if reservation_bytes is not None else policy["reservation_per_world_bytes"]
        if type(amount) is not int or amount <= 0 or amount > policy["world_memory_budget_bytes"]:
            raise AdmissionRefused("memory_reservation", "Requested worker memory reservation is invalid or exceeds the configured budget.")
        memory = self.telemetry.virtual_memory()
        owner = self.telemetry.Process(os.getpid())
        owner_created = owner.create_time()
        now = self.clock()
        identifier = uuid.uuid4().hex
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute("SELECT * FROM reservations WHERE state IN ('admitting','active','unverified')").fetchall()
            if any(row["world"] == world for row in rows):
                db.rollback()
                raise AdmissionRefused("already_reserved", "This world already owns a resource reservation.")
            if len(rows) >= policy["max_running_worlds"]:
                db.rollback()
                raise AdmissionRefused("world_limit", "Configured maximum running worlds has been reached.",
                                       {"active_worlds": len(rows), "limit": policy["max_running_worlds"]})
            usage = 0
            unknown = []
            for row in rows:
                if row["process_pid"] is None:
                    usage += row["reserved_bytes"]
                    if row["owner_pid"] != os.getpid() or abs(row["owner_created"] - owner_created) > .01:
                        unknown.append(row["world"])
                    continue
                state, measured = self._process(row["process_pid"], row["process_created"])
                if state == "unknown":
                    unknown.append(row["world"])
                    usage += max(row["reserved_bytes"], 0)
                else:
                    usage += max(row["reserved_bytes"], measured["rss_bytes"] if measured else 0)
            if unknown:
                db.rollback()
                raise AdmissionRefused("unverified_reservation", "An existing world reservation has ambiguous process identity; admission is held until ownership is verified.",
                                       {"worlds": unknown})
            if usage + amount > policy["world_memory_budget_bytes"]:
                db.rollback()
                raise AdmissionRefused("aggregate_memory", "The new reservation would exceed the aggregate world-worker memory budget.",
                                       {"current_bytes": usage, "requested_bytes": amount,
                                        "limit_bytes": policy["world_memory_budget_bytes"]})
            if memory.available < policy["minimum_available_bytes"] + amount:
                db.rollback()
                raise AdmissionRefused("host_memory", "Available system RAM is below the configured reserve plus the requested world reservation.",
                                       {"available_bytes": memory.available,
                                        "minimum_bytes": policy["minimum_available_bytes"],
                                        "requested_bytes": amount})
            db.execute("INSERT INTO reservations VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       (identifier, world, classification, owner_type, os.getpid(), owner_created,
                        None, None, None, amount, "admitting", now))
            db.commit()
        return {"id": identifier, "world": world, "classification": classification,
                "owner_type": owner_type, "reserved_bytes": amount,
                "priority": self.priority(world, classification), "state": "admitting"}

    def activate(self, identifier, pid, created, runtime):
        if not isinstance(identifier, str) or not isinstance(runtime, str) or not runtime:
            raise ValueError("A reservation, worker identity, and runtime are required.")
        process_state, _ = self._process(pid, created)
        if process_state != "live":
            raise AdmissionRefused("worker_identity", "The worker PID/create-time identity could not be verified.")
        with closing(self.connect()) as db, db:
            cursor = db.execute("UPDATE reservations SET process_pid=?,process_created=?,runtime=?,state='active' "
                                "WHERE id=? AND state='admitting'", (pid, created, runtime, identifier))
            if cursor.rowcount != 1:
                raise AdmissionRefused("reservation_missing", "The world resource reservation expired before worker activation.")
        return identifier

    def release(self, identifier):
        with closing(self.connect()) as db, db:
            return db.execute("DELETE FROM reservations WHERE id=?", (identifier,)).rowcount == 1

    def reservation(self, world):
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM reservations WHERE world=? AND state IN ('admitting','active','unverified')",
                             (world,)).fetchone()
        return dict(row) if row else None

    def status(self):
        policy = self.policy()
        self.reconcile()
        memory = self.telemetry.virtual_memory()
        items, measured_total, unknown = [], 0, []
        with closing(self.connect()) as db:
            rows = db.execute("SELECT * FROM reservations ORDER BY created_utc").fetchall()
            overrides = {row[0]: row[1] for row in db.execute("SELECT world,priority FROM priority_overrides")}
        for row in rows:
            actual, details = None, None
            if row["process_pid"] is not None:
                state, details = self._process(row["process_pid"], row["process_created"])
                if state == "unknown":
                    unknown.append(row["world"])
                if details:
                    actual = details["rss_bytes"]
                    measured_total += actual
            value = policy["class_priorities"][row["classification"]]
            value = overrides.get(row["world"], value)
            items.append({"id": row["id"], "world": row["world"], "classification": row["classification"],
                "owner_type": row["owner_type"], "state": row["state"], "pid": row["process_pid"],
                "runtime": row["runtime"], "reserved_bytes": row["reserved_bytes"],
                "measured_rss_bytes": actual, "priority": value, "resources": details})
        active = len(items)
        pressure = ("critical" if unknown or memory.available < policy["minimum_available_bytes"] else
                    "high" if measured_total > policy["world_memory_budget_bytes"] else "normal")
        return {"sampled_utc": self.clock(), "requested_policy": policy,
                "effective_policy": {**policy, "max_running_worlds": min(policy["max_running_worlds"], 32)},
                "limits_kind": {"max_running_worlds": "enforced admission cap",
                    "world_memory_budget_bytes": "reservation cap; process RSS is monitored, not OS-enforced",
                    "minimum_available_bytes": "admission threshold sampled from host telemetry",
                    "max_inference_concurrency": "broker enforced",
                    "inference_queue_limit": "broker enforced"},
                "host_memory": {"total_bytes": memory.total, "available_bytes": memory.available,
                                "floor_bytes": policy["minimum_available_bytes"]},
                "world_workers": {"running_or_reserved": active, "limit": policy["max_running_worlds"],
                    "reserved_bytes": sum(item["reserved_bytes"] for item in items),
                    "measured_rss_bytes": measured_total, "budget_bytes": policy["world_memory_budget_bytes"],
                    "items": items}, "pressure": pressure,
                "admission": {"new_world_start": "blocked" if unknown or pressure == "critical" else "eligible subject to reservation checks",
                    "reason": "Ambiguous live worker identity." if unknown else
                              "Host available RAM is below its protected floor." if pressure == "critical" else None},
                "scope_note": "YGGDRASIL reservations only; unrelated applications and external Ollama clients are observed only when telemetry exposes them."}

\n