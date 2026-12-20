"""Stable world geometry, places, and objects used by every presentation layer."""

from math import dist

from .terrain import navigate, walkable


VILLAGE = {
    "home": {"name": "The Hearth", "x": 255, "y": 240, "bounds": [100, 105, 412, 355],
             "description": "A quiet room with a desk, a terminal and somewhere to rest."},
    "library": {"name": "The Archive", "x": 895, "y": 228, "bounds": [745, 94, 1051, 341],
                "description": "Shelves of short works across the arts and sciences."},
    "crossroads": {"name": "Birch Crossing", "x": 578, "y": 399, "bounds": [515, 344, 642, 456],
                   "description": "The footpaths meet beside a ring of old stones."},
    "garden": {"name": "Fern Garden", "x": 256, "y": 579, "bounds": [94, 462, 425, 685],
               "description": "Leaf beds, a shallow pool and a bench under the trees."},
    "workshop": {"name": "The Foundry", "x": 902, "y": 580, "bounds": [746, 466, 1054, 685],
                 "description": "A workbench and space to keep handmade objects."},
    "arrival": {"name": "South Gate", "x": 578, "y": 704, "bounds": [522, 654, 635, 763],
                "description": "The trailhead where visitors enter the world."},
}

PLACES = VILLAGE | {
    "north-wood": {"name": "North Woodland", "x": 480, "y": -925, "bounds": [390, -990, 590, -845],
                   "description": "A quiet trail runs between broad old trees."},
    "west-wood": {"name": "West Forest", "x": -735, "y": -460, "bounds": [-820, -535, -650, -395],
                  "description": "A stand of evergreen trees shelters a mossy path."},
    "wildflowers": {"name": "Wildflower Meadow", "x": 475, "y": 1640, "bounds": [335, 1510, 620, 1730],
                    "description": "Open ground with pockets of wildflowers and wide skies."},
    "river-bridge": {"name": "Alder Bridge", "x": 1510, "y": 390, "bounds": [1420, 355, 1640, 424],
                     "description": "The timber bridge crosses the east river."},
    "east-bank": {"name": "East Bank", "x": 1780, "y": 990, "bounds": [1685, 900, 1895, 1090],
                  "description": "A far bank trail follows the sound of the water."},
    "lookout": {"name": "Willow Lookout", "x": 1190, "y": -185, "bounds": [1100, -260, 1270, -105],
                "description": "A river overlook with a seat under a willow."},
    "west-clearing": {"name": "Moss Clearing", "x": -370, "y": 1050, "bounds": [-505, 915, -220, 1170],
                      "description": "Quiet open ground west of the meadow."},
}


APPROACHES = {
    "crossroads": ("north-wood", "west-wood", "river-bridge"),
    "arrival": ("wildflowers", "west-clearing"),
    "north-wood": ("lookout",),
    "river-bridge": ("east-bank", "lookout"),
    "wildflowers": ("west-clearing",),
    "west-wood": ("west-clearing",),
}


def available_places(db, state, places=PLACES, connections=APPROACHES, anchors=VILLAGE):
    place = state["place"]
    known = set(anchors)
    known.update(row[0] for row in db.execute(
        "SELECT place FROM discovered_places WHERE actor=?", (state["identity"]["id"],)))
    neighboring = set(connections.get(place, ()))
    neighboring.update(key for key, values in connections.items() if place in values)
    return [key for key in places if key != place and key in known | neighboring]


PATHS = [
    ["home", "crossroads", [[255, 330], [255, 399]]],
    ["library", "crossroads", [[895, 327], [895, 399]]],
    ["garden", "crossroads", [[256, 474], [256, 399]]],
    ["workshop", "crossroads", [[902, 477], [902, 399]]],
    ["arrival", "crossroads", []],
]

OBJECTS = {
    "foundry_storage": {"name": "Foundry storage", "place": "workshop", "xy": [946, 599],
                        "actions": ["stock"], "description": "Material shelves and bins by the Foundry workbench."},
    "bed": {"name": "Bed", "place": "home", "xy": [164, 178], "actions": ["rest"],
            "description": "A made bed near the west wall."},
    "desk": {"name": "Writing desk", "place": "home", "xy": [321, 274], "actions": ["journal", "write"],
             "description": "A broad desk with paper and a lamp."},
    "bookshelf": {"name": "Home bookshelf", "place": "home", "xy": [350, 158], "actions": ["browse"],
                   "description": "A small catalog and personal reading shelf."},
    "terminal": {"name": "Local computer", "place": "home", "xy": [321, 236],
                 "actions": ["browse", "search", "read", "write", "open", "organize"],
                 "description": "Search the archive and create, open or organize persistent documents."},
    "chest": {"name": "Personal storage", "place": "home", "xy": [167, 287], "actions": ["open", "organize"],
              "description": "Storage for writings and objects. Visitors can open shared items."},
    "shelves": {"name": "Archive shelves", "place": "library", "xy": [927, 154],
                "actions": ["browse", "search", "read"], "description": "The world’s lending collection."},
    "reading_table": {"name": "Reading table", "place": "library", "xy": [867, 251], "actions": ["read", "write"],
                      "description": "Light from the south windows falls across this table."},
    "bench": {"name": "Garden bench", "place": "garden", "xy": [186, 597], "actions": ["rest", "journal"],
              "description": "A bench overlooking the planted beds."},
    "pond": {"name": "Rain pool", "place": "garden", "xy": [324, 553], "actions": ["inspect"],
             "description": "A shallow pool rings outward when drops fall from the leaves."},
    "workbench": {"name": "Workbench", "place": "workshop", "xy": [908, 529], "actions": ["craft", "open", "organize"],
                  "description": "A surface for creating described objects and keeping their records."},
    "willow-seat": {"name": "Willow seat", "place": "lookout", "xy": [1190, -191], "actions": ["rest"],
                    "description": "A low wooden seat looking over the river bends."},
    "moss-stone": {"name": "Mossy standing stone", "place": "west-clearing", "xy": [-376, 1048],
                   "actions": ["inspect"], "description": "Moss covers the shaded side of a dry stone."},
    "gate": {"name": "South gate", "place": "arrival", "xy": [578, 730], "actions": ["inspect"],
             "description": "A timber arch marking the entrance."},
}


def route(start, finish, clearance=None, *, places=PLACES, paths=PATHS, connections=APPROACHES):
    if places is not PLACES:
        if finish not in connections.get(start, ()) and start not in connections.get(finish, ()):
            return []
        direct = next((path for path in paths
                       if (path[0], path[1]) in ((start, finish), (finish, start))), None)
        if direct is not None:
            source, target, bends = direct
            first = [places[start]["x"], places[start]["y"]]
            last = [places[finish]["x"], places[finish]["y"]]
            route_points = [first, *bends, last]
            if source == start and target == finish:
                return route_points
            return list(reversed(route_points))
        a, b = places[start], places[finish]
        points = (a["x"], a["y"]), (b["x"], b["y"])
        return navigate(*points, clearance=clearance) if clearance else [list(points[0]), list(points[1])]
    if start == finish:
        return [[PLACES[start]["x"], PLACES[start]["y"]]]
    if start not in VILLAGE or finish not in VILLAGE:
        a, b = PLACES[start], PLACES[finish]
        points = (a["x"], a["y"]), (b["x"], b["y"])
        return navigate(*points, clearance=clearance) if clearance else navigate(*points)
    for end, hub, bends in PATHS:
        if (start, finish) in ((end, hub), (hub, end)):
            points = [[PLACES[end]["x"], PLACES[end]["y"]], *bends,
                      [PLACES[hub]["x"], PLACES[hub]["y"]]]
            return points if start == end else list(reversed(points))
    return route(start, "crossroads")[:-1] + route("crossroads", finish)


def visitor_place(x, y, places=PLACES):
    for name, place in places.items():
        left, top, right, bottom = place["bounds"]
        if left <= x <= right and top <= y <= bottom:
            return name
    return None


def resident_position(state, places=PLACES):
    activity = state["activity"]
    place = places[state["place"]]
    if activity["kind"] != "moving" or state["tick"] >= activity["until"]:
        return place["x"], place["y"]
    points = activity["path"]
    segments = [(a, b, dist(a, b)) for a, b in zip(points, points[1:])]
    duration = activity["until"] - activity["start"]
    if duration <= 0:
        return tuple(points[-1])
    elapsed = max(0, state["tick"] - activity["start"])
    remaining = sum(length for _, _, length in segments) * elapsed / duration
    for a, b, length in segments:
        if length and remaining <= length:
            ratio = remaining / length
            return a[0] + (b[0] - a[0]) * ratio, a[1] + (b[1] - a[1]) * ratio
        remaining -= length
    return tuple(points[-1])
