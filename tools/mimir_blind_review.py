"""Prepare a blinded, review-only journal packet from sealed synthetic arm records.

This offline tool does not score themes or open an owner world. A caller must
provide a synthetic fixture marker, exact input hashes and durable action logs.
"""

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path, PurePosixPath
import random
import re
import sqlite3

from yggdrasil.migrations import CURRENT_VERSION, verify


FORMAT = "yggdrasil-synthetic-review-v1"
MAX_MANIFEST = 32_768
MAX_DATABASE = 512 * 1024 * 1024
MAX_TRACE = 8 * 1024 * 1024
MAX_ACTIONS = 200
MAX_JOURNALS = 200
MAX_TEXT = 1_000_000
MAX_ROOT_FILES = 256
MAX_ROOT_BYTES = 2 * 1024 * 1024 * 1024
MAX_PREFIX_ROWS = 100_000
MAX_PREFIX_BYTES = 16 * 1024 * 1024


class ReviewError(ValueError):
    pass


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ReviewError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def parse_json(raw):
    try:
        return json.loads(raw, object_pairs_hook=unique_pairs,
                          parse_constant=lambda value: (_ for _ in ()).throw(ReviewError(value)))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ReviewError("Invalid UTF-8 JSON evidence.") from exc


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def inventory(root):
    entries = {}
    total = 0
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ReviewError("Sealed evidence symlinks are refused.")
        if path.is_dir():
            entries[relative] = {"kind": "directory"}
        elif path.is_file():
            size = path.stat().st_size
            total += size
            if total > MAX_ROOT_BYTES:
                raise ReviewError("Sealed evidence exceeds its byte budget.")
            entries[relative] = {"kind": "file", "size": size, "sha256": digest(path)}
        else:
            raise ReviewError("Unexpected sealed evidence entry.")
        if len(entries) > MAX_ROOT_FILES:
            raise ReviewError("Sealed evidence exceeds its file budget.")
    return entries


def checked_file(root, relative, expected, limit):
    if (not isinstance(relative, str) or not relative or "\\" in relative or
            not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected)):
        raise ReviewError("Evidence path or digest is invalid.")
    part = PurePosixPath(relative)
    if part.is_absolute() or any(item in {".", ".."} for item in part.parts):
        raise ReviewError("Evidence must use a relative path inside the sealed root.")
    path = root.joinpath(*part.parts)
    current = root
    for item in part.parts:
        current = current / item
        if current.is_symlink():
            raise ReviewError("Evidence symlinks are refused.")
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root) or not resolved.is_file() or resolved.stat().st_size > limit:
        raise ReviewError("Evidence path escapes its root or exceeds its size budget.")
    if digest(resolved) != expected:
        raise ReviewError("Evidence SHA-256 does not match the manifest.")
    if any(resolved.with_name(resolved.name + suffix).exists()
           for suffix in ("-wal", "-shm", "-journal")):
        raise ReviewError("Seal SQLite WAL, SHM and rollback journal files before review.")
    return resolved


def immutable_database(path):
    # WAL/SHM sidecars were rejected before this connection. Ordinary mode=ro
    # can create them on a WAL-mode database and mutate the sealed input root.
    return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0.25)


def historical_prefix(db, high):
    """Fingerprint append-only evidence present at the fixture event boundary."""
    queries = {
        "events": ("SELECT id,tick,utc,origin,kind,summary,details FROM events "
                   "WHERE id<=? ORDER BY id"),
        "decisions": ("SELECT id,event_id,model FROM decisions "
                      "WHERE event_id<=? ORDER BY event_id,id"),
        "artifact_versions": ("SELECT artifact,event_id,author,kind,title,body,folder,shared "
                              "FROM artifact_versions WHERE event_id<=? ORDER BY event_id,artifact"),
        "memories": ("SELECT id,event_id,kind,content FROM memories "
                     "WHERE event_id<=? ORDER BY event_id,id"),
    }
    hash_state = hashlib.sha256()
    count = byte_count = 0
    for table, query in queries.items():
        hash_state.update(table.encode("ascii") + b"\0")
        for row in db.execute(query, (high,)):
            count += 1
            encoded = json.dumps(tuple(row), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            byte_count += len(encoded)
            if count > MAX_PREFIX_ROWS or byte_count > MAX_PREFIX_BYTES:
                raise ReviewError("Historical fixture prefix exceeds the review budget.")
            hash_state.update(len(encoded).to_bytes(4, "big") + encoded)
    return hash_state.digest()


def sealed_world(path):
    with closing(immutable_database(path)) as db:
        db.row_factory = sqlite3.Row
        state = verify(db, expected=CURRENT_VERSION, full=True)
        if state["config"].get("qualification_synthetic") is not True:
            raise ReviewError("Only explicitly marked disposable synthetic worlds are accepted.")
        lineage = db.execute("SELECT world_id,resident_id FROM world_metadata WHERE id=1").fetchone()
        high = db.execute("SELECT coalesce(max(id),0) FROM events").fetchone()[0]
        return dict(state), tuple(lineage), high, historical_prefix(db, high)


def read_trace(path):
    raw = path.read_bytes()
    try:
        lines = raw.decode("utf-8").splitlines()
    except UnicodeDecodeError as exc:
        raise ReviewError("Trace is not UTF-8.") from exc
    if not 1 <= len(lines) <= MAX_ACTIONS or any(not line.strip() for line in lines):
        raise ReviewError("Trace action count or line format is invalid.")
    actions = [parse_json(line) for line in lines]
    if any(not isinstance(item, dict) for item in actions):
        raise ReviewError("Trace actions must be JSON objects.")
    return actions


def original_reflections(db, resident, rows):
    journals = {}
    for event in rows:
        if event["kind"] != "reflect":
            continue
        versions = db.execute(
            "SELECT v.artifact,v.author,v.kind,v.title,v.body,a.event_id "
            "FROM artifact_versions v JOIN artifacts a ON a.id=v.artifact WHERE v.event_id=?",
            (event["id"],)).fetchall()
        if (len(versions) != 1 or versions[0]["author"] != resident or
                versions[0]["kind"] != "reflect" or versions[0]["event_id"] != event["id"] or
                not isinstance(versions[0]["title"], str) or
                not isinstance(versions[0]["body"], str)):
            raise ReviewError("Reflection lacks one original resident-authored artifact version.")
        journals[event["id"]] = dict(versions[0])
    return journals


def validate_arm(path, trace_path, after, through, fixture_lineage, fixture_high, fixture_prefix):
    if (type(after) is not int or type(through) is not int or after != fixture_high or
            through <= after):
        raise ReviewError("Arm event bounds do not match the sealed fixture.")
    state, lineage, high, _ = sealed_world(path)
    if lineage != fixture_lineage or high != through:
        raise ReviewError("Arm lineage or final event boundary differs from its fixture.")
    with closing(immutable_database(path)) as db:
        if historical_prefix(db, fixture_high) != fixture_prefix:
            raise ReviewError("Arm historical evidence prefix differs from its fixture.")
    actions = read_trace(trace_path)
    with closing(immutable_database(path)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT id,tick,kind,summary,details FROM events "
            "WHERE origin='inhabitant' AND id>? AND id<=? ORDER BY id", (after, through)).fetchall()
        if len(rows) != len(actions):
            raise ReviewError("Trace is missing or adds a durable resident action.")
        seen = set()
        for action, row in zip(actions, rows):
            identifier = action.get("event_id")
            details = parse_json(row["details"])
            if (type(identifier) is not int or identifier in seen or identifier != row["id"] or
                    action.get("tick") != row["tick"] or action.get("kind") != row["kind"] or
                    action.get("summary") != row["summary"] or action.get("details") != details):
                raise ReviewError("Trace action is duplicate, missing, foreign or reordered.")
            seen.add(identifier)
            decisions = db.execute("SELECT id FROM decisions WHERE event_id=?", (identifier,)).fetchall()
            if len(decisions) != 1 or details.get("decision") != decisions[0]["id"]:
                raise ReviewError("Action lacks one matching durable decision identity.")
        journals = original_reflections(db, lineage[1], rows)
    if len(journals) > MAX_JOURNALS or sum(len(v["title"]) + len(v["body"]) for v in journals.values()) > MAX_TEXT:
        raise ReviewError("Journal packet exceeds its review budget; refuse truncation.")
    return state["identity"]["name"], actions, journals


def redact_name(value, name):
    return re.sub(r"\b" + re.escape(name) + r"\b", "[resident]", value, flags=re.IGNORECASE)


def serialize(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")


def prepare(manifest_path, output):
    manifest_path = Path(manifest_path).resolve(strict=True)
    if manifest_path.stat().st_size > MAX_MANIFEST:
        raise ReviewError("Manifest exceeds its size budget.")
    root = manifest_path.parent
    before_inventory = inventory(root)
    manifest = parse_json(manifest_path.read_bytes())
    if (not isinstance(manifest, dict) or manifest.get("format") != FORMAT or
            manifest.get("synthetic") is not True or type(manifest.get("seed")) is not int or
            not isinstance(manifest.get("fixture"), dict) or
            not isinstance(manifest.get("arms"), list) or len(manifest["arms"]) != 2):
        raise ReviewError("Expected a sealed two-arm synthetic review manifest.")
    fixture = manifest["fixture"]
    source = checked_file(root, fixture.get("database"), fixture.get("sha256"), MAX_DATABASE)
    _, lineage, high, fixture_prefix = sealed_world(source)
    arms = []
    files = {manifest_path: digest(manifest_path)}

    def register(path, expected):
        if path in files or any(path.samefile(existing) for existing in files):
            raise ReviewError("Sealed inputs must refer to distinct physical files; aliases are refused.")
        files[path] = expected

    register(source, fixture["sha256"])
    sides = set()
    for arm in manifest["arms"]:
        if not isinstance(arm, dict) or not isinstance(arm.get("side"), str) or not arm["side"]:
            raise ReviewError("Arm side must be a private nonempty label.")
        sides.add(arm["side"])
        world = checked_file(root, arm.get("database"), arm.get("database_sha256"), MAX_DATABASE)
        trace = checked_file(root, arm.get("actions"), arm.get("actions_sha256"), MAX_TRACE)
        register(world, arm["database_sha256"])
        register(trace, arm["actions_sha256"])
        name, actions, journals = validate_arm(world, trace, arm.get("after_event"),
                                               arm.get("through_event"), lineage, high, fixture_prefix)
        arms.append({"side": arm["side"], "name": name, "actions": actions,
                     "journals": journals, "world": world, "trace": trace})
    if len(sides) != 2:
        raise ReviewError("Arm sides must be distinct.")
    order = list(range(2))
    random.Random(manifest["seed"]).shuffle(order)
    reviewer = {"format": "yggdrasil-blind-journal-packet-v1", "purpose": "review_only",
                "rubric": {"repeat_without_new_evidence": "Same subject without new grounded information or progress",
                           "grounded_continuation": "Same subject with new evidence or meaningful progress",
                           "distinct_topic": "Different subject", "ambiguous": "Insufficient context to decide"},
                "arms": []}
    private = {"format": "yggdrasil-blind-journal-map-v1", "seed": manifest["seed"],
               "manifest_sha256": digest(manifest_path), "fixture_sha256": digest(source), "arms": []}
    for position, source_index in enumerate(order):
        arm = arms[source_index]
        blind_id = "AB"[position]
        entries, links = [], []
        for index, action in enumerate(arm["actions"]):
            source_event = action["event_id"]
            if source_event not in arm["journals"]:
                continue
            version = arm["journals"][source_event]
            ref = f"{blind_id}-{len(entries) + 1:03d}"
            context = [{"kind": item["kind"], "outcome": redact_name(item["summary"], arm["name"])}
                       for item in arm["actions"][max(0, index - 3):index]]
            entries.append({"ref": ref, "sequence": len(entries) + 1,
                            "title": redact_name(version["title"], arm["name"]),
                            "body": redact_name(version["body"], arm["name"]),
                            "preceding_actions": context,
                            "assessment": None, "comparison_ref": None, "uncertainty": None})
            links.append({"ref": ref, "event_id": source_event,
                          "decision_id": action["details"]["decision"],
                          "artifact": version["artifact"], "version_event": source_event})
        reviewer["arms"].append({"blind_id": blind_id, "journals": entries})
        private["arms"].append({"blind_id": blind_id, "side": arm["side"],
                                "database": arm["world"].relative_to(root).as_posix(),
                                "database_sha256": digest(arm["world"]),
                                "actions": arm["trace"].relative_to(root).as_posix(),
                                "actions_sha256": digest(arm["trace"]), "entries": links})
    for path, expected in files.items():
        if digest(path) != expected:
            raise ReviewError("An input changed while the packet was prepared.")
    reviewer_bytes = serialize(reviewer)
    private["reviewer_sha256"] = hashlib.sha256(reviewer_bytes).hexdigest()
    if inventory(root) != before_inventory:
        raise ReviewError("Sealed evidence directory contents changed during review.")
    output = Path(output).resolve()
    if output.is_relative_to(root):
        raise ReviewError("Review output must not alter the sealed evidence root.")
    output.mkdir(parents=True, exist_ok=False)
    (output / "reviewer.json").write_bytes(reviewer_bytes)
    (output / "private-map.json").write_bytes(serialize(private))
    return {"journals": sum(len(arm["journals"]) for arm in reviewer["arms"]),
            "reviewer_sha256": private["reviewer_sha256"], "output": str(output)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="Explicit synthetic sealed-pair manifest")
    parser.add_argument("output", type=Path, help="New directory outside the sealed evidence root")
    args = parser.parse_args()
    print(json.dumps(prepare(args.manifest, args.output), sort_keys=True))


if __name__ == "__main__":
    main()
