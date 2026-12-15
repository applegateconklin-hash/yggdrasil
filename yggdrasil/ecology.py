"""Seeded habitat and small state machines for Midgard wildlife."""

from collections import defaultdict, deque
from functools import lru_cache
from math import dist, hypot
from time import perf_counter
from random import Random

from .terrain import CHUNK, ORIGIN, SIZE, TILE, TRAILS, VILLAGE_RECT, clear_segment, terrain, walkable


DEFAULT_POPULATIONS = {"squirrel": 8, "songbird": 16, "mouse": 6, "butterfly": 12, "frog": 4}
LIMITS = {"squirrel": 12, "songbird": 24, "mouse": 8, "butterfly": 16, "frog": 6}
GROUPS = (
    ("canopy", 318, ("woodland", "bank", "meadow")),
    ("sapling", 108, ("woodland", "meadow")),
    ("shrub", 183, ("woodland", "bank", "meadow")),
    ("wildflower", 278, ("meadow", "clearing")),
    ("understory", 146, ("woodland", "bank")),
    ("deadwood", 102, ("woodland", "meadow", "bank")),
    ("shore", 112, ("bank",)),
    ("lily", 40, ("water",)),
)
ASSETS = {
    "sapling": ("sapling",), "shrub": ("shrub",), "wildflower": ("wildflower",),
    "understory": ("fern", "fern", "mushroom"), "deadwood": ("stone", "log", "stump", "branch", "pebbles"),
    "shore": ("reeds", "reeds", "cattail"), "lily": ("lily",),
}
SPECIES_ANCHORS = {
    "squirrel": {"deciduous", "evergreen", "birch", "willow"}, "songbird": {"deciduous", "willow", "birch"},
    "mouse": {"log", "shrub", "stump"}, "butterfly": {"wildflower"}, "frog": {"reeds", "cattail"},
}
TRAIL_SEGMENTS = tuple((a, b) for line in TRAILS for a, b in zip(line, line[1:]))
OPEN_PARCEL = (-530, 910, -200, 1200)


def distance_to_line(x, y, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    if dx == dy == 0:
        return hypot(x - a[0], y - a[1])
    fraction = min(1, max(0, ((x - a[0]) * dx + (y - a[1]) * dy) / (dx ** 2 + dy ** 2)))
    return hypot(x - a[0] - dx * fraction, y - a[1] - dy * fraction)


def inside(x, y, bounds, padding=0):
    return bounds[0] - padding <= x <= bounds[2] + padding and bounds[1] - padding <= y <= bounds[3] + padding


def protected(x, y, radius):
    return (inside(x, y, VILLAGE_RECT, 55) or inside(x, y, OPEN_PARCEL, 12)
            or any(distance_to_line(x, y, a, b) < 35 + radius for a, b in TRAIL_SEGMENTS))


def pick_asset(group, ground, rng):
    if group == "canopy":
        if ground == "bank":
            return rng.choice(("willow", "willow", "birch"))
        return rng.choice(("evergreen", "evergreen", "deciduous", "birch") if ground == "woodland"
                          else ("deciduous", "deciduous", "birch"))
    return rng.choice(ASSETS[group])


def point_bin(x, y, span):
    return (x - ORIGIN[0]) // span, (y - ORIGIN[1]) // span


class Habitat:
    def __init__(self, seed):
        self.seed = seed
        self.instances = []
        self.chunks = defaultdict(list)
        self.spatial = defaultdict(list)
        self.populate()

    def populate(self):
        for group, count, allowed in GROUPS:
            rng = Random(f"midgard:1:{self.seed}:{group}")
            centers = self.cluster_centers(rng, allowed)
            for index in range(count):
                for _ in range(150):
                    cx, cy = rng.choice(centers)
                    x = round(cx + rng.gauss(0, 111), 1)
                    y = round(cy + rng.gauss(0, 103), 1)
                    if not inside(x, y, (*ORIGIN, ORIGIN[0] + SIZE * TILE, ORIGIN[1] + SIZE * TILE), -30):
                        continue
                    ground = terrain(x, y)
                    if ground not in allowed or (group == "lily" and abs(y - 390) < 140):
                        continue
                    asset = pick_asset(group, ground, rng)
                    scale = round(rng.uniform(.72, 1.28), 2)
                    radius = round(scale * (14 if group == "canopy" else 10), 1) if (
                        group == "canopy" or asset in {"stone", "log", "stump"}
                    ) else 0
                    if protected(x, y, radius) or (asset != "lily" and not walkable(x, y)):
                        continue
                    nearby = list(self.nearby(x, y, 50))
                    if any(hypot(x - p["x"], y - p["y"]) < 6 + radius + p["radius"] for p in nearby):
                        continue
                    self.add({"id": f"{group}-{index + 1}", "asset": asset, "x": x, "y": y,
                              "scale": scale, "variant": rng.randrange(3), "radius": radius,
                              "ground": ground})
                    break

    @staticmethod
    def cluster_centers(rng, terrain_choices):
        centers = []
        for _ in range(5000):
            x = rng.randrange(ORIGIN[0] + 60, ORIGIN[0] + SIZE * TILE - 60)
            y = rng.randrange(ORIGIN[1] + 60, ORIGIN[1] + SIZE * TILE - 60)
            if terrain(x, y) in terrain_choices and not protected(x, y, 0):
                centers.append((x, y))
                if len(centers) == 40:
                    return centers
        raise RuntimeError("The region has insufficient suitable habitat.")

    def add(self, instance):
        self.instances.append(instance)
        x, y = instance["x"], instance["y"]
        self.chunks[point_bin(x, y, CHUNK * TILE)].append(instance)
        self.spatial[point_bin(x, y, 64)].append(instance)

    def nearby(self, x, y, radius):
        left, top = point_bin(x - radius, y - radius, 64)
        right, bottom = point_bin(x + radius, y + radius, 64)
        for iy in range(int(top), int(bottom) + 1):
            for ix in range(int(left), int(right) + 1):
                yield from self.spatial.get((ix, iy), ())

    def clear(self, a, b):
        if not clear_segment(a, b):
            return False
        x, y = (a[0] + b[0]) * .5, (a[1] + b[1]) * .5
        radius = dist(a, b) * .5 + 24
        return all(not item["radius"] or distance_to_line(item["x"], item["y"], a, b) >= item["radius"] + 3
                   for item in self.nearby(x, y, radius))


@lru_cache(maxsize=4)
def habitat_for(seed):
    return Habitat(seed)


def initial_wildlife(habitat, populations=DEFAULT_POPULATIONS):
    wildlife = []
    for species, count in populations.items():
        anchors = [spot for spot in habitat.instances if spot["asset"] in SPECIES_ANCHORS[species]]
        rng = Random(f"midgard:1:{habitat.seed}:{species}")
        for i in range(count):
            anchor = rng.choice(anchors)
            wildlife.append({"id": f"{species}-{i + 1}", "species": species, "variant": rng.randrange(3),
                             "home": anchor["id"], "anchor": [anchor["x"], anchor["y"]],
                             "x": anchor["x"], "y": anchor["y"], "state": "rest", "next": rng.random() * 4,
                             "facing": 1, "turn": 0, "cache": 0})
    return wildlife


def daylight(tick):
    minutes = 480 + tick / 60
    hour = minutes % 1440 / 60
    return 6 <= hour < 20, hour >= 17 or hour < 6


class Ecology:
    def __init__(self, habitat, animals):
        self.habitat = habitat
        self.animals = animals
        self.transitions = 0
        self.update_ms = deque(maxlen=120)

    def tick(self, now, actors=(), sky=None):
        started = perf_counter()
        daytime, dusky = daylight(now)
        wet = False
        if sky:
            daytime, dusky, wet = sky["daylight"], sky["dusk"], sky["wet"]
        for animal in self.animals:
            if "motion" in animal:
                motion = animal["motion"]
                fraction = min(1, max(0, (now - motion["start"]) / (motion["end"] - motion["start"])))
                animal["x"] = round(motion["from"][0] + (motion["to"][0] - motion["from"][0]) * fraction, 2)
                animal["y"] = round(motion["from"][1] + (motion["to"][1] - motion["from"][1]) * fraction, 2)
                if fraction >= 1:
                    del animal["motion"]
            if now >= animal["next"]:
                self.decide(animal, now, actors, daytime, dusky, wet)
                self.transitions += 1
        self.update_ms.append((perf_counter() - started) * 1000)

    def decide(self, animal, now, actors, daytime, dusky, wet):
        species = animal["species"]
        animal["turn"] += 1
        rng = Random(f"{self.habitat.seed}:{animal['id']}:{animal['turn']}")
        nearby = any(dist(point, (animal["x"], animal["y"])) <= 75 for point in actors)
        available = {
            "squirrel": ("run", "climb") if nearby else ("walk", "forage", "climb", "rest"),
            "songbird": ("fly", "perch", "forage") if daytime else ("perch", "rest"),
            "mouse": ("hide", "run") if nearby else (("walk", "forage", "hide") if dusky else ("hide", "rest")),
            "butterfly": ("fly", "fly", "rest") if daytime and not wet else ("rest",),
            "frog": ("hop", "hop", "rest") if wet else ("hop", "rest", "rest"),
        }[species]
        animal["state"] = rng.choice(available)
        destination = None
        if animal["state"] in {"climb", "perch", "hide"} and dist(
            (animal["x"], animal["y"]), animal["anchor"]
        ) > 12:
            destination = animal["anchor"]
            animal["state"] = {"climb": "run" if nearby else "walk", "perch": "fly", "hide": "run"}[animal["state"]]
        states = {"walk": 19, "run": 43, "hop": 19, "fly": 34}
        if animal["state"] not in states:
            if animal["state"] == "forage" and species == "squirrel":
                animal["cache"] = min(animal["cache"] + 1, 20)
            animal["next"] = now + rng.uniform(2.5, 12)
            return
        self.start_movement(animal, now, rng, states[animal["state"]], actors, destination)

    def start_movement(self, animal, now, rng, speed, actors, destination=None):
        species = animal["species"]
        x, y = origin = (animal["x"], animal["y"])
        home_x, home_y = animal["anchor"]
        ground = SPECIES_ANCHORS[species]
        spots = [p for p in self.habitat.nearby(home_x, home_y, 140)
                 if p["asset"] in ground and dist((home_x, home_y), (p["x"], p["y"])) <= 148]
        if species == "butterfly" and spots:
            rng.shuffle(spots)
        candidates = [(p["x"], p["y"]) for p in spots[:8]] if species == "butterfly" else []
        candidates.extend((round(x + rng.uniform(-55, 55), 1), round(y + rng.uniform(-55, 55), 1))
                          for _ in range(12))
        if destination is not None:
            candidates.insert(0, destination)
        elif animal["state"] == "run" and actors:
            threat = min(actors, key=lambda point: dist(point, origin))
            candidates.sort(key=lambda point: dist(point, threat), reverse=True)
        for target in candidates:
            if not 9 <= dist(origin, target) <= 145 or dist(target, (home_x, home_y)) > 155:
                continue
            surface = terrain(*target)
            if species == "frog" and surface != "bank":
                continue
            if species == "mouse" and surface not in {"woodland", "meadow"}:
                continue
            if animal["state"] == "fly":
                permitted = walkable(*target)
            else:
                # Initial placement at a tree base can touch its footprint.
                permitted = clear_segment(origin, target)
            if not permitted or inside(*target, VILLAGE_RECT):
                continue
            end = now + dist(origin, target) / speed
            animal["facing"] = 1 if target[0] >= x else -1
            animal["motion"] = {"from": [x, y], "to": list(target), "start": now, "end": end}
            animal["next"] = end + .5
            return
        animal["state"] = "rest"
        animal["next"] = now + 4
