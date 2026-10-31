"""
Terrain map for the search area. No pygame here, so it can be tested headless.

Terrain codes come from target_identifier (EMPTY, TREE, MOUNTAIN, ...).
The map is stored as rows, indexed terrain[y][x], so it can be passed
straight to Mission and the target identification functions.
"""

import random

from grid import Grid
from target_identifier import EMPTY, TREE, MOUNTAIN, BLOCKING_TILES

# Relative odds of each terrain type when generating a random map.
TERRAIN_WEIGHTS = {EMPTY: 2, TREE: 1, MOUNTAIN: 1}
ELEVATION_RANGE = (-1, 3)   # small per-tile height jitter, in pixels


class TerrainMap:
    def __init__(self, width: int, height: int, seed=None):
        self.width = width
        self.height = height
        self.rng = random.Random(seed)
        self.terrain = []     # terrain[y][x] -> terrain code
        self.elevation = []   # elevation[y][x] -> height offset used when drawing
        self.randomize()

    def randomize(self):
        """Fill the map with random terrain."""
        codes = list(TERRAIN_WEIGHTS)
        weights = list(TERRAIN_WEIGHTS.values())
        self.terrain = [self.rng.choices(codes, weights, k=self.width)
                        for _ in range(self.height)]
        self.elevation = [[self.rng.randint(*ELEVATION_RANGE) for _ in range(self.width)]
                          for _ in range(self.height)]

    def in_bounds(self, pos: tuple) -> bool:
        x, y = pos
        return 0 <= x < self.width and 0 <= y < self.height

    def clear(self, pos: tuple):
        """Make a tile empty, e.g. so the drone never starts on a mountain."""
        x, y = pos
        self.terrain[y][x] = EMPTY

    def to_nav_grid(self) -> Grid:
        """Convert the terrain into the 0/1 occupancy grid navigation expects."""
        grid = Grid(self.width, self.height, obstacle_ratio=0.0)
        for y in range(self.height):
            for x in range(self.width):
                if self.terrain[y][x] in BLOCKING_TILES:
                    grid.grid[y][x] = 1
        return grid
