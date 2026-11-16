"""
Terrain map for the search area. No pygame here, so it can be tested headless.

Terrain codes come from target_identifier (EMPTY, TREE, MOUNTAIN, ...).
The map is stored as rows, indexed terrain[y][x], so it can be passed
straight to Mission and the target identification functions.
"""

import random
import math
from collections import deque

import config
from grid import Grid, DIRECTIONS
from target_identifier import EMPTY, TREE, MOUNTAIN, BLOCKING_TILES,WATER,SAND,MOUNTAIN_TOP

# Relative odds of each terrain type when generating a random map.
TERRAIN_WEIGHTS = {EMPTY: 2, TREE: 1}
ELEVATION_RANGE = (config.MIN_ELEVATION, config.MAX_ELEVATION)   # tile height offset, in pixels
CONTOUR_ELEVATIONS = {0, 20, 40, 60}
MIN_START_AREA_SHARE = 0.25   # drone start must reach at least this share of open tiles
# Elevation bands, as a share of the elevation range (0 = lowest, 1 = highest).
WATER_LEVEL = 0.2
SAND_LEVEL = 0.25
MOUNTAIN_LEVEL = 0.7
PEAK_LEVEL = 0.95
LOWLAND_MOISTURE = 0.4        # share of moisture that comes from being low ground (water collects there)


class TerrainMap:
    def __init__(self, width: int, height: int, seed=None):
        self.width = width
        self.height = height
        self.rng = random.Random(seed)
        self.terrain = []     # terrain[y][x] -> terrain code
        self.elevation = []   # elevation[y][x] -> height offset used when drawing
        self.contours = []    # contours[y][x] -> True if a contour line crosses the tile
        self.moisture = []    # moisture[y][x] -> 0 (dry) to 1 (wet), only changes how the map looks
        self.version = 0      # goes up whenever the terrain changes, so drawings know to redo it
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
                if self.elevation[i][j] <= T_RANGE * WATER_LEVEL + T_MIN:
                    self.terrain[i][j] = WATER
                elif self.elevation[i][j] <= T_RANGE * SAND_LEVEL + T_MIN:
                    self.terrain[i][j] = SAND
                elif self.elevation[i][j] >= T_RANGE * PEAK_LEVEL + T_MIN:
                    self.terrain[i][j] = MOUNTAIN_TOP
                elif self.elevation[i][j] >= T_RANGE * MOUNTAIN_LEVEL + T_MIN:
                    self.terrain[i][j] = MOUNTAIN
                  
        # Contour lines are a separate layer, so they never change the terrain.
        self.contours = [[any(abs(self.elevation[y][x] - level) < 2
                              for level in CONTOUR_ELEVATIONS)
                          for x in range(self.width)]
                         for y in range(self.height)]
        self.moisture = self.generate_moisture()
        self.texture_seed = self.rng.randrange(2**32)   # same map, same look, even if redrawn
        self.version += 1

    def generate_moisture(self):
        """
        Smooth 0-1 wetness for each tile: random wet and dry patches, plus
        low ground being wetter. Made after the terrain so it never changes it.
        """
        patches = [[0.0] * self.width for _ in range(self.height)]
        for _ in range(max(2, (self.width * self.height) // 80)):
            cx = self.rng.uniform(0, self.width)
            cy = self.rng.uniform(0, self.height)
            strength = self.rng.uniform(-1, 1)
            radius = self.rng.uniform(3, 8)
            for y in range(self.height):
                for x in range(self.width):
                    distance_sq = (x - cx) ** 2 + (y - cy) ** 2
                    patches[y][x] += strength * math.exp(-distance_sq / (2 * radius ** 2))

        low = min(map(min, patches))
        spread = (max(map(max, patches)) - low) or 1.0
        e_low, e_high = ELEVATION_RANGE
        return [[(1 - LOWLAND_MOISTURE) * (patches[y][x] - low) / spread
                 + LOWLAND_MOISTURE * (e_high - self.elevation[y][x]) / (e_high - e_low)
                 for x in range(self.width)]
                for y in range(self.height)]


    def in_bounds(self, pos: tuple) -> bool:
        x, y = pos
        return 0 <= x < self.width and 0 <= y < self.height

    def clear(self, pos: tuple):
        """Make a tile empty, e.g. so the drone never starts on a mountain."""
        x, y = pos
        if self.terrain[y][x] != EMPTY:
            self.terrain[y][x] = EMPTY
            self.version += 1

    def _open_neighbors(self, pos: tuple):
        x, y = pos
        for dx, dy in DIRECTIONS:
            nx, ny = x + dx, y + dy
            if self.in_bounds((nx, ny)):
                yield (nx, ny)

    def reachable_from(self, pos: tuple) -> set:
        """Tiles the drone can fly to from pos without crossing a blocking tile."""
        seen = {pos}
        stack = [pos]
        while stack:
            for n in self._open_neighbors(stack.pop()):
                if n not in seen and self.terrain[n[1]][n[0]] not in BLOCKING_TILES:
                    seen.add(n)
                    stack.append(n)
        return seen

    def open_start(self, pos: tuple, min_share: float = MIN_START_AREA_SHARE):
        """
        Clear pos, and if it is walled into a small pocket (less than min_share of
        all open tiles), cut a pass through the fewest blocking tiles to the
        largest open area, so the drone always has room to search.
        """
        self.clear(pos)
        open_tiles = {(x, y) for y in range(self.height) for x in range(self.width)
                      if self.terrain[y][x] not in BLOCKING_TILES}
        if len(self.reachable_from(pos)) >= min_share * len(open_tiles):
            return

        # Largest open area.
        largest, unvisited = set(), set(open_tiles)
        while unvisited:
            area = self.reachable_from(unvisited.pop())
            unvisited -= area
            if len(area) > len(largest):
                largest = area

        # 0-1 BFS: entering a blocking tile costs 1, open tiles cost 0.
        cost = {pos: 0}
        came_from = {}
        queue = deque([pos])
        while queue:
            cur = queue.popleft()
            if cur in largest:
                break
            for n in self._open_neighbors(cur):
                step = 1 if self.terrain[n[1]][n[0]] in BLOCKING_TILES else 0
                if cost[cur] + step < cost.get(n, float("inf")):
                    cost[n] = cost[cur] + step
                    came_from[n] = cur
                    (queue.appendleft if step == 0 else queue.append)(n)

        while cur != pos:
            self.clear(cur)
            cur = came_from[cur]

    def to_nav_grid(self) -> Grid:
        """Convert the terrain into the 0/1 occupancy grid navigation expects."""
        grid = Grid(self.width, self.height, obstacle_ratio=0.0)
        for y in range(self.height):
            for x in range(self.width):
                if self.terrain[y][x] in BLOCKING_TILES:
                    grid.grid[y][x] = 1
        return grid
