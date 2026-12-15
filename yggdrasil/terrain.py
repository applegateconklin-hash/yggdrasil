"""MIDGARD terrain contract and bounded grid navigation."""

from functools import lru_cache
from heapq import heappop, heappush
from math import dist, hypot, isfinite, sin


TILE = 20
SIZE = 160
CHUNK = 16
ORIGIN = (-1160, -1200)
WIDTH = TILE * SIZE
BRIDGE_Y = 390
BRIDGE_HALF = 37
VILLAGE_RECT = (0, 0, 1156, 800)
TERRAIN_NAMES = ("meadow", "woodland", "village", "water", "bank", "clearing", "bridge")
OBSTACLES = (
    (-260, -460, 32, "stone"), (-420, -160, 30, "log"), (-590, 250, 34, "stone"),
    (-770, 495, 36, "log"), (180, -515, 35, "log"), (840, -785, 38, "stone"),
    (803, 1246, 35, "stone"), (1180, 1110, 38, "log"), (1830, 655, 42, "stone"),
)
TRAILS = (
    ((578, 399), (578, 35), (555, -150), (530, -390), (590, -705), (480, -925)),
    ((578, 399), (265, 399), (-25, 405), (-290, 350), (-470, 125), (-610, -100), (-735, -460)),
    ((578, 704), (578, 935), (508, 1100), (445, 1375), (475, 1640)),
    ((895, 399), (1120, 390), (1940, 390)),
    ((1900, 390), (1840, 525), (1725, 740), (1780, 990)),
    ((555, -150), (805, -205), (1060, -265), (1190, -185)),
)


def river_center(y):
    return 1490 + 77 * sin(y / 305) + 44 * sin(y / 156)


def tile_at(x, y):
    return int((x - ORIGIN[0]) // TILE), int((y - ORIGIN[1]) // TILE)


def center(ix, iy):
    return ORIGIN[0] + (ix + 0.5) * TILE, ORIGIN[1] + (iy + 0.5) * TILE


def terrain(x, y):
    river_distance = abs(x - river_center(y))
    if river_distance < 105:
        return "bridge" if abs(y - BRIDGE_Y) <= BRIDGE_HALF else "water"
    if river_distance < 175:
        return "bank"
    if -190 <= x <= 1185 and -165 <= y <= 895:
        return "village"
    if ((x + 370) ** 2 / 400**2 + (y - 1050) ** 2 / 365**2 < 1
            or (x - 870) ** 2 / 385**2 + (y + 450) ** 2 / 350**2 < 1
            or x > 1770 and y > 1150):
        return "clearing"
    if (y < -260 + 125 * sin(x / 230) and x < 990
            or x < -270 + 160 * sin(y / 340) and y < 730
            or x > 1720 and y < -230):
        return "woodland"
    return "meadow"


def walkable(x, y):
    if not isfinite(x) or not isfinite(y):
        return False
    if not (ORIGIN[0] + 3 <= x < ORIGIN[0] + WIDTH - 3
            and ORIGIN[1] + 3 <= y < ORIGIN[1] + WIDTH - 3):
        return False
    water_edge = abs(x - river_center(y)) <= 108
    if water_edge and abs(y - BRIDGE_Y) > BRIDGE_HALF - 3:
        return False
    return all(hypot(x - ox, y - oy) >= radius + 3 for ox, oy, radius, _ in OBSTACLES)


def clear_segment(a, b):
    chunks = max(1, int(dist(a, b) / 4) + 1)
    dx, dy = b[0] - a[0], b[1] - a[1]
    return all(walkable(a[0] + dx * step / chunks, a[1] + dy * step / chunks)
               for step in range(chunks + 1))


@lru_cache(maxsize=SIZE * SIZE)
def open_tile(tile):
    return walkable(*center(*tile))


@lru_cache(maxsize=128)
def grid_path(start, goal, clearance=clear_segment):
    if (not open_tile(start) or not open_tile(goal)
            or not clearance(center(*start), center(*start)) or not clearance(center(*goal), center(*goal))):
        return ()
    frontier = [(dist(start, goal), 0, start)]
    costs = {start: 0}
    previous = {}
    while frontier:
        _, cost, current = heappop(frontier)
        if cost != costs[current]:
            continue
        if current == goal:
            points = [goal]
            while points[-1] != start:
                points.append(previous[points[-1]])
            return tuple(reversed(points))
        x, y = current
        for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1), (1, 1), (-1, 1), (-1, -1), (1, -1)):
            neighbor = x + dx, y + dy
            new_cost = cost + (1.4142135623730951 if dx and dy else 1)
            if new_cost >= costs.get(neighbor, float("inf")) or not open_tile(neighbor):
                continue
            if dx and dy and not (open_tile((x + dx, y)) and open_tile((x, y + dy))):
                continue
            if not clearance(center(*current), center(*neighbor)):
                continue
            costs[neighbor] = new_cost
            previous[neighbor] = current
            heappush(frontier, (new_cost + dist(neighbor, goal), new_cost, neighbor))
    return ()


def navigate(a, b, clearance=clear_segment):
    if clearance(a, b):
        return [list(a), list(b)]
    route = grid_path(tile_at(*a), tile_at(*b), clearance)
    if not route:
        return []
    points = [tuple(a), *(center(*p) for p in route), tuple(b)]
    if not clearance(points[0], points[1]) or not clearance(points[-2], points[-1]):
        return []
    # Collapse consecutive visible waypoints without cutting corners.
    simplified = [points[0]]
    for index in range(1, len(points) - 1):
        if not clearance(simplified[-1], points[index + 1]):
            simplified.append(points[index])
    return [list(p) for p in (*simplified, points[-1])]


@lru_cache(maxsize=100)
def terrain_chunk(cx, cy):
    return tuple("".join(str(TERRAIN_NAMES.index(terrain(*center(cx * CHUNK + dx, cy * CHUNK + dy))))
                         for dx in range(CHUNK)) for dy in range(CHUNK))


def region_manifest(seed):
    return {"id": "midgard", "generator": 1, "seed": seed, "origin": list(ORIGIN),
            "tiles": [SIZE, SIZE], "tile_size": TILE, "chunk_size": CHUNK,
            "terrains": list(TERRAIN_NAMES), "village": VILLAGE_RECT, "trails": TRAILS,
            "bridge": {"x": round(river_center(BRIDGE_Y) - 128), "y": BRIDGE_Y - BRIDGE_HALF,
                       "width": 256, "height": BRIDGE_HALF * 2},
            "obstacles": [{"id": f"midgard-obstacle-{index}", "x": x, "y": y, "radius": radius, "kind": kind}
                          for index, (x, y, radius, kind) in enumerate(OBSTACLES, 1)]}
