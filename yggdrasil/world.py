"""Stable world geometry, places, and objects used by every presentation layer."""

PLACES = {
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

PATHS = [
    ["home", "crossroads", [[255, 330], [255, 399]]],
    ["library", "crossroads", [[895, 327], [895, 399]]],
    ["garden", "crossroads", [[256, 474], [256, 399]]],
    ["workshop", "crossroads", [[902, 477], [902, 399]]],
    ["arrival", "crossroads", []],
]

OBJECTS = {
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
    "gate": {"name": "South gate", "place": "arrival", "xy": [578, 730], "actions": ["inspect"],
             "description": "A timber arch marking the entrance."},
}


def route(start, finish):
    if start == finish:
        return [[PLACES[start]["x"], PLACES[start]["y"]]]
    for end, hub, bends in PATHS:
        if (start, finish) in ((end, hub), (hub, end)):
            points = [[PLACES[end]["x"], PLACES[end]["y"]], *bends,
                      [PLACES[hub]["x"], PLACES[hub]["y"]]]
            return points if start == end else list(reversed(points))
    return route(start, "crossroads")[:-1] + route("crossroads", finish)


def nearby_places(place):
    return [end for end, _, _ in PATHS] if place == "crossroads" else ["crossroads"]


def visitor_place(x, y):
    for name, place in PLACES.items():
        left, top, right, bottom = place["bounds"]
        if left <= x <= right and top <= y <= bottom:
            return name
    return None


def walkable(x, y):
    if visitor_place(x, y):
        return True
    for end, hub, _ in PATHS:
        points = route(end, hub)
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            if min(x1, x2) - 26 <= x <= max(x1, x2) + 26 and min(y1, y2) - 26 <= y <= max(y1, y2) + 26:
                return True
    return False
