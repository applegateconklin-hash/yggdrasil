"""Explicit SQLite schema upgrades. Startup verifies instead of upgrading."""

import json
import sqlite3
import uuid
from datetime import datetime, timezone

from .foundry import initialize as initialize_foundry
from .mimir import initialize as initialize_mimir
from .cognitive import initialize as initialize_cognitive, initialize_exposures, initialize_step_prerequisites
from .research import TABLES as RESEARCH_TABLES, initialize as initialize_research
from .prospective import initialize as initialize_prospective
from .associative import initialize as initialize_associative

CURRENT_VERSION = 20
LEGACY_TABLES = ("world", "events", "memories", "artifacts", "messages", "decisions")
LEGACY_FIELDS = {"tick", "config", "identity", "place", "activity", "visitor", "relationship", "recent_readings"}


def version(db):
    return db.execute("PRAGMA user_version").fetchone()[0]


def require_integrity(db, *, full=False):
    pragma = "integrity_check" if full else "quick_check"
    if list(db.execute(f"PRAGMA {pragma}").fetchone()) != ["ok"] or db.execute("PRAGMA foreign_key_check").fetchone():
        raise RuntimeError("World snapshot failed integrity checks.")


def verify(db, *, expected=CURRENT_VERSION, full=False):
    actual = version(db)
    if actual != expected or not 1 <= actual <= CURRENT_VERSION:
        hint = " Prepare a verified staged migration with tools.preserve." if actual == 1 else ""
        raise RuntimeError(f"Unsupported world schema {actual}. Expected {expected}.{hint}")
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if not set(LEGACY_TABLES) <= tables:
        raise RuntimeError("World snapshot is missing required tables.")
    rows = db.execute("SELECT id, state FROM world").fetchall()
    if len(rows) != 1 or rows[0][0] != 1:
        raise RuntimeError("Expected exactly one world state row.")
    state = json.loads(rows[0][1])
    if (not isinstance(state, dict) or not LEGACY_FIELDS <= state.keys()
            or not isinstance(state["config"], dict) or not isinstance(state["activity"], dict)):
        raise RuntimeError("World snapshot failed state validation.")
    resident = state["identity"]
    if resident is not None and (
        not isinstance(resident, dict) or not isinstance(resident.get("id"), str) or not resident["id"]
        or not isinstance(resident.get("name"), str) or not resident["name"]
    ):
        raise RuntimeError("World snapshot has an invalid resident identity.")
    if actual >= 2:
        if not {"world_metadata", "schema_migrations"} <= tables:
            raise RuntimeError("World snapshot is missing its lineage or migration history.")
        metadata = db.execute("SELECT id, world_id, resident_id FROM world_metadata").fetchall()
        ledger = {row[0] for row in db.execute("SELECT version FROM schema_migrations")}
        if (len(metadata) != 1 or metadata[0][0] != 1
                or not valid_world_id(metadata[0][1]) or not metadata[0][2]
                or (resident and metadata[0][2] != resident["id"])
                or ledger != set(range(2, actual + 1))):
            raise RuntimeError("World snapshot has inconsistent lineage or migration history.")
    if actual >= 3:
        if not {"region", "discovered_places"} <= tables:
            raise RuntimeError("World snapshot is missing the region or discovery records.")
        region = db.execute("SELECT id, seed, generator FROM region").fetchall()
        if len(region) != 1 or region[0][0] != "midgard" or region[0][2] != 1:
            raise RuntimeError("World snapshot has an incompatible region.")
    if actual >= 4:
        if "ecology" not in tables or not db.execute("SELECT 1 FROM ecology WHERE id=1").fetchone():
            raise RuntimeError("World snapshot is missing its ecology state.")
    if actual >= 5 and not {"memory_terms", "profile_history"} <= tables:
        raise RuntimeError("World snapshot is missing its memory index or authored profile history.")
    if actual >= 6 and not {"visits", "live_turns"} <= tables:
        raise RuntimeError("World snapshot is missing its conversation records.")
    if actual >= 7 and not {"mail", "mail_preferences"} <= tables:
        raise RuntimeError("World snapshot is missing its correspondence tables.")
    if actual >= 8 and not {
        "library_works", "reading_progress", "reading_notes", "inventory", "harvested", "world_items",
        "offerings", "proposals", "artifact_versions",
    } <= tables:
        raise RuntimeError("World snapshot is missing its library or stewardship data.")
    if actual >= 9 and not {"actors", "companion", "companion_interactions", "memory_owners", "event_witnesses"} <= tables:
        raise RuntimeError("World snapshot is missing actor or companion records.")
    if actual >= 10 and (not RESEARCH_TABLES <= tables or not db.execute("SELECT 1 FROM ia_runtime WHERE id=1").fetchone()):
        raise RuntimeError("World snapshot is missing Internet Archive reading records.")
    if actual >= 11 and "foundry_deliveries" not in tables:
        raise RuntimeError("World snapshot is missing Foundry deliveries.")
    if actual >= 12 and not {"local_passages", "intentions"} <= tables:
        raise RuntimeError("World snapshot is missing MIMIR progress records.")
    if actual >= 13 and not {"cognitive_memory_index", "intention_steps"} <= tables:
        raise RuntimeError("World snapshot is missing cognitive workspace records.")
    if actual >= 14 and "cognitive_exposures" not in tables:
        raise RuntimeError("World snapshot is missing cognitive exposure records.")
    if actual >= 15 and "prerequisite_step" not in {
            row[1] for row in db.execute("PRAGMA table_info(intention_steps)")}:
        raise RuntimeError("World snapshot is missing project prerequisite links.")
    if actual >= 16 and "startup_profile" not in {
            row[1] for row in db.execute("PRAGMA table_info(world_metadata)")}:
        raise RuntimeError("World snapshot is missing startup profile metadata.")
    if actual >= 17 and "startup_parameters" not in {
            row[1] for row in db.execute("PRAGMA table_info(world_metadata)")}:
        raise RuntimeError("World snapshot is missing startup parameter metadata.")
    if actual >= 18:
        if "world_definition" not in tables:
            raise RuntimeError("World snapshot is missing its versioned world definition.")
        from .world_types import WorldDefinitionError, from_configuration
        row = db.execute("SELECT version,world_type,environment_preset,seed,configuration FROM world_definition WHERE id=1").fetchone()
        region_seed = db.execute("SELECT seed FROM region WHERE id='midgard'").fetchone()
        try:
            configuration = json.loads(row[4]) if row else None
            definition = from_configuration(configuration) if configuration else None
        except (ValueError, TypeError, KeyError, WorldDefinitionError) as exc:
            raise RuntimeError("World snapshot has an invalid world definition.") from exc
        if (row is None or row[0] != 1 or region_seed is None or row[3] != region_seed[0]
                or (definition.world_type, definition.environment_preset, definition.seed) != (row[1], row[2], row[3])):
            raise RuntimeError("World definition and persistent terrain seed disagree.")
    if actual >= 19 and not {"prospective_intentions", "prospective_revisions", "prospective_retrievals"} <= tables:
        raise RuntimeError("World snapshot is missing prospective memory records.")
    if actual >= 20 and not {"associations", "association_revisions", "association_links", "association_retrievals"} <= tables:
        raise RuntimeError("World snapshot is missing associative memory records.")
    require_integrity(db, full=full)
    return state


def valid_world_id(value):
    return isinstance(value, str) and len(value) == 32 and all(digit in "0123456789abcdef" for digit in value)


def initialize_lineage(db):
    state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
    resident = state["identity"]
    db.execute("CREATE TABLE world_metadata (id INTEGER PRIMARY KEY CHECK(id=1), "
               "world_id TEXT NOT NULL UNIQUE, resident_id TEXT NOT NULL)")
    db.execute("INSERT INTO world_metadata(id, world_id, resident_id) VALUES (1, ?, ?)",
               (uuid.uuid4().hex, resident["id"] if resident else "resident-" + uuid.uuid4().hex))
    db.execute("CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_utc TEXT NOT NULL)")


def initialize_startup_profile_metadata(db):
    """Add an optional profile snapshot without changing an existing world's settings."""
    db.execute("ALTER TABLE world_metadata ADD COLUMN startup_profile TEXT NOT NULL DEFAULT '{}'")


def initialize_startup_parameters(db):
    """Keep prior worlds unconfigured; new-store initialization records its explicit defaults."""
    db.execute("ALTER TABLE world_metadata ADD COLUMN startup_parameters TEXT NOT NULL DEFAULT '{}'")


def initialize_world_definition(db):
    """Add a backward-compatible MIDGARD definition without rewriting resident state."""
    from .world_types import encode, normalize_configuration
    seed = db.execute("SELECT seed FROM region WHERE id='midgard'").fetchone()[0]
    config = normalize_configuration(world_type="MIDGARD", preset="DEFAULT", seed=seed)
    db.execute("CREATE TABLE world_definition (id INTEGER PRIMARY KEY CHECK(id=1), version INTEGER NOT NULL, "
               "world_type TEXT NOT NULL, environment_preset TEXT NOT NULL, seed INTEGER NOT NULL, "
               "configuration TEXT NOT NULL CHECK(json_valid(configuration)))")
    db.execute("INSERT INTO world_definition VALUES (1,1,?,?,?,?)",
               (config["world_type"], config["environment_preset"], seed, encode(config)))


def record_step(db, target):
    db.execute("INSERT INTO schema_migrations VALUES (?, ?)",
               (target, datetime.now(timezone.utc).isoformat(timespec="milliseconds")))
    db.execute(f"PRAGMA user_version = {target}")


def initialize_region(db):
    lineage = db.execute("SELECT world_id FROM world_metadata WHERE id=1").fetchone()[0]
    db.execute("CREATE TABLE region (id TEXT PRIMARY KEY, seed INTEGER NOT NULL, generator INTEGER NOT NULL)")
    db.execute("INSERT INTO region VALUES ('midgard', ?, 1)", (int(lineage[:8], 16),))
    db.execute("CREATE TABLE discovered_places (actor TEXT NOT NULL, place TEXT NOT NULL, "
               "event_id INTEGER REFERENCES events(id), PRIMARY KEY(actor, place))")
    # Legacy anchors can be recognized from the resident's experience. No fabricated discovery event.
    state = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])
    if state["identity"]:
        locations = {state["activity"].get("origin", state["place"])
                     if state["activity"]["kind"] == "moving" else state["place"]}
        for row in db.execute("SELECT details FROM events WHERE kind='resident_arrived' ORDER BY id"):
            spot = json.loads(row[0]).get("place")
            if isinstance(spot, str):
                locations.add(spot)
        db.executemany("INSERT INTO discovered_places VALUES (?, ?, NULL)",
                       [(state["identity"]["id"], name) for name in sorted(locations)])


def initialize_ecology(db):
    from .ecology import DEFAULT_POPULATIONS, habitat_for, initial_wildlife
    seed = db.execute("SELECT seed FROM region WHERE id='midgard'").fetchone()[0]
    tick = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])["tick"]
    animals = initial_wildlife(habitat_for(seed))
    for animal in animals:
        animal["next"] += tick
    db.execute("CREATE TABLE ecology (id INTEGER PRIMARY KEY CHECK(id=1), "
               "state TEXT NOT NULL CHECK(json_valid(state)))")
    db.execute("INSERT INTO ecology VALUES (1, ?)", (json.dumps({
        "populations": DEFAULT_POPULATIONS, "animals": animals, "transitions": 0
    }, separators=(",", ":")),))


def initialize_memory(db):
    from .memory import index_memory
    db.execute("CREATE TABLE memory_terms (term TEXT NOT NULL, memory_id INTEGER NOT NULL "
               "REFERENCES memories(id) ON DELETE CASCADE, PRIMARY KEY(term, memory_id)) WITHOUT ROWID")
    for memory_id, content in db.execute("SELECT id, content FROM memories"):
        index_memory(db, memory_id, content)
    db.execute("CREATE TABLE profile_history (event_id INTEGER PRIMARY KEY REFERENCES events(id), "
               "resident TEXT NOT NULL, category TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, "
               "evidence INTEGER REFERENCES events(id))")
    resident = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])["identity"]
    if resident is None:
        return
    identifier = resident["id"]
    for event, value in db.execute("SELECT event_id, content FROM memories WHERE kind='self-description'"):
        db.execute("INSERT INTO profile_history VALUES (?, ?, 'self', 'Self-description', ?, NULL)",
                   (event, identifier, value))
    # Genesis recorded each authored profile change as a decision and a linked memory.
    for event, summary, details, value in db.execute(
        "SELECT e.id, e.summary, e.details, m.content FROM events e JOIN memories m ON m.event_id=e.id "
        "WHERE e.origin='inhabitant' AND e.kind='profile' AND m.kind='interpretation'"
    ):
        record = json.loads(details)
        category = record.get("category")
        if category not in {"self", "interest", "preference", "goal", "project", "relationship"}:
            continue
        prefix = f"Revised {category} notes for "
        if not summary.startswith(prefix) or not summary.endswith("."):
            continue
        title = summary[len(prefix):-1]
        marker = f"{category}: {title}. "
        if not title or not value.startswith(marker):
            continue
        evidence = record.get("evidence")
        if evidence is not None and (type(evidence) is not int
                                     or not db.execute("SELECT 1 FROM events WHERE id=?", (evidence,)).fetchone()):
            evidence = None
        db.execute("INSERT OR IGNORE INTO profile_history VALUES (?, ?, ?, ?, ?, ?)",
                   (event, identifier, category, title, value[len(marker):], evidence))
    current = resident.get("description_event")
    if current:
        db.execute("INSERT OR IGNORE INTO profile_history VALUES (?, ?, 'self', 'Self-description', ?, NULL)",
                   (current, identifier, resident["description"]))
    for category in ("interest", "preference", "goal", "project", "relationship"):
        for item in resident.get(category, []):
            db.execute("INSERT OR IGNORE INTO profile_history VALUES (?, ?, ?, ?, ?, ?)",
                       (item["event_id"], identifier, category, item["title"], item["body"], item["evidence"]))


from .conversation import initialize as initialize_conversation
from .mail import initialize as initialize_mail
from .knowledge import initialize as initialize_library
from .making import initialize as initialize_making
from .companion import initialize as initialize_companion


def initialize_creation(db):
    initialize_library(db)
    initialize_making(db)


STEPS = {2: initialize_lineage, 3: initialize_region, 4: initialize_ecology, 5: initialize_memory,
         6: initialize_conversation, 7: initialize_mail, 8: initialize_creation, 9: initialize_companion,
         10: initialize_research, 11: initialize_foundry, 12: initialize_mimir,
         13: initialize_cognitive, 14: initialize_exposures, 15: initialize_step_prerequisites,
         16: initialize_startup_profile_metadata, 17: initialize_startup_parameters,
         18: initialize_world_definition, 19: initialize_prospective, 20: initialize_associative}


def upgrade(db):
    """Upgrade an existing staging database. All steps commit together."""
    if db.in_transaction:
        raise RuntimeError("Finish the existing transaction before upgrading.")
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("BEGIN IMMEDIATE")
    with db:
        previous = version(db)
        if not 1 <= previous <= CURRENT_VERSION:
            raise RuntimeError(f"Cannot upgrade world schema {previous}.")
        verify(db, expected=previous, full=True)
        for target in range(previous + 1, CURRENT_VERSION + 1):
            STEPS[target](db)
            record_step(db, target)
        verify(db, full=True)
    return previous
