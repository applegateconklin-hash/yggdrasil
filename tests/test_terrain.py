import unittest

from yggdrasil.terrain import (CHUNK, OBSTACLES, SIZE, TERRAIN_NAMES, center, clear_segment,
                               navigate, open_tile, river_center, terrain, terrain_chunk, tile_at, walkable)
from yggdrasil.world import PLACES, VILLAGE, resident_position, route


class MidgardTests(unittest.TestCase):
    def test_region_grid_and_terrain_distribution(self):
        from collections import Counter

        count = Counter()
        for x in range(SIZE // CHUNK):
            for y in range(SIZE // CHUNK):
                chunk = terrain_chunk(x, y)
                self.assertEqual(len(chunk), CHUNK)
                self.assertTrue(all(len(row) == CHUNK for row in chunk))
                count.update("".join(chunk))
        actual = {name: count[str(index)] / SIZE ** 2 for index, name in enumerate(TERRAIN_NAMES)}
        self.assertAlmostEqual(sum(actual.values()), 1)
        for name, target in {"meadow": .35, "woodland": .30, "village": .15, "clearing": .10}.items():
            self.assertLess(abs(actual[name] - target), .03)
        self.assertLess(abs(actual["water"] + actual["bank"] - .10), .03)

    def test_bridge_is_necessary_and_obstacles_cannot_be_crossed(self):
        from collections import deque

        start = tile_at(PLACES["arrival"]["x"], PLACES["arrival"]["y"])
        goals = {tile_at(place["x"], place["y"]) for place in PLACES.values()}

        def connected(block_bridge):
            seen = {start}
            queue = deque([start])
            while queue:
                current = queue.popleft()
                for dx, dy in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                    neighbor = current[0] + dx, current[1] + dy
                    if neighbor in seen or not open_tile(neighbor):
                        continue
                    if block_bridge and terrain(*center(*neighbor)) == "bridge":
                        continue
                    seen.add(neighbor)
                    queue.append(neighbor)
            return seen

        self.assertTrue(goals <= connected(False))
        remote = PLACES["east-bank"]
        self.assertNotIn(tile_at(remote["x"], remote["y"]), connected(True))
        self.assertFalse(clear_segment((1320, 985), (1790, 985)))
        for x, y, r, _ in OBSTACLES:
            self.assertFalse(walkable(x, y))
            self.assertFalse(clear_segment((x - r - 8, y), (x + r + 8, y)))
        for x, y in ((float("nan"), 1), (-1161, 0), (2040, 0), (0, 2000)):
            self.assertFalse(walkable(x, y))
        self.assertFalse(walkable(river_center(985), 985))
        self.assertTrue(walkable(river_center(390), 390))

    def test_all_landmark_routes_are_valid_and_movement_matches_saved_path(self):
        for start in PLACES:
            for finish in PLACES:
                points = route(start, finish)
                self.assertTrue(points, (start, finish))
                self.assertEqual(points[-1], [PLACES[finish]["x"], PLACES[finish]["y"]])
                self.assertTrue(all(clear_segment(a, b) for a, b in zip(points, points[1:])),
                                (start, finish))
        coordinates = {key: (place["x"], place["y"]) for key, place in VILLAGE.items()}
        self.assertEqual(coordinates, {"home": (255, 240), "library": (895, 228),
                                      "crossroads": (578, 399), "garden": (256, 579),
                                      "workshop": (902, 580), "arrival": (578, 704)})
        state = {"place": "crossroads", "tick": 6, "activity": {
            "kind": "moving", "start": 0, "until": 12, "path": route("home", "crossroads")}}
        self.assertEqual(resident_position(state), (337, 399))
        self.assertEqual(navigate((-1169, 1), (255, 240)), [])
