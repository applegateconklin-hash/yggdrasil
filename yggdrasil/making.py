"""Inventory and validated, persistent changes to Midgard."""

import math

from .companion import OPPORTUNITY
from .ecology import distance_to_line
from .world import PLACES, resident_position, visitor_place


MATERIAL_CATALOG = {
    "wood": ("Lumber", "pieces"), "steel": ("Steel", "pieces"), "copper": ("Copper", "pieces"),
    "brass": ("Brass", "pieces"), "stone": ("Stone", "pieces"), "clay": ("Clay", "pieces"),
    "glass": ("Glass", "pieces"), "fabric": ("Fabric", "pieces"), "leather": ("Leather", "pieces"),
    "fasteners": ("Fasteners", "pieces"), "paints_pigments": ("Paints and pigments", "lots"),
    "electronic_components": ("Electronic components", "lots"),
    "flower_seeds": ("Flower seeds", "seeds"), "tree_seeds": ("Tree seeds", "seeds"),
}
MATERIALS = tuple(MATERIAL_CATALOG)
INVENTORY_LIMIT = 999
RECIPES = {"bench": {"wood": 3}, "birdhouse": {"wood": 2}, "stone_marker": {"stone": 2}}
PLANTS = {"flower": ("flower_seeds", "wildflower", 0), "tree": ("tree_seeds", "sapling", 14)}
PLACEABLE = {"bench": ("bench", 21), "birdhouse": ("birdhouse", 11), "stone_marker": ("stone", 15)}
GATHERABLE = {"branch": "wood", "log": "wood", "pebbles": "stone", "wildflower": "flower_seeds",
              "deciduous": "tree_seeds"}
PARCELS = {
    # Outer beds and the surveyed clearing leave the walking corridors open.
    "garden": (104, 495, 425, 664),
    "west-clearing": (-533, 905, -195, 1190),
}
BUILDING_KINDS = ("greenhouse", "observatory", "studio")
MAX_PIECES = 128
COLLISION_MARGIN = 3


class MakingRejected(ValueError):
    pass


def initialize(db):
    db.execute("""CREATE TABLE inventory (
        actor TEXT NOT NULL, material TEXT NOT NULL, units INTEGER NOT NULL CHECK(units BETWEEN 0 AND 99),
        PRIMARY KEY(actor, material)
    )""")
    db.execute("""CREATE TABLE harvested (
        instance TEXT PRIMARY KEY, actor TEXT NOT NULL, event_id INTEGER NOT NULL REFERENCES events(id)
    )""")
    db.execute("""CREATE TABLE world_items (
        id TEXT PRIMARY KEY, actor TEXT NOT NULL, kind TEXT NOT NULL, asset TEXT NOT NULL,
        x REAL, y REAL, radius INTEGER NOT NULL, title TEXT NOT NULL, text TEXT NOT NULL,
        growth INTEGER NOT NULL DEFAULT 0, event_id INTEGER NOT NULL REFERENCES events(id),
        updated_event INTEGER NOT NULL REFERENCES events(id),
        CHECK((x IS NULL AND y IS NULL) OR (x IS NOT NULL AND y IS NOT NULL))
    )""")
    db.execute("CREATE INDEX world_items_position ON world_items(x,y)")
    db.execute("""CREATE TABLE offerings (
        id INTEGER PRIMARY KEY REFERENCES events(id), item TEXT NOT NULL REFERENCES world_items(id),
        sender TEXT NOT NULL, recipient TEXT NOT NULL, claimed_event INTEGER REFERENCES events(id)
    )""")
    db.execute("""CREATE TABLE proposals (
        id INTEGER PRIMARY KEY REFERENCES events(id), actor TEXT NOT NULL, kind TEXT NOT NULL,
        title TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
        review_event INTEGER REFERENCES events(id)
    )""")
    db.execute("""CREATE TABLE artifact_versions (
        artifact TEXT NOT NULL REFERENCES artifacts(id), event_id INTEGER NOT NULL REFERENCES events(id),
        author TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
        folder TEXT NOT NULL, shared INTEGER NOT NULL, PRIMARY KEY(artifact,event_id)
    )""")
    actor = db.execute("SELECT resident_id FROM world_metadata WHERE id=1").fetchone()[0]
    db.execute("INSERT INTO artifact_versions SELECT id,updated_event,?,kind,title,body,folder,shared FROM artifacts",
               (actor,))


def record_version(db, artifact, author):
    db.execute("INSERT INTO artifact_versions SELECT id,updated_event,?,kind,title,body,folder,shared "
               "FROM artifacts WHERE id=?", (author, artifact))


def supplies(db, actor):
    return {row["material"]: row["units"] for row in db.execute(
        "SELECT material,units FROM inventory WHERE actor=? AND units>0 ORDER BY material", (actor,))}


def increment(db, actor, material, amount):
    if material not in MATERIALS or type(amount) is not int or amount == 0:
        raise MakingRejected("Choose an allowed material and quantity.")
    current = supplies(db, actor).get(material, 0)
    if not 0 <= current + amount <= INVENTORY_LIMIT:
        raise MakingRejected("The material is unavailable or the inventory is full.")
    db.execute("INSERT INTO inventory(actor,material,units) VALUES (?,?,?) "
               "ON CONFLICT(actor,material) DO UPDATE SET units=excluded.units", (actor, material, current + amount))


def items(db):
    return [dict(row) for row in db.execute(
        "SELECT id,kind,asset,x,y,radius,title,growth FROM world_items WHERE x IS NOT NULL ORDER BY y LIMIT ?", (MAX_PIECES,))]


def visible_items(db, state, mode):
    """Keep owner notes out of remote-room render snapshots."""
    if mode == "visitor":
        viewer = state["visitor"]
        x, y = viewer["x"], viewer["y"]
    else:
        x, y = resident_position(state)
    room = visitor_place(x, y)
    return [item for item in items(db) if item["kind"] != "note" or (
        (item["x"] - x) ** 2 + (item["y"] - y) ** 2 <= 16900 and
        (room not in {"home", "workshop", "library"} or visitor_place(item["x"], item["y"]) == room))]


def owned_items(db, actor):
    return [dict(row) for row in db.execute(
        "SELECT id,kind,title,x,y FROM world_items WHERE actor=? ORDER BY updated_event DESC LIMIT 32", (actor,))]


def blocked(db, a, b, omit=None, *, allow_exit=False):
    reach = 30
    x1, x2 = sorted((a[0], b[0]))
    y1, y2 = sorted((a[1], b[1]))
    for itm in db.execute(
        "SELECT id,x,y,radius FROM world_items WHERE radius>0 AND x BETWEEN ? AND ? AND y BETWEEN ? AND ?",
        (x1 - reach, x2 + reach, y1 - reach, y2 + reach)
    ):
        center = (itm["x"], itm["y"])
        limit = itm["radius"] + COLLISION_MARGIN
        if itm["id"] == omit or distance_to_line(*center, a, b) >= limit:
            continue
        if allow_exit and math.dist(a, center) < limit:
            dx, dy = b[0] - a[0], b[1] - a[1]
            if (dx or dy) and dx * (a[0] - center[0]) + dy * (a[1] - center[1]) >= 0:
                continue
        return True
    return False


def placement(db, habitat, spot, radius, *, place_id, near=None, omit=None, pet=None):
    x, y = spot
    if (type(x) not in (int, float) or type(y) not in (int, float)
            or not math.isfinite(x) or not math.isfinite(y)):
        raise MakingRejected("Placement needs finite world coordinates.")
    x, y = spot = (round(x, 1), round(y, 1))
    target = PARCELS.get(place_id)
    if target is None or not (target[0] + radius <= x <= target[2] - radius
                              and target[1] + radius <= y <= target[3] - radius):
        raise MakingRejected("Use the designated garden beds or Moss Clearing.")
    if near is not None and math.dist(near, spot) > 80:
        raise MakingRejected("Move closer to the site before placing the object.")
    if not habitat.clear(spot, spot):
        raise MakingRejected("Keep objects clear of existing habitat.")
    if blocked(db, spot, spot, omit):
        raise MakingRejected("There is already an object at that site.")
    cat = (pet["x"], pet["y"]) if pet is not None else OPPORTUNITY
    if radius > 0 and math.dist(spot, cat) < radius + COLLISION_MARGIN:
        raise MakingRejected("Keep the cat's space clear.")
    clearance = radius + 24
    if any(distance_to_line(x, y, a, b) < clearance for a, b in (
        ((204, 579), (331, 579)), ((256, 474), (256, 622)), ((-370, 1030), (-370, 1080))
    )):
        raise MakingRejected("Keep the travel lanes and landmark approach clear.")
    if place_id == "garden" and math.dist((x, y), (324, 553)) < radius + 48:
        raise MakingRejected("Keep the rain pool clear.")
    if db.execute("SELECT 1 FROM world_items WHERE id!=? AND x IS NOT NULL "
                  "AND ((x-?)*(x-?)+(y-?)*(y-?))<((radius+?)*(radius+?)) LIMIT 1",
                  (omit or "", x, x, y, y, radius + 12, radius + 12)).fetchone():
        raise MakingRejected("Keep a little space between placed objects.")
    return spot


def make_item(db, event, actor, kind, asset, title, *, body="", spot=None, radius=0):
    if db.execute("SELECT count(*) FROM world_items").fetchone()[0] >= MAX_PIECES:
        raise MakingRejected("The world has reached its current object limit.")
    identifier = f"object-{event}"
    x, y = spot if spot is not None else (None, None)
    db.execute("INSERT INTO world_items(id,actor,kind,asset,x,y,radius,title,text,event_id,updated_event) "
               "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (identifier, actor, kind, asset, x, y, radius, title, body, event, event))
    return identifier


def close_sites(habitat, state, db):
    x, y = resident_position(state)
    if visitor_place(x, y) in {"home", "workshop", "library"}:
        return []
    spots = []
    for itm in habitat.nearby(x, y, 96):
        material = GATHERABLE.get(itm["asset"])
        distance = math.hypot(x - itm["x"], y - itm["y"])
        if material and distance <= 96:
            spots.append((distance, itm["id"], material))
    return [(identifier, material) for _, identifier, material in sorted(spots)[:24]
            if not db.execute("SELECT 1 FROM harvested WHERE instance=?", (identifier,)).fetchone()][:4]


def nearby_items(conn, state):
    x, y = resident_position(state)
    room = visitor_place(x, y)
    indoor = room in {"home", "workshop", "library"}
    predicate = "AND kind='note'" if indoor else ""
    rows = conn.execute("""SELECT id,kind,asset,title,growth,x,y FROM world_items
                           WHERE x BETWEEN ? AND ? AND y BETWEEN ? AND ?
                           AND ((x-?)*(x-?)+(y-?)*(y-?)) <= 16900 """ + predicate +
                        " ORDER BY updated_event DESC LIMIT 6", (x-130, x+130, y-130, y+130, x, x, y, y)).fetchall()
    return [row for row in rows if not indoor or visitor_place(row["x"], row["y"]) == room]


def suggested_spots(db, habitat, state, pet=None):
    place = state["place"]
    if place not in PARCELS:
        return []
    x, y = resident_position(state)
    options = []
    for dx, dy in ((-58, 47), (-68, 35), (54, 48), (62, -35), (-60, -44),
                   (45, -54), (51, 18), (-63, 8)):
        try:
            xx, yy = placement(db, habitat, (x + dx, y + dy), 18, place_id=place, near=(x, y), pet=pet)
        except MakingRejected:
            continue
        options.append({"x": xx, "y": yy})
    return options[:5]
