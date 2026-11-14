"""
Terrain map for the search area. No pygame here, so it can be tested headless.

Terrain codes come from target_identifier (EMPTY, TREE, MOUNTAIN, ...).
The map is stored as rows, indexed terrain[y][x], so it can be passed
straight to Mission and the target identification functions.
"""

import random
import math
import config
from grid import Grid
from target_identifier import EMPTY, TREE, MOUNTAIN, BLOCKING_TILES,WATER,SAND,MOUNTAIN_TOP

# Relative odds of each terrain type when generating a random map.
TERRAIN_WEIGHTS = {EMPTY: 2, TREE: 1}
ELEVATION_RANGE = (config.MIN_ELEVATION, config.MAX_ELEVATION)   # tile height offset, in pixels
CONTOUR_ELEVATIONS = {0, 20, 40, 60}


class TerrainMap:
    def __init__(self, width: int, height: int, seed=None):
        self.width = width
        self.height = height
        self.rng = random.Random(seed)
        self.terrain = []     # terrain[y][x] -> terrain code
        self.elevation = []   # elevation[y][x] -> height offset used when drawing
        self.contours = []    # contours[y][x] -> True if a contour line crosses the tile
        self.randomize()

        

    def generate_elevation(self):
        elevation = [[0.0 for _ in range(self.width)]
                    for _ in range(self.height)]
        
        num_hills = max(2, (self.width * self.height) // 50)

        for _ in range(num_hills):
            cx = self.rng.uniform(0, self.width)
            cy = self.rng.uniform(0, self.height)

            
            height = self.rng.uniform(-12, 15)
            radius = self.rng.uniform(2, 5)

            for y in range(self.height):
                for x in range(self.width):
                    distance_sq = (x - cx) ** 2 + (y - cy) ** 2

                    contribution = height * math.exp(
                        -distance_sq / (2 * radius ** 2)
                    )

                    elevation[y][x] += round(contribution,4)
        # print(elevation)
        # Add small-scale variation
        # for y in range(self.height):
        #     for x in range(self.width):
        #         elevation[y][x] += self.rng.uniform(-2, 2)

        # Normalize to desired elevation range
        min_elev = min(map(min, elevation))
        max_elev = max(map(max, elevation))
        if max_elev == min_elev:   # flat map (e.g. a single tile): avoid dividing by zero
            max_elev = min_elev + 1

        for y in range(self.height):
            for x in range(self.width):
                normalized = (elevation[y][x] - min_elev) / (
                    max_elev - min_elev
                )

                elevation[y][x] = round(
                    ELEVATION_RANGE[0] +
                    normalized * (ELEVATION_RANGE[1] - ELEVATION_RANGE[0])
                )

        return elevation

    def randomize(self):
        """Fill the map with random terrain and mark contour lines."""
        codes = list(TERRAIN_WEIGHTS)
        weights = list(TERRAIN_WEIGHTS.values())
        self.elevation = self.generate_elevation()
        self.terrain = [self.rng.choices(codes, weights, k=self.width)
                        for _ in range(self.height)]
        T_RANGE = ELEVATION_RANGE[1]-ELEVATION_RANGE[0]
        T_MIN = ELEVATION_RANGE[0]
        for i in range(self.height):
            for j in range(self.width):
                if self.elevation[i][j] <= T_RANGE * 0.2 + T_MIN:
                    self.terrain[i][j] = WATER
                elif self.elevation[i][j] <= T_RANGE * 0.25 + T_MIN:
                    self.terrain[i][j] = SAND
                elif self.elevation[i][j] >= T_RANGE * 0.95 + T_MIN:
                    self.terrain[i][j] = MOUNTAIN_TOP
                elif self.elevation[i][j] >= T_RANGE * 0.7 + T_MIN:
                    self.terrain[i][j] = MOUNTAIN
                  
        # Contour lines are a separate layer, so they never change the terrain.
        self.contours = [[any(abs(self.elevation[y][x] - level) < 2
                              for level in CONTOUR_ELEVATIONS)
                          for x in range(self.width)]
                         for y in range(self.height)]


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
