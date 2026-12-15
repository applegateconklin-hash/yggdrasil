"""Optional companion animals with durable ownership and lightweight movement."""

import json
from math import dist
from random import Random

from .terrain import navigate
from .world import PLACES, resident_position


OPPORTUNITY = (215, 612)
BEHAVIORS = ("greet", "play", "follow", "rest")
SPEED = 72


class CompanionRejected(ValueError):
    pass


def initialize(db):
    db.execute("""CREATE TABLE actors (
        id TEXT PRIMARY KEY, kind TEXT NOT NULL, created_event INTEGER REFERENCES events(id)
    )""")
    resident = db.execute("SELECT resident_id FROM world_metadata WHERE id=1").fetchone()[0]
    visitor = json.loads(db.execute("SELECT state FROM world WHERE id=1").fetchone()[0])["visitor"]["id"]
    db.executemany("INSERT INTO actors VALUES (?, ?, NULL)", ((resident, "resident"), (visitor, "visitor")))
    db.execute("""CREATE TABLE companion (
        id TEXT PRIMARY KEY REFERENCES actors(id), guardian TEXT NOT NULL UNIQUE REFERENCES actors(id),
        state TEXT NOT NULL CHECK(json_valid(state))
    )""")
    db.execute("""CREATE TABLE companion_interactions (
        event_id INTEGER PRIMARY KEY REFERENCES events(id), actor TEXT NOT NULL REFERENCES actors(id),
        pet TEXT NOT NULL REFERENCES companion(id), action TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE memory_owners (
        memory_id INTEGER PRIMARY KEY REFERENCES memories(id) ON DELETE CASCADE,
        actor TEXT NOT NULL REFERENCES actors(id)
    )""")
    db.execute("INSERT INTO memory_owners SELECT id,? FROM memories", (resident,))
    db.execute("CREATE INDEX memory_owners_actor ON memory_owners(actor,memory_id)")
    db.execute("""CREATE TABLE event_witnesses (
        event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
        actor TEXT NOT NULL REFERENCES actors(id), PRIMARY KEY(event_id,actor)
    )""")
    db.execute("INSERT INTO event_witnesses SELECT id,? FROM events WHERE origin='inhabitant'", (resident,))


def read(db, actor):
    row = db.execute("SELECT state FROM companion WHERE guardian=?", (actor,)).fetchone()
    return json.loads(row[0]) if row else None


def save(db, record):
    if record:
        db.execute("UPDATE companion SET state=? WHERE id=? AND guardian=?",
                   (json.dumps(record, separators=(",", ":")), record["id"], record["guardian"]))


def adopt(db, guardian, event, tick, name=""):
    if db.execute("SELECT 1 FROM companion WHERE guardian=?", (guardian,)).fetchone():
        raise CompanionRejected("This resident already has a companion.")
    identifier = f"cat-{event}"
    record = {"id": identifier, "guardian": guardian, "species": "cat", "name": name,
              "x": OPPORTUNITY[0], "y": OPPORTUNITY[1], "state": "rest", "facing": 1,
              "familiarity": 0, "following": False, "adopted": event, "next_at": tick + 5, "turn": 0}
    db.execute("INSERT INTO actors VALUES (?, 'companion', ?)", (identifier, event))
    db.execute("INSERT INTO companion VALUES (?,?,?)", (identifier, guardian, json.dumps(record)))
    interaction(db, record, guardian, event, "adopt")
    return record


def interaction(db, record, actor, event, action):
    if record["guardian"] != actor:
        raise CompanionRejected("Only a companion's resident guardian can perform that action.")
    db.execute("INSERT INTO companion_interactions VALUES (?,?,?,?)", (event, actor, record["id"], action))


def opportunity(state, record):
    return record is None and state["place"] == "garden" and dist(resident_position(state), OPPORTUNITY) <= 100


def nearby(state, record):
    return record is not None and dist(resident_position(state), (record["x"], record["y"])) <= 105


def pose(record, when):
    path = record.get("path", [])
    if len(path) < 2:
        return record["x"], record["y"]
    travel = max(0, when - record["start"]) * SPEED
    for a, b in zip(path, path[1:]):
        length = dist(a, b)
        if length > travel:
            return a[0] + (b[0] - a[0]) * travel / length, a[1] + (b[1] - a[1]) * travel / length
        travel -= length
    return tuple(path[-1])


def escape_target(origin, clearance):
    # Older worlds can contain objects placed on a cat. Find a clear point
    # that the cat can reach by walking outward from the old footprint.
    directions = ((1, 0), (0, -1), (-1, 0), (0, 1), (1, -1), (-1, -1), (-1, 1), (1, 1))
    for offset in (24, 40, 64):
        for dx, dy in directions:
            target = origin[0] + dx * offset, origin[1] + dy * offset
            if clearance(target, target) and clearance(origin, target):
                return target
    return None


def tick(record, now, resident_position, clearance, sky):
    if record is None:
        return
    previous = record["x"], record["y"]
    if record.get("path"):
        step = pose(record, now)
        if not clearance(previous, step):
            record.pop("path")
            record.update(state="rest", next_at=now + 1)
            return
        record["x"], record["y"] = step
        movement = record["x"] - previous[0]
        if abs(movement) > .2:
            record["facing"] = 1 if movement >= 0 else -1
        if now < record["end"]:
            return
        record.pop("path")
        record["state"] = "rest"
    if now < record["next_at"]:
        return
    record["turn"] += 1
    rng = Random(f"{record['id']}:{record['turn']}")
    if not clearance(previous, previous):
        target = escape_target(previous, clearance)
        if target is None:
            record["state"], record["next_at"] = "rest", now + 3
            return
    elif record["following"]:
        if dist(previous, resident_position) < 42:
            record["state"], record["next_at"] = "rest", now + 1.8
            return
        target = resident_position
    else:
        # Without a follow request a cat stays near its current place,
        # alternating short stretches of walking and long rests.
        if sky["wet"] or rng.random() < .67:
            record["state"], record["next_at"] = "rest", now + rng.uniform(9, 22)
            return
        room = min(("home", "garden"), key=lambda place: dist(previous, (PLACES[place]["x"], PLACES[place]["y"])))
        p = PLACES[room]
        target = (p["x"] + rng.uniform(-50, 50), p["y"] + rng.uniform(-46, 70))
        if dist(previous, target) > 100:
            record["state"], record["next_at"] = "rest", now + 7
            return
    path = navigate((record["x"], record["y"]), target, clearance)
    duration = sum(dist(a, b) for a, b in zip(path, path[1:])) / SPEED
    if not path or duration < .08:
        record["state"], record["next_at"] = "rest", now + 3
        return
    record.update(path=path, start=now, end=now + duration, state="following" if record["following"] else "walk",
                  next_at=now + duration + (2 if record["following"] else 7))


def public(record):
    if record is None:
        return None
    return {key: value for key, value in record.items()
            if key in {"id", "name", "species", "x", "y", "state", "familiarity", "following", "facing"}}
