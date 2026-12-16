"""Local registry, checked checkpoints and one-scheduler world cutovers."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import uuid

from .actions import Rejected
from .migrations import valid_world_id, verify
from .store import FileLease, Store, utc


FIELD_SETS = {
    "checkpoint": {"name"}, "rename": {"name"}, "create": {"name", "terrain", "seed", "welcome_trail"},
    "restart": set(), "restore": {"confirm", "checkpoint"}, "fresh": {"confirm", "name", "terrain", "seed", "welcome_trail"},
    "switch": {"target"},
}

FRESH_LIBRARY_SETTINGS = ("local_imports_only", "hidden_library_subjects", "archive_only", "model",
                          "context", "tokens", "timeout", "interval", "retries", "quiet", "reply_grace")


SCHEMA = """
CREATE TABLE IF NOT EXISTS saved_worlds (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    label_key TEXT NOT NULL UNIQUE,
    managed INTEGER NOT NULL CHECK (managed IN (0,1)),
    created TEXT NOT NULL,
    archived TEXT,
    forked_from TEXT REFERENCES saved_worlds(id)
);
CREATE TABLE IF NOT EXISTS selection (
    singleton INTEGER PRIMARY KEY CHECK (singleton=1),
    base TEXT NOT NULL REFERENCES saved_worlds(id),
    selected TEXT NOT NULL REFERENCES saved_worlds(id)
);
CREATE TABLE IF NOT EXISTS named_checkpoints (
    world TEXT NOT NULL REFERENCES saved_worlds(id),
    id TEXT NOT NULL,
    label TEXT NOT NULL,
    created TEXT NOT NULL,
    resident TEXT,
    digest TEXT NOT NULL,
    PRIMARY KEY(world,id)
);
CREATE TABLE IF NOT EXISTS manager_events (
    id INTEGER PRIMARY KEY,
    utc TEXT NOT NULL,
    command TEXT NOT NULL,
    world TEXT NOT NULL,
    target TEXT
);
"""


@dataclass(frozen=True)
class SavedWorld:
    id: str
    label: str
    managed: bool
    created: str
    archived: str | None = None
    forked_from: str | None = None


def directory(base):
    path = Path(base).resolve()
    fingerprint = hashlib.sha256(os.fsencode(os.path.normcase(str(path)))).hexdigest()[:22]
    return path.parent / ".world-manager" / fingerprint


def registry_path(base):
    return directory(base) / "catalog.sqlite3"


def checked_path(base, world):
    if not valid_world_id(world.id):
        raise RuntimeError("The world registry contains an invalid world identity.")
    root = directory(base)
    if root.resolve() != root:
        raise RuntimeError("The managed world directory was redirected.")
    target = root / "worlds" / world.id / "world.sqlite3" if world.managed else Path(base).resolve()
    if target.resolve() != target:
        raise RuntimeError("The selected world path was redirected.")
    return target


def load_record(db, world_id):
    row = db.execute("SELECT id,label,managed,created,archived,forked_from FROM saved_worlds WHERE id=?",
                     (world_id,)).fetchone()
    return SavedWorld(*row) if row else None


def registered_selection(db, expected_base):
    row = db.execute("SELECT base,selected FROM selection WHERE singleton=1").fetchone()
    if row is None:
        raise RuntimeError("The world registry has no verified selection.")
    base, selected = row
    installed = load_record(db, base)
    current = load_record(db, selected)
    if (installed is None or installed.managed or current is None
            or not valid_world_id(base) or not valid_world_id(selected)
            or (current.id != base and not current.managed) or (expected_base and expected_base != base)):
        raise RuntimeError("The world registry conflicts with the configured deployment identity.")
    return current


def selected_world(base, expected_base=None):
    """Resolve the durable selection for launchers without taking a write lock."""
    path = registry_path(base)
    if not path.exists():
        return Path(base).resolve(), expected_base
    if path.resolve() != path:
        raise RuntimeError("The world catalog was redirected.")
    with closing(readonly(path)) as db:
        item = registered_selection(db, expected_base)
    return checked_path(base, item), item.id


def readonly(path):
    return sqlite3.connect(path.resolve(strict=True).as_uri() + "?mode=ro", uri=True, timeout=2)


def fingerprint(path):
    with path.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()


def label(value):
    if (not isinstance(value, str) or not value.strip() or len(value) > 64
            or any(not char.isprintable() for char in value)):
        raise Rejected("Use a printable name of 1–64 characters.")
    return value.strip()


def confirm(data):
    if data.get("confirm") is not True:
        raise Rejected("Confirm the operation explicitly.")


class WorldManager:
    def __init__(self, base, expected_base=None, *, create=False):
        self.base = Path(base).resolve()
        self.expected_base = expected_base
        root = directory(self.base)
        if root.resolve() != root:
            raise RuntimeError("The managed world directory was redirected.")
        root.mkdir(parents=True, exist_ok=True)
        self.path = registry_path(self.base)
        if self.path.resolve() != self.path:
            raise RuntimeError("The world catalog was redirected.")
        self.lease = FileLease(root / "manager.lock")
        self.active = None
        try:
            if not self.path.exists():
                self.initialize(create)
            else:
                with closing(readonly(self.path)) as db:
                    if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                        raise RuntimeError("The world registry failed integrity checks.")
                    registered_selection(db, self.expected_base)
        except BaseException:
            self.lease.close()
            raise

    @contextmanager
    def update(self):
        with closing(sqlite3.connect(self.path, timeout=3)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def initialize(self, create):
        with closing(Store(self.base, create=create, expected_world=self.expected_base)) as store, store.lock:
            verify(store.db, full=True)
            item = SavedWorld(store.world_id, "Original world", False, utc())
        stage = self.path.with_name("catalog-" + uuid.uuid4().hex + ".pending")
        with closing(sqlite3.connect(stage)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
            self.insert(db, item)
            db.execute("INSERT INTO selection VALUES(1,?,?)", (item.id, item.id))
        stage.rename(self.path)

    def selection(self):
        with closing(readonly(self.path)) as db:
            return registered_selection(db, self.expected_base)

    def verify_world(self, item):
        path = checked_path(self.base, item)
        with closing(readonly(path)) as db:
            state = verify(db, full=True)
            if db.execute("SELECT world_id FROM world_metadata WHERE id=1").fetchone() != (item.id,):
                raise RuntimeError("The selected database belongs to a different world.")
        return state

    @staticmethod
    def insert(db, item):
        db.execute("INSERT INTO saved_worlds VALUES(?,?,?,?,?,?,?)",
                   (item.id, item.label, item.label.casefold(), int(item.managed), item.created, item.archived,
                    item.forked_from))

    @staticmethod
    def audit(db, command, world, target=None):
        db.execute("INSERT INTO manager_events(utc,command,world,target) VALUES(?,?,?,?)",
                   (utc(), command, world, target))

    def inspect(self, item, *, selected):
        view = {"id": item.id, "name": item.label, "created": item.created, "archived": item.archived,
                "selected": item.id == selected, "resident": None, "last_activity": None, "last_event": None,
                "available": False}
        try:
            with closing(readonly(checked_path(self.base, item))) as db:
                identity = db.execute("SELECT world_id FROM world_metadata WHERE id=1").fetchone()
                if identity != (item.id,):
                    return view
                state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
                last = db.execute("SELECT utc FROM events ORDER BY id DESC LIMIT 1").fetchone()
                view.update(available=True, resident=(state["identity"] or {}).get("name"),
                            last_activity=state["activity"]["label"], last_event=last[0] if last else None)
        except (OSError, sqlite3.Error, RuntimeError, ValueError, TypeError, KeyError):
            pass
        return view

    def describe(self):
        current = self.selection()
        with closing(readonly(self.path)) as db:
            items = [SavedWorld(*row) for row in db.execute(
                "SELECT id,label,managed,created,archived,forked_from FROM saved_worlds ORDER BY managed,created DESC")]
            checkpoints = [{"id": row[0], "name": row[1], "created": row[2], "resident": row[3]}
                           for row in db.execute("SELECT id,label,created,resident FROM named_checkpoints "
                                                 "WHERE world=? ORDER BY created DESC", (current.id,))]
            events = [{"time": row[0], "operation": row[1], "world": row[2], "target": row[3]}
                      for row in db.execute("SELECT utc,command,world,target FROM manager_events ORDER BY id DESC LIMIT 16")]
        active = self.active
        with active.store.lock:
            seed = active.store.db.execute("SELECT seed FROM region WHERE id='midgard'").fetchone()[0]
        return {"current": current.id, "revision": active.runtime_id, "terrain_seed": seed, "checkpoints": checkpoints,
                "worlds": [self.inspect(item, selected=current.id) for item in items], "history": events}

    def find(self, world_id):
        if not valid_world_id(world_id):
            raise Rejected("Choose a listed world.")
        with closing(readonly(self.path)) as db:
            item = load_record(db, world_id)
        if item is None:
            raise Rejected("The selected world is unavailable.")
        return item

    def spawn(self, data, current, *, fresh=False):
        name = label(data.get("name"))
        trail = data.get("welcome_trail", False)
        if type(trail) is not bool:
            raise Rejected("Choose whether to include the welcome trail.")
        with closing(readonly(self.path)) as db:
            if db.execute("SELECT 1 FROM saved_worlds WHERE label_key=?", (name.casefold(),)).fetchone():
                raise Rejected("A world with that name already exists.")
        policy = data.get("terrain", "new")
        if policy == "reuse":
            with self.active.store.lock:
                seed = self.active.store.db.execute("SELECT seed FROM region WHERE id='midgard'").fetchone()[0]
        elif policy == "new":
            seed = None
        elif policy == "custom":
            seed = data.get("seed")
            if type(seed) is not int or not 0 <= seed < 2**32:
                raise Rejected("Terrain seed must be a whole number from 0 to 4,294,967,295.")
        else:
            raise Rejected("Choose how the terrain seed is selected.")
        root = directory(self.base) / "worlds"
        if root.resolve() != root:
            raise RuntimeError("The managed worlds directory was redirected.")
        root.mkdir(exist_ok=True)
        holding = root / ("new-" + uuid.uuid4().hex)
        holding.mkdir()
        with closing(Store(holding / "world.sqlite3", terrain_seed=seed)) as candidate:
            item = SavedWorld(candidate.world_id, name, True, utc(), forked_from=current.id if fresh else None)
            if fresh:
                self.seed_imported_library(candidate)
            if trail:
                with candidate.transaction() as db:
                    state = candidate.state(db)
                    state["config"]["welcome_trail"] = True
                    candidate.save(db, state)
            state = verify(candidate.db, full=True)
            if state["identity"] is not None:
                raise RuntimeError("A new world must begin without an inherited identity.")
        target = checked_path(self.base, item)
        holding.rename(target.parent)
        self.verify_world(item)
        return item

    def seed_imported_library(self, candidate):
        source = self.active.store
        with source.lock:
            config = source.state(source.db)["config"]
            if config.get("local_imports_only") is not True:
                return
            books = source.db.execute(
                "SELECT id,title,subject,body,provenance,license FROM library_works ORDER BY rowid").fetchall()
            enabled = source.db.execute("SELECT enabled FROM ia_runtime WHERE id=1").fetchone()[0]
        with candidate.transaction() as db:
            fresh = candidate.state(db)
            fresh["config"].update({key: config[key] for key in FRESH_LIBRARY_SETTINGS if key in config})
            event = candidate.event(db, fresh, "admin", "library_import",
                                    "Prepared the selected imported library for the new world.",
                                    imported_books=len(books))
            db.executemany("INSERT INTO library_works VALUES (?,?,?,?,?,?,?)",
                           [(*row, event) for row in books])
            db.execute("UPDATE ia_runtime SET enabled=? WHERE id=1", (enabled,))
            candidate.save(db, fresh)

    def checkpoint(self, store, name):
        requested = label(name)
        with store.lock:
            key = store.backup(full=True)
            path = store.backups / (key + ".sqlite3")
            with closing(readonly(path)) as saved:
                state = verify(saved, full=True)
                if saved.execute("SELECT world_id FROM world_metadata WHERE id=1").fetchone() != (store.world_id,):
                    raise RuntimeError("A checkpoint has the wrong world identity.")
        resident = (state["identity"] or {}).get("name")
        with self.update() as db:
            db.execute("INSERT INTO named_checkpoints VALUES(?,?,?,?,?,?)",
                       (store.world_id, key, requested, utc(), resident, fingerprint(path)))
            self.audit(db, "checkpoint", store.world_id, key)
        return key

    def checkpoint_record(self, store, key):
        if not Store.valid_backup_id(key):
            raise Rejected("Choose a named checkpoint from the selected world.")
        with closing(readonly(self.path)) as db:
            row = db.execute("SELECT digest FROM named_checkpoints WHERE world=? AND id=?",
                             (store.world_id, key)).fetchone()
        path = store.backups / (key + ".sqlite3")
        if not row or not path.is_file() or path.resolve() != path or fingerprint(path) != row[0]:
            raise Rejected("The checkpoint belongs to another world, is missing, or failed verification.")
        with closing(readonly(path)) as db:
            verify(db, full=True)
            if db.execute("SELECT world_id FROM world_metadata WHERE id=1").fetchone() != (store.world_id,):
                raise Rejected("The checkpoint belongs to another world lineage.")
        return key

    def open(self, item, factory):
        self.verify_world(item)
        store = Store(checked_path(self.base, item), create=False, expected_world=item.id)
        try:
            return factory(store)
        except BaseException:
            store.close()
            raise

    def start(self, factory):
        self.active = self.open(self.selection(), factory)
        return self.active

    def execute(self, action, data, factory, prepare, attach):
        if action not in FIELD_SETS or data.keys() - {"world", "revision"} - FIELD_SETS[action]:
            raise Rejected("Unknown World Manager operation or fields.")
        current = self.selection()
        if data.get("world") != current.id or data.get("revision") != self.active.runtime_id:
            raise Rejected("The selected world changed. Refresh World Manager.")
        if action == "checkpoint":
            saved = self.checkpoint(self.active.store, data.get("name"))
            return {"checkpoint": saved, **self.describe()}
        if action == "create":
            item = self.spawn(data, current)
            with self.update() as db:
                self.insert(db, item)
                self.audit(db, action, current.id, item.id)
            return {"created": item.id, **self.describe()}
        if action == "rename":
            name = label(data.get("name"))
            with self.update() as db:
                if db.execute("SELECT 1 FROM saved_worlds WHERE label_key=? AND id!=?",
                              (name.casefold(), current.id)).fetchone():
                    raise Rejected("A world with that name already exists.")
                db.execute("UPDATE saved_worlds SET label=?,label_key=? WHERE id=?", (name, name.casefold(), current.id))
                self.audit(db, action, current.id)
            return self.describe()
        return self.cutover(action, data, current, factory, prepare, attach)

    def cutover(self, action, data, current, factory, prepare, attach):
        target = current
        checkpoint = safety = None
        if action in {"restore", "fresh"}:
            confirm(data)
        if action == "restore":
            checkpoint = self.checkpoint_record(self.active.store, data.get("checkpoint"))
        elif action == "switch":
            target = self.find(data.get("target"))
            if target.id == current.id:
                return self.describe()
        elif action == "fresh":
            target = self.spawn(data, current, fresh=True)
        self.verify_world(target)
        attachment = prepare(target)

        original = self.active
        original.hold_for_restart()
        original.stop()
        self.active = None
        replacement = None
        try:
            if checkpoint:
                with closing(Store(checked_path(self.base, current), create=False, expected_world=current.id)) as store:
                    safety = self.checkpoint(store, "Before checkpoint restore")
                    store.restore(checkpoint)
            elif action == "fresh":
                self.verify_world(current)
            replacement = self.open(target, factory)
            with self.update() as db:
                if action == "fresh":
                    self.insert(db, target)
                    db.execute("UPDATE saved_worlds SET archived=? WHERE id=?", (utc(), current.id))
                db.execute("UPDATE selection SET selected=? WHERE singleton=1", (target.id,))
                self.audit(db, action, current.id, checkpoint or target.id)
        except Exception as failure:
            if replacement:
                replacement.stop()
            if safety:
                with closing(Store(checked_path(self.base, current), create=False, expected_world=current.id)) as store:
                    store.restore(safety)
            self.active = self.open(current, factory)
            attach(self.active, prepare(current))
            self.active.release_hold()
            raise Rejected("World selection failed. The previous world was restored and remains selected.") from failure
        self.active = replacement
        attach(replacement, attachment)
        replacement.release_hold()
        return {"cutover": action, "pre_restore": safety, **self.describe()}

    def close(self):
        try:
            if self.active:
                self.active.stop()
        finally:
            self.lease.close()
