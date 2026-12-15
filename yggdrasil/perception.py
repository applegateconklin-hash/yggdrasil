"""A resident's local view of the authoritative world."""

from math import dist

from .terrain import river_center, terrain
from .world import OBJECTS, PLACES, resident_position, visitor_place


INTERIORS = {"home", "library", "workshop"}
MATERIALS = {"bed": "linen and wood", "desk": "wood", "bookshelf": "wood", "terminal": "glass and metal",
             "chest": "wood", "shelves": "wood", "reading_table": "wood", "bench": "wood",
             "pond": "water", "workbench": "wood", "gate": "wood", "willow-seat": "wood", "moss-stone": "stone"}
VISUAL_RADIUS = 155
SPEAK_RADIUS = 135


def shares_sightline(a, b):
    place_a, place_b = visitor_place(*a), visitor_place(*b)
    if place_a != place_b and (place_a in INTERIORS or place_b in INTERIORS):
        return False
    return True


def can_see(a, b, radius=VISUAL_RADIUS):
    return dist(a, b) <= radius and shares_sightline(a, b)


def visible_visitor(state):
    visitor = state["visitor"]
    return visitor["active"] and can_see(
        resident_position(state), (visitor["x"], visitor["y"]), radius=SPEAK_RADIUS)


def visible_habitat(habitat, state):
    if habitat is None:
        return []
    x, y = resident_position(state)
    if visitor_place(x, y) in INTERIORS:
        return []
    items = (item for item in habitat.nearby(x, y, VISUAL_RADIUS)
             if can_see((x, y), (item["x"], item["y"])))
    return sorted(items, key=lambda item: (dist((x, y), (item["x"], item["y"])), item["id"]))[:6]


def visible_wildlife(state, wildlife):
    point = resident_position(state)
    if visitor_place(*point) in INTERIORS:
        return []
    visible = [animal for animal in wildlife if can_see(point, (animal["x"], animal["y"]))]
    return sorted(visible, key=lambda animal: (dist(point, (animal["x"], animal["y"])), animal["id"]))[:4]


def describe(state, habitat, wildlife):
    current = resident_position(state)
    zone = visitor_place(*current)
    ground = terrain(*current)
    indoors = zone in INTERIORS
    place = PLACES[zone] if zone else None
    nearby_objects = [
        {"id": key, "name": item["name"], "material": MATERIALS.get(key, "unclassified")}
        for key, item in OBJECTS.items() if can_see(current, item["xy"])
    ][:6]
    nearby_wildlife = [
        {"id": animal["id"], "species": animal["species"], "activity": animal["state"]}
        for animal in visible_wildlife(state, wildlife)
    ]
    sounds = []
    if not indoors and abs(current[0] - river_center(current[1])) < 230:
        sounds.append("Running water nearby.")
    if any(animal["species"] == "songbird" and animal["activity"] == "fly"
           for animal in nearby_wildlife):
        sounds.append("Wingbeats nearby.")
    return {
        "location": place["name"] if place else (ground.title()),
        "surroundings": place["description"] if place else f"Open surroundings on {ground} terrain.",
        "direct": {
            "terrain": "indoors" if indoors else ground,
            "objects": nearby_objects,
            "plants_and_landscape": [{"id": item["id"], "kind": item["asset"]}
                                     for item in visible_habitat(habitat, state)],
            "wildlife": nearby_wildlife, "sounds": sounds,
            "people": [{"id": state["visitor"]["id"], "name": state["visitor"]["name"]}]
            if visible_visitor(state) else [],
        },
    }


def scene_changes(previous, current):
    """Compare consecutive observations only when both describe the same place."""
    if previous is None or previous["location"] != current["location"]:
        return {}
    changes = {}
    for key in ("objects", "plants_and_landscape", "wildlife", "people"):
        before = {item["id"]: item for item in previous["direct"][key]}
        after = {item["id"]: item for item in current["direct"][key]}
        appeared = sorted(after.keys() - before.keys())
        out_of_view = sorted(before.keys() - after.keys())
        changed = sorted(key for key in before.keys() & after.keys() if before[key] != after[key])
        if appeared or out_of_view or changed:
            changes[key] = {"now_visible": appeared, "no_longer_visible": out_of_view, "changed": changed}
    return changes
