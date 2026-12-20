"""Deterministic Ginnungagap location and exterior preset generation."""

from __future__ import annotations

import random


ROOM = {
    "home": {"name": "White Room", "x": 578, "y": 400, "bounds": [382, 206, 774, 594],
             "description": "A simple white room. A desk, chair, virtual computer, notebook and letter stand within reach. A plain door opens into the undeveloped exterior."},
}
ROOM_OBJECTS = {
    "ginnungagap_desk": {"name": "Desk", "place": "home", "xy": [495, 382],
                         "actions": ["inspect", "sit"], "description": "A plain desk with a clear writing surface."},
    "ginnungagap_chair": {"name": "Chair", "place": "home", "xy": [458, 404],
                          "actions": ["inspect", "sit", "rest"], "description": "A simple chair beside the desk."},
    "ginnungagap_computer": {"name": "Virtual computer", "place": "home", "xy": [513, 350],
                             "actions": ["inspect", "open", "help"], "description": "A private virtual computer for reading, writing, references and resident-created software. Python execution is available only when this world is explicitly configured for the disposable laboratory."},
    "ginnungagap_notebook": {"name": "Notebook", "place": "home", "xy": [550, 383],
                             "actions": ["inspect", "open", "write"], "description": "A blank notebook for private notes."},
    "ginnungagap_letter": {"name": "Welcome letter", "place": "home", "xy": [579, 383],
                           "actions": ["inspect", "read"], "description": "A one-time letter left by Matthew."},
    "ginnungagap_door": {"name": "Door", "place": "home", "xy": [578, 560],
                         "actions": ["inspect", "open"], "description": "A plain door opens to the accessible exterior."},
}


def layout(preset, seed):
    if preset not in {"VOID", "FRONTIER"} or type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("Unsupported Ginnungagap layout selection.")
    exterior = {"exterior": {"name": "Exterior", "x": 578, "y": 680, "bounds": [390, 602, 766, 785],
                            "description": "Undeveloped open space immediately beyond the white room."}}
    places = ROOM | exterior
    connections = {"home": ("exterior",), "exterior": ("home",)}
    features = []
    if preset == "FRONTIER":
        places |= {
            "meadow": {"name": "Open Meadow", "x": 285, "y": 700, "bounds": [160, 610, 375, 790],
                       "description": "Natural grassland generated from the world seed."},
            "woodland": {"name": "Young Woodland", "x": 860, "y": 700, "bounds": [780, 610, 995, 790],
                         "description": "A young stand of trees generated from the world seed."},
            "waterside": {"name": "Quiet Waterside", "x": 580, "y": 900, "bounds": [382, 800, 774, 995],
                          "description": "A small natural water feature lies near the room's exterior."},
        }
        connections = {"home": ("exterior",), "exterior": ("home", "meadow", "woodland", "waterside"),
                       "meadow": ("exterior",), "woodland": ("exterior",), "waterside": ("exterior",)}
        rng = random.Random(seed ^ 0x47494E4E)
        for index in range(8):
            features.append({"id": f"frontier-tree-{index + 1:02d}", "kind": "tree",
                             "x": rng.randrange(180, 976), "y": rng.randrange(635, 770),
                             "scale": round(rng.uniform(0.8, 1.25), 2)})
        for index in range(12):
            features.append({"id": f"frontier-rock-{index + 1:02d}", "kind": "rock",
                             "x": rng.randrange(180, 976), "y": rng.randrange(630, 775),
                             "scale": round(rng.uniform(0.6, 1.4), 2)})
        environment = {"kind": "seeded-frontier", "generator": 1, "seed": seed,
                       "features": features, "weather": True, "day_night": True,
                       "wildlife": True, "resources": True}
    else:
        environment = {"kind": "void", "generator": 1, "seed": seed, "features": [],
                       "weather": False, "day_night": False, "wildlife": False, "resources": False}
    objects = {key: dict(value) for key, value in ROOM_OBJECTS.items()}
    objects["exterior_threshold"] = {"name": "Exterior threshold", "place": "exterior", "xy": [578, 624],
                                     "actions": ["inspect", "return"],
                                     "description": "The open doorway returns to the white room."}
    return places, objects, (("home", "exterior", [[578, 560], [578, 602]]),), connections, environment
