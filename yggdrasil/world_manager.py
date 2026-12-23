"""Local registry, checked checkpoints and one-scheduler world cutovers."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import uuid
import shutil
import secrets

from .actions import Rejected, journal_allowance
from .cognitive import SWITCHES, flags as cognitive_flags
from .inference import permitted_model
from .knowledge import LocalArchive
from .migrations import valid_world_id, verify
from .store import FileLease, Store, utc
from . import welcome, mail
from .world import PLACES, OBJECTS
from .world_types import (WorldDefinitionError, encode as encode_world_definition,
                          from_configuration, normalize_configuration)


FIELD_SETS = {
    "checkpoint": {"name"}, "rename": {"name"},
    "restart": set(), "restore": {"confirm", "checkpoint"},
    "fresh": {"confirm", "name", "terrain", "seed", "profile", "profile_id", "welcome_letter", "correspondence", "world_definition"},
    "create": {"confirm", "name", "terrain", "seed", "profile", "profile_id", "welcome_letter", "classification", "correspondence", "world_definition"},
    "create-matched": {"confirm", "name", "profile", "profile_id", "welcome_letter", "count", "correspondence", "world_definition"},
    "delete": {"target", "confirm"},
    "switch": {"target"}, "profile-save": {"profile"},
    "behavior": {"limit"}, "correspondence": {"mode"},
    "profile-template-preview": {"run_id", "arm"},
    "profile-export": set(),
}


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
CREATE TABLE IF NOT EXISTS startup_profiles (
    id TEXT PRIMARY KEY,
    version INTEGER NOT NULL,
    name TEXT NOT NULL,
    cognitive TEXT NOT NULL,
    model TEXT NOT NULL,
    model_settings TEXT NOT NULL,
    provenance TEXT NOT NULL,
    created TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS world_lab (
    world TEXT PRIMARY KEY REFERENCES saved_worlds(id),
    classification TEXT NOT NULL CHECK(classification IN ('test','permanent')),
    comparison_group TEXT,
    starting_hash TEXT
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


def deletion_directory(base, item):
    if not item.managed:
        raise Rejected("The installed base world cannot be deleted by World Laboratory.")
    root = (directory(base) / "worlds").resolve(strict=True)
    target = checked_path(base, item).parent
    if target.resolve(strict=True).parent != root or target.is_symlink() or os.path.isjunction(target):
        raise Rejected("The world directory is redirected or outside the managed root.")
    for parent, folders, files in os.walk(target, followlinks=False):
        for name in folders + files:
            path = Path(parent) / name
            if path.is_symlink() or os.path.isjunction(path):
                raise Rejected("The world contains a redirected path and cannot be deleted.")
    return target


def load_record(db, world_id):
    row = db.execute("SELECT id,label,managed,created,archived,forked_from FROM saved_worlds WHERE id=?",
                     (world_id,)).fetchone()
    return SavedWorld(*row) if row else None


def registered_selection(db, expected_base):
    row = db.execute("SELECT base,selected FROM selection WHERE singleton=1").fetchone()
    if row is None:
        return None
    base, selected = row
    installed = load_record(db, base)
    current = load_record(db, selected)
    if (installed is None or (installed.managed and expected_base is not None) or current is None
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
    if item is None:
        return Path(base).resolve(), None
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


def default_model_settings():
    return {"context": 4096, "tokens": 640, "temperature": 0.65, "thinking": False,
            "interval": 11, "timeout": 120, "retries": 1, "inference_priority": 0}


def validate_profile(profile):
    if not isinstance(profile, dict) or profile.get("version") != 1:
        raise Rejected("Unsupported startup profile version.")
    name = label(profile.get("name"))
    cognitive = cognitive_flags({"cognitive": profile.get("cognitive")})
    settings = profile.get("model_settings")
    defaults = default_model_settings()
    legacy = {"context", "tokens", "temperature", "thinking"}
    if isinstance(settings, dict) and set(settings) == legacy:
        settings = defaults | settings
    if not isinstance(settings, dict) or set(settings) != set(defaults):
        raise Rejected("Startup model settings are incomplete or unsupported.")
    for key, value in defaults.items():
        if key == "temperature":
            if type(settings[key]) not in (int, float) or not 0 <= settings[key] <= 2:
                raise Rejected("Startup temperature must be between 0 and 2.")
        elif key == "thinking":
            if settings[key] not in (False, "low", "medium", "high") or type(settings[key]) not in (bool, str):
                raise Rejected("Choose a supported local-model thinking mode.")
        elif key == "inference_priority":
            if type(settings[key]) is not int or not -1000 <= settings[key] <= 1000:
                raise Rejected("Inference priority must be from -1,000 through 1,000.")
        elif key == "interval":
            if type(settings[key]) is not int or not 2 <= settings[key] <= 600:
                raise Rejected("Decision interval must be from 2 through 600 seconds.")
        elif key == "timeout":
            if type(settings[key]) is not int or not 5 <= settings[key] <= 300:
                raise Rejected("Inference timeout must be from 5 through 300 seconds.")
        elif key == "retries":
            if type(settings[key]) is not int or not 0 <= settings[key] <= 2:
                raise Rejected("Inference retries must be from 0 through 2.")
        elif type(settings[key]) is not int or not 1 <= settings[key] <= 65536:
            raise Rejected(f"Invalid startup model setting: {key}.")
    if not 4096 <= settings["context"] <= 65536 or not 192 <= settings["tokens"] <= 1600:
        raise Rejected("Startup context or output limit is outside supported bounds.")
    model = profile.get("model")
    if not permitted_model(model):
        raise Rejected("Choose an installed local model name.")
    provenance = profile.get("provenance") or {"kind": "owner"}
    try:
        if not isinstance(provenance, dict) or len(json.dumps(provenance, ensure_ascii=False)) > 2048:
            raise ValueError
    except (TypeError, ValueError):
        raise Rejected("Startup profile provenance must be a small JSON object.")
    correspondence = profile.get("correspondence", provenance.get("correspondence", "home_terminal"))
    if correspondence not in mail.MODES:
        raise Rejected("Choose a supported correspondence availability mode.")
    provenance = dict(provenance)
    provenance["correspondence"] = correspondence
    return {"version": 1, "name": name, "cognitive": cognitive, "model": model,
            "correspondence": correspondence,
            "model_settings": settings.copy(), "provenance": provenance}


def preset_profiles():
    off = {key: False for key in SWITCHES}
    on = {key: True for key in SWITCHES}
    settings = default_model_settings()
    return [
        {"id": uuid.uuid5(uuid.NAMESPACE_URL, "yggdrasil/startup-profile/full-cognitive-fresh-v1").hex,
         "version": 1, "name": "FULL COGNITIVE WORKSPACE — FRESH START", "cognitive": on,
         "model": "qwen3.8:27b", "model_settings": settings,
         "provenance": {"kind": "built-in", "key": "full-cognitive-fresh-v1",
                        "library": "vesper-library-expansion-001", "welcome_letter": True}},
        {"id": uuid.uuid5(uuid.NAMESPACE_URL, "yggdrasil/startup-profile/full-cognitive-v1").hex,
         "version": 1, "name": "Full Cognitive Workspace", "cognitive": on, "model": "qwen3.8:27b",
         "model_settings": settings, "provenance": {"kind": "built-in", "key": "full-cognitive-v1"}},
        {"id": uuid.uuid5(uuid.NAMESPACE_URL, "yggdrasil/startup-profile/baseline-v1").hex,
         "version": 1, "name": "Baseline", "cognitive": off, "model": "qwen3.8:27b",
         "model_settings": settings, "provenance": {"kind": "built-in", "key": "baseline-v1"}},
    ]


class WorldManager:
    def __init__(self, base, expected_base=None, *, create=False, empty=False):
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
                if empty:
                    if self.base.exists():
                        raise RuntimeError("An existing world database cannot be hidden behind an empty registry.")
                    with closing(sqlite3.connect(self.path)) as db, db:
                        db.executescript(SCHEMA)
                        self.seed_profiles(db)
                else:
                    self.initialize(create)
            else:
                with closing(sqlite3.connect(self.path, timeout=3)) as writable, writable:
                    writable.executescript(SCHEMA)
                with self.update() as db:
                    self.seed_profiles(db)
                with closing(readonly(self.path)) as db:
                    if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                        raise RuntimeError("The world registry failed integrity checks.")
                    selected = registered_selection(db, self.expected_base)
                    if selected is None and db.execute("SELECT 1 FROM saved_worlds LIMIT 1").fetchone():
                        raise RuntimeError("World registry has saved worlds but no selected world; repair it before creating another.")
                    if selected is None and not empty:
                        raise RuntimeError("The world registry has no verified selection.")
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
            self.seed_profiles(db)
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
                "managed": bool(item.managed),
                "selected": item.id == selected, "resident": None, "last_activity": None, "last_event": None,
                "available": False}
        try:
            with closing(readonly(checked_path(self.base, item))) as db:
                identity = db.execute("SELECT world_id FROM world_metadata WHERE id=1").fetchone()
                if identity != (item.id,):
                    return view
                state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
                last = db.execute("SELECT utc FROM events ORDER BY id DESC LIMIT 1").fetchone()
                columns = {row[1] for row in db.execute("PRAGMA table_info(world_metadata)")}
                startup = (json.loads(db.execute("SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0])
                           if "startup_parameters" in columns else {})
                definition = (json.loads(db.execute("SELECT configuration FROM world_definition WHERE id=1").fetchone()[0])
                              if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='world_definition'").fetchone()
                              else {"version": 1, "world_type": "MIDGARD", "environment_preset": "DEFAULT"})
                view.update(available=True, resident=(state["identity"] or {}).get("name"),
                            last_activity=state["activity"]["label"], last_event=last[0] if last else None,
                            startup_parameters=startup, world_definition=definition)
        except (OSError, sqlite3.Error, RuntimeError, ValueError, TypeError, KeyError):
            pass
        return view

    def describe(self):
        current = self.selection()
        with closing(readonly(self.path)) as db:
            items = [SavedWorld(*row) for row in db.execute(
                "SELECT id,label,managed,created,archived,forked_from FROM saved_worlds ORDER BY managed,created DESC")]
            lab = {row[0]: {"classification": row[1], "comparison_group": row[2], "starting_hash": row[3]}
                   for row in db.execute("SELECT world,classification,comparison_group,starting_hash FROM world_lab")}
            checkpoints = [{"id": row[0], "name": row[1], "created": row[2], "resident": row[3]}
                           for row in db.execute("SELECT id,label,created,resident FROM named_checkpoints "
                                                 "WHERE world=? ORDER BY created DESC", (current.id if current else "",))]
            events = [{"time": row[0], "operation": row[1], "world": row[2], "target": row[3]}
                      for row in db.execute("SELECT utc,command,world,target FROM manager_events ORDER BY id DESC LIMIT 16")]
            profiles = [{"id": row[0], "version": row[1], "name": row[2],
                         "cognitive": json.loads(row[3]), "model": row[4],
                         "model_settings": json.loads(row[5]), "provenance": json.loads(row[6]),
                         "correspondence": json.loads(row[6]).get("correspondence", "home_terminal")}
                        for row in db.execute("SELECT id,version,name,cognitive,model,model_settings,provenance "
                                              "FROM startup_profiles ORDER BY created DESC")]
        active = self.active
        if active is None:
            return {"current": None, "revision": None, "worlds": [], "checkpoints": [],
                    "profiles": profiles, "history": events, "world_events": [], "empty": True,
                    "content_inventory": {"library": LocalArchive().browse(),
                                          "places": [{"id": key, "name": value["name"]} for key, value in PLACES.items()],
                                          "objects": [{"id": key, "name": value["name"]} for key, value in OBJECTS.items()]}}
        with active.store.lock:
            seed = active.store.db.execute("SELECT seed FROM region WHERE id='midgard'").fetchone()[0]
            state = active.store.state(active.store.db)
            metadata = json.loads(active.store.db.execute("SELECT startup_profile FROM world_metadata WHERE id=1").fetchone()[0])
            startup_parameters = json.loads(active.store.db.execute(
                "SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0])
            world_definition = json.loads(active.store.db.execute(
                "SELECT configuration FROM world_definition WHERE id=1").fetchone()[0])
            resolved_definition = from_configuration(world_definition)
            journal = (journal_allowance(active.store.db, state, active.store.resident_id)
                       if state["identity"] else {"limit": state["config"].get("behavior", {}).get("journal_limit"),
                                                   "used": 0, "remaining": None, "next_tick": None})
            world_events = active.store.events(active.store.db, limit=100)
        return {"current": current.id, "revision": active.runtime_id, "terrain_seed": seed, "checkpoints": checkpoints,
                "worlds": [self.inspect(item, selected=current.id) | lab.get(item.id, {"classification": "permanent"})
                           for item in items], "history": events,
                "world_events": world_events,
                "content_inventory": {"library": active.archive.browse(),
                                      "places": [{"id": key, "name": value["name"]}
                                                 for key, value in resolved_definition.places.items()],
                                      "objects": [{"id": key, "name": value["name"], "place": value["place"]}
                                                  for key, value in resolved_definition.objects.items()]},
                "profiles": profiles, "current_profile": metadata, "startup_parameters": startup_parameters,
                "world_definition": world_definition,
                "cognitive": cognitive_flags(state["config"]),
                "model": state["config"].get("model", "qwen3.8:27b"),
                "journal": journal, "world_tick": state["tick"],
                "correspondence": mail.mode(state),
                "behavior": state["config"].get("behavior", {"version": 1, "journal_limit": None}),
                "model_settings": {key: state["config"].get(key, value)
                                   for key, value in default_model_settings().items()}}

    def find(self, world_id):
        if not valid_world_id(world_id):
            raise Rejected("Choose a listed world.")
        with closing(readonly(self.path)) as db:
            item = load_record(db, world_id)
        if item is None:
            raise Rejected("The selected world is unavailable.")
        return item

    def spawn(self, data, current, *, fresh=False):
        confirm(data)
        welcome_enabled = data.get("welcome_letter", True)
        if type(welcome_enabled) is not bool:
            raise Rejected("Choose whether to include the welcome letter.")
        name = label(data.get("name"))
        with closing(readonly(self.path)) as db:
            if db.execute("SELECT 1 FROM saved_worlds WHERE label_key=?", (name.casefold(),)).fetchone():
                raise Rejected("A world with that name already exists.")
        raw_definition = data.get("world_definition")
        if raw_definition is None and fresh and self.active is not None:
            with self.active.store.lock:
                row = self.active.store.db.execute(
                    "SELECT configuration FROM world_definition WHERE id=1").fetchone()
            if row:
                raw_definition = {"version": 1, "world_type": json.loads(row[0])["world_type"],
                                  "environment_preset": json.loads(row[0])["environment_preset"],
                                  "seed": json.loads(row[0])["world_seed"],
                                  "configuration": {key: value for key, value in json.loads(row[0]).items()
                                                    if key not in {"world_type", "environment_preset", "world_seed"}}}
        raw_definition = raw_definition or {}
        if (not isinstance(raw_definition, dict) or raw_definition.get("version", 1) != 1
                or raw_definition.keys() - {"version", "world_type", "environment_preset", "seed", "configuration"}):
            raise Rejected("World definition must use the supported version 1 fields.")
        world_type = raw_definition.get("world_type", "MIDGARD")
        preset = raw_definition.get("environment_preset")
        explicit_seed = raw_definition.get("seed")
        raw_config = raw_definition.get("configuration", {})
        if explicit_seed is not None and (type(explicit_seed) is not int or not 0 <= explicit_seed < 2**32):
            raise Rejected("World seed must be from 0 through 4,294,967,295.")
        policy = data.get("terrain", "new")
        profile = None
        profile_id = data.get("profile_id")
        if profile_id:
            profile = self.load_profile(profile_id)
        if data.get("profile") is not None:
            supplied = validate_profile(data["profile"])
            if profile is not None and supplied != profile:
                raise Rejected("The selected saved profile changed. Reload it before creating a world.")
            profile = supplied
        correspondence = data.get("correspondence", profile["correspondence"] if profile else "home_terminal")
        if correspondence not in mail.MODES:
            raise Rejected("Choose a supported correspondence availability mode.")
        if profile and correspondence != profile["correspondence"]:
            if profile_id:
                raise Rejected("The selected saved profile does not match the correspondence setting.")
            profile = validate_profile({**profile, "correspondence": correspondence})
        if explicit_seed is not None:
            if policy == "custom" and data.get("seed") is not None and data["seed"] != explicit_seed:
                raise Rejected("World definition seed conflicts with terrain seed.")
            seed = explicit_seed
        elif policy == "reuse":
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
        try:
            world_config = normalize_configuration(raw_config, world_type=world_type, preset=preset, seed=seed if seed is not None else 0)
            world_config["correspondence_policy"] = correspondence
            world_config["welcome_letter_enabled"] = welcome_enabled
            world_config = normalize_configuration(
                {key: value for key, value in world_config.items()
                 if key not in {"world_type", "environment_preset", "world_seed"}},
                world_type=world_type, preset=preset, seed=seed if seed is not None else 0)
        except WorldDefinitionError as exc:
            raise Rejected(str(exc)) from exc
        classification = data.get("classification", "permanent")
        if world_config["laboratory_mode"] and classification != "test":
            raise Rejected("Resident computing laboratory mode is only allowed in disposable TEST worlds.")
        root = directory(self.base) / "worlds"
        if root.resolve() != root:
            raise RuntimeError("The managed worlds directory was redirected.")
        root.mkdir(exist_ok=True)
        holding = root / ("new-" + uuid.uuid4().hex)
        holding.mkdir()
        item = None
        target = None
        try:
            with closing(Store(holding / "world.sqlite3", terrain_seed=seed, world_type=world_type,
                               environment_preset=preset, world_configuration=world_config)) as candidate, candidate.lock:
                item = SavedWorld(candidate.world_id, name, True, utc(), forked_from=current.id if fresh else None)
                if profile:
                    self.apply_profile(candidate, profile, profile_id)
                with candidate.transaction() as db:
                    candidate_state = candidate.state(db)
                    candidate_state["config"]["welcome_letter"] = welcome_enabled
                    candidate_state["config"]["correspondence"] = correspondence
                    candidate_state["config"]["behavior"] = {"version": 1, "journal_limit":
                        profile["provenance"]["journal_limit"] if profile and
                        profile.get("provenance", {}).get("kind") == "test-lab-template" and
                        "journal_limit" in profile["provenance"] else world_config["journal_policy"]["limit_per_hour"]}
                    if current is None:
                        candidate_state["config"]["paused"] = True
                    candidate.save(db, candidate_state)
                    startup = welcome.startup_parameters(
                        welcome_enabled, correspondence, world_type=world_type,
                        programming_enabled=world_config["programming_enabled"],
                        execution_enabled=world_config["computing_enabled"] and world_config["laboratory_mode"])
                    db.execute("UPDATE world_metadata SET startup_parameters=? WHERE id=1", (json.dumps(startup),))
                state = verify(candidate.db, full=True)
                if state["identity"] is not None:
                    raise RuntimeError("A new world must begin without an inherited identity.")
            target = checked_path(self.base, item)
            holding.rename(target.parent)
            self.verify_world(item)
            return item
        except BaseException:
            candidate_dir = target.parent if target and target.parent.exists() else holding
            if candidate_dir.resolve().parent == root.resolve() and candidate_dir.name.startswith("new-") or (
                    candidate_dir.resolve().parent == root.resolve() and item and candidate_dir.name == item.id):
                shutil.rmtree(candidate_dir, ignore_errors=True)
            raise

    def profiles(self):
        with closing(readonly(self.path)) as db:
            rows = db.execute("SELECT id,version,name,cognitive,model,model_settings,provenance,created "
                              "FROM startup_profiles ORDER BY created DESC").fetchall()
        return [{"id": row[0], "version": row[1], "name": row[2], "cognitive": json.loads(row[3]),
                 "model": row[4], "model_settings": json.loads(row[5]),
                 "provenance": json.loads(row[6]),
                 "correspondence": json.loads(row[6]).get("correspondence", "home_terminal"),
                 "created": row[7]} for row in rows]

    def save_profile(self, profile):
        value = validate_profile(profile)
        if value["provenance"].get("kind") == "test-lab-template":
            source = value["provenance"]
            run_id, arm_index = source.get("run_id"), source.get("arm_index")
            if type(arm_index) is not int or not 1 <= arm_index <= 4:
                raise Rejected("Test Lab profile provenance is invalid.")
            reviewed = self.preview_test_lab_profile(
                getattr(self, "test_lab", None), {"run_id": run_id, "arm": arm_index - 1})["profile"]
            if any(reviewed[key] != value[key] for key in ("cognitive", "model", "model_settings", "provenance")):
                raise Rejected("The Test Lab template changed after review. Review it again before saving.")
        identifier = profile.get("id") or uuid.uuid4().hex
        if not valid_world_id(identifier):
            raise Rejected("Invalid startup profile identity.")
        with self.update() as db:
            existing = db.execute("SELECT provenance FROM startup_profiles WHERE id=?", (identifier,)).fetchone()
            if existing and json.loads(existing[0]).get("kind") == "built-in":
                raise Rejected("Built-in startup profiles are read-only. Save an edited copy as Custom.")
            db.execute("INSERT INTO startup_profiles VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                       "version=excluded.version,name=excluded.name,cognitive=excluded.cognitive,model=excluded.model,"
                       "model_settings=excluded.model_settings,provenance=excluded.provenance",
                       (identifier, value["version"], value["name"], json.dumps(value["cognitive"]),
                        value["model"], json.dumps(value["model_settings"]), json.dumps(value["provenance"]), utc()))
            self.audit(db, "profile-save", self.selection().id, identifier)
        return identifier

    def preview_test_lab_profile(self, lab, data):
        if lab is None:
            raise Rejected("Test Lab is unavailable; no profile was imported.")
        run_id, arm_index = data.get("run_id"), data.get("arm")
        if not isinstance(run_id, str) or not valid_world_id(run_id) or type(arm_index) is not int or not 0 <= arm_index < 4:
            raise Rejected("Choose a valid completed Test Lab run and arm.")
        directory = lab._checked_run_directory(run_id)
        status = lab.status(run_id)
        if status.get("state") != "COMPLETE":
            raise Rejected("Only a completed Test Lab run can be reviewed as a profile template.")
        config_path = directory / "config.json"
        config_bytes = config_path.read_bytes()
        from .test_lab import validate_config
        config = validate_config(json.loads(config_bytes), mock_enabled=lab.mock_enabled)
        if config["device"] == "mock" or config["model"] == "mock:fixture":
            raise Rejected("Mock-only experiments cannot be promoted to a resident startup profile.")
        if arm_index >= len(config["arms"]):
            raise Rejected("That run does not contain the selected arm.")
        fixture_sha = status.get("fixture_sha256")
        if not isinstance(fixture_sha, str) or len(fixture_sha) != 64 or any(c not in "0123456789abcdef" for c in fixture_sha):
            raise Rejected("The completed run has no verified fixture hash.")
        arm = config["arms"][arm_index]
        profile = validate_profile({
            "version": 1, "name": f"{config['name']} · {arm['name']}",
            "cognitive": arm["cognitive"], "model": config["model"],
            "correspondence": arm["correspondence"],
            "model_settings": {key: config.get(key, default) for key, default in default_model_settings().items()},
            "provenance": {"kind": "test-lab-template", "run_id": run_id,
                           "fixture_sha256": fixture_sha,
                           "config_sha256": hashlib.sha256(config_bytes).hexdigest(),
                           "arm": arm["name"], "arm_index": arm_index + 1,
                           "journal_limit": arm["journal_limit"]},
        })
        return {"profile": profile, "source": {"run_id": run_id, "run_name": config["name"],
                "state": status["state"], "fixture_sha256": fixture_sha,
                "model": config["model"], "device": config["device"],
                "arm": arm["name"], "features": profile["cognitive"],
                "journal_limit": arm["journal_limit"],
                "correspondence": arm["correspondence"],
                "model_settings": profile["model_settings"],
                "excluded": ["resident identity", "world database", "memories", "journals",
                             "actions", "fixture data", "experiment results"]}}

    @staticmethod
    def seed_profiles(db):
        for raw in preset_profiles():
            profile = validate_profile(raw)
            db.execute("INSERT OR IGNORE INTO startup_profiles VALUES(?,?,?,?,?,?,?,?)",
                       (raw["id"], profile["version"], profile["name"],
                        json.dumps(profile["cognitive"]), profile["model"],
                        json.dumps(profile["model_settings"]), json.dumps(profile["provenance"]), utc()))

    def load_profile(self, identifier):
        if not valid_world_id(identifier):
            raise Rejected("Choose a listed startup profile.")
        with closing(readonly(self.path)) as db:
            row = db.execute("SELECT version,name,cognitive,model,model_settings,provenance FROM startup_profiles "
                             "WHERE id=?", (identifier,)).fetchone()
        if not row:
            raise Rejected("The startup profile is unavailable.")
        return validate_profile({"version": row[0], "name": row[1], "cognitive": json.loads(row[2]),
                                 "model": row[3], "model_settings": json.loads(row[4]),
                                 "provenance": json.loads(row[5])})

    def apply_profile(self, store, profile, profile_id=None):
        checked = validate_profile(profile)
        with store.transaction() as db:
            state = store.state(db)
            state["config"].update(checked["model_settings"])
            state["config"]["model"] = checked["model"]
            state["config"]["cognitive"] = checked["cognitive"].copy()
            store.save(db, state)
            db.execute("UPDATE world_metadata SET startup_profile=? WHERE id=1",
                       (json.dumps({"id": profile_id, **checked}, ensure_ascii=False),))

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

    def validate_startup_profile(self):
        with self.active.store.lock:
            raw = self.active.store.db.execute("SELECT startup_profile FROM world_metadata WHERE id=1").fetchone()[0]
            startup_raw = self.active.store.db.execute(
                "SELECT startup_parameters FROM world_metadata WHERE id=1").fetchone()[0]
        profile = json.loads(raw or "{}")
        if not profile:
            valid_profile = False
        else:
            validate_profile(profile)
            valid_profile = True
        startup = json.loads(startup_raw or "{}")
        if startup:
            selection = startup.get("welcome_letter") if isinstance(startup, dict) else None
            if (startup.get("version") != 1 or not isinstance(selection, dict)
                    or type(selection.get("enabled")) is not bool):
                raise RuntimeError("World startup parameters are malformed or unsupported.")
            if selection.get("enabled"):
                artifact_id, _, digest = welcome.specification(selection)
                if selection.get("sha256") != digest:
                    raise RuntimeError("World welcome-letter version or integrity hash is unsupported.")
                with self.active.store.lock:
                    identity = self.active.store.state(self.active.store.db)["identity"]
                    item = self.active.store.db.execute("SELECT event_id FROM artifacts WHERE id=?",
                                                        (artifact_id,)).fetchone()
                    delivered = startup.get("welcome_letter", {}).get("delivered") is True
                    delivery_event = startup.get("welcome_letter", {}).get("delivery_event")
                    if identity:
                        if not delivered or item is None or item[0] != delivery_event:
                            raise RuntimeError("World welcome-letter delivery state is inconsistent.")
                        if welcome.verify(self.active.store.db) is None:
                            raise RuntimeError("World welcome letter is unavailable after delivery.")
                    elif delivered or item is not None:
                        raise RuntimeError("World has a welcome letter before resident awakening.")
            else:
                with self.active.store.lock:
                    item = self.active.store.db.execute("SELECT id FROM artifacts WHERE id IN (?,?)",
                                                        (welcome.LETTER_ID, "welcome-letter-v2")).fetchone()
                if item:
                    raise RuntimeError("A disabled welcome letter unexpectedly exists in this world.")
        # This is provenance for the settings selected at creation time. Residents and
        # owners may change world settings later; startup never reapplies this snapshot.
        return valid_profile

    def execute(self, action, data, factory, prepare, attach):
        if action not in FIELD_SETS or data.keys() - {"world", "revision"} - FIELD_SETS[action]:
            raise Rejected("Unknown World Manager operation or fields.")
        current = self.selection()
        if current is None:
            if action != "create" or data.get("world") is not None or data.get("revision") is not None:
                raise Rejected("Create the first world from the empty World Laboratory.")
            if data.get("classification") not in {"test", "permanent"}:
                raise Rejected("Choose a test or permanent first world.")
            if data.get("terrain", "new") == "reuse":
                raise Rejected("There is no previous terrain to reuse.")
            item = self.spawn(data, None)
            try:
                with self.update() as db:
                    self.insert(db, item)
                    db.execute("INSERT INTO world_lab(world,classification) VALUES(?,?)",
                               (item.id, data["classification"]))
                    db.execute("INSERT INTO selection VALUES(1,?,?)", (item.id, item.id))
                    self.audit(db, "create", item.id, item.id)
            except BaseException:
                target = deletion_directory(self.base, item)
                shutil.rmtree(target)
                raise
            self.active = self.open(item, factory)
            attach(self.active, prepare(item))
            self.active.release_hold()
            return {"created": item.id, **self.describe()}
        if data.get("world") != current.id or data.get("revision") != self.active.runtime_id:
            raise Rejected("The selected world changed. Refresh World Manager.")
        if action == "checkpoint":
            saved = self.checkpoint(self.active.store, data.get("name"))
            return {"checkpoint": saved, **self.describe()}
        if action == "create":
            classification = data.get("classification", "permanent")
            if classification not in {"test", "permanent"}:
                raise Rejected("Choose a test or permanent world.")
            item = self.spawn(data, current)
            try:
                with self.update() as db:
                    self.insert(db, item)
                    db.execute("INSERT INTO world_lab(world,classification) VALUES(?,?)", (item.id, classification))
                    self.audit(db, action, current.id, item.id)
            except BaseException:
                safe = checked_path(self.base, item).parent
                if safe.exists() and safe.resolve().parent == (directory(self.base) / "worlds").resolve():
                    shutil.rmtree(safe, ignore_errors=True)
                raise
            return {"created": item.id, **self.describe()}
        if action == "create-matched":
            confirm(data)
            count = data.get("count", 2)
            if type(count) is not int or not 2 <= count <= 4:
                raise Rejected("Create two to four matched test worlds.")
            base_name = label(data.get("name"))
            definition = data.get("world_definition") or {}
            seed = definition.get("seed") if isinstance(definition, dict) and definition.get("seed") is not None else secrets.randbits(32)
            group = uuid.uuid4().hex
            created = []
            committed = False
            try:
                for index in range(count):
                    item = self.spawn({**data, "name": f"{base_name} {index + 1}",
                                       "terrain": "custom", "seed": seed, "classification": "test"}, current)
                    created.append(item)
                digests = []
                for item in created:
                    path = checked_path(self.base, item)
                    with closing(readonly(path)) as source:
                        state = verify(source, full=True)
                        region = source.execute("SELECT seed FROM region WHERE id='midgard'").fetchone()[0]
                        definition = json.loads(source.execute("SELECT configuration FROM world_definition WHERE id=1").fetchone()[0])
                    digest = hashlib.sha256(json.dumps({"state": state, "terrain_seed": region,
                        "world_definition": definition,
                        "library_manifest": "vesper-library-expansion-001"}, sort_keys=True).encode()).hexdigest()
                    digests.append(digest)
                if len(set(digests)) != 1:
                    raise RuntimeError("Matched worlds did not start from identical simulation state.")
                with self.update() as db:
                    for item in created:
                        self.insert(db, item)
                        db.execute("INSERT INTO world_lab VALUES(?,?,?,?)", (item.id, "test", group, digests[0]))
                        self.audit(db, "create-matched", current.id, item.id)
                committed = True
                return {"created": [item.id for item in created], "starting_hash": digests[0], **self.describe()}
            except BaseException:
                if not committed:
                    root = (directory(self.base) / "worlds").resolve()
                    for item in created:
                        target = checked_path(self.base, item).parent
                        if target.exists() and target.resolve().parent == root and not target.is_symlink():
                            shutil.rmtree(target)
                raise
        if action == "delete":
            confirm(data)
            item = self.find(data.get("target"))
            if item.id == current.id:
                raise Rejected("Pause or switch away before deleting the selected world.")
            with closing(readonly(self.path)) as db:
                if db.execute("SELECT 1 FROM saved_worlds WHERE forked_from=?", (item.id,)).fetchone():
                    raise Rejected("A saved world depends on this lineage; delete or preserve it first.")
            device_root = self.base.parent / ".watchtower"
            if device_root.exists() and any(device_root.glob(item.id + ".sqlite3*")):
                raise Rejected("This world has WATCHTOWER device data. Revoke and retire its grants before deletion.")
            target = deletion_directory(self.base, item)
            self.verify_world(item)
            with closing(Store(checked_path(self.base, item), create=False, expected_world=item.id)):
                pass  # Refuse an active process lease and verify the database before moving it.
            tombstone = target.with_name("delete-" + item.id)
            if tombstone.exists():
                raise Rejected("An interrupted deletion needs operator review.")
            target.rename(tombstone)
            try:
                with self.update() as db:
                    db.execute("DELETE FROM named_checkpoints WHERE world=?", (item.id,))
                    db.execute("DELETE FROM world_lab WHERE world=?", (item.id,))
                    db.execute("UPDATE selection SET base=selected WHERE base=?", (item.id,))
                    db.execute("DELETE FROM saved_worlds WHERE id=?", (item.id,))
                    self.audit(db, "delete", current.id, item.id)
            except BaseException:
                tombstone.rename(target)
                raise
            shutil.rmtree(tombstone)
            return {"deleted": item.id, **self.describe()}
        if action == "profile-save":
            identifier = self.save_profile(data.get("profile"))
            return {"profile_id": identifier, **self.describe()}
        if action == "behavior":
            limit = data.get("limit")
            if limit is not None and (type(limit) is not int or not 0 <= limit <= 1000):
                raise Rejected("Journal allowance must be unlimited or 0–1,000 entries per world hour.")
            with self.active.store.transaction() as db:
                state = self.active.store.state(db)
                state["config"]["behavior"] = {"version": 1, "journal_limit": limit}
                self.active.store.event(db, state, "administrator", "behavior", "Journal allowance updated.",
                                        journal_limit=limit)
                self.active.store.save(db, state)
            with self.update() as db:
                self.audit(db, "behavior", current.id, str(limit))
            return self.describe()
        if action == "correspondence":
            value = data.get("mode")
            if value not in mail.MODES:
                raise Rejected("Choose a supported correspondence availability mode.")
            with self.active.store.transaction() as db:
                state = self.active.store.state(db)
                state["config"]["correspondence"] = value
                self.active.store.event(db, state, "administrator", "correspondence",
                                        "Correspondence availability updated.", mode=value)
                self.active.store.save(db, state)
            with self.update() as db:
                self.audit(db, "correspondence", current.id, value)
            return self.describe()
        if action == "profile-template-preview":
            return self.preview_test_lab_profile(getattr(self, "test_lab", None), data)
        if action == "profile-export":
            from .test_lab import validate_config
            with self.active.store.lock:
                state = self.active.store.state(self.active.store.db)
            settings = {key: state["config"].get(key, value)
                        for key, value in default_model_settings().items()}
            config = validate_config({"name": current.label[:50] + " · startup comparison",
                "model": state["config"].get("model", "qwen3.8:27b"),
                "device": "cpu", "cpu_threads": 8, "context": settings["context"],
                "tokens": settings["tokens"], "temperature": settings["temperature"],
                "thinking": settings["thinking"], "decisions": 50, "fixture": "fresh",
                "speed": "fast", "arms": [{"name": "World settings", "opportunities": True,
                    "habituation": False, "cognitive": cognitive_flags(state["config"]),
                    "journal_limit": state["config"].get("behavior", {}).get("journal_limit"),
                    "correspondence": mail.mode(state)}]})
            return {"config": config, "source_world": current.id,
                    "excluded": ["identity", "memories", "journals", "events", "world database"]}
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
