"""
Where the missing person is most likely to be.

Each tile gets a weight from its terrain, its elevation, and the trees around
it. The weights are normalized so the whole map adds up to 1.

There is no pygame in this file, so all of it can be tested with pytest.
Both grids are indexed [y][x], like the rest of the project.
"""
import math
import heapq
import config
from target_identifier import MOUNTAIN_TOP,MOUNTAIN, EMPTY, TREE, WATER, SAND, BLOCKING_TILES, get_cell, get_grid_size

# How each factor changes a tile's weight. 1.0 would mean no change.
WATER_FACTOR = 0.1        # a person is unlikely to be in water
ELEVATION_PENALTY = 1.0   # the highest ground is weighted this much lower than the lowest
DEFAULT_TIME_ELAPSED = 20
DISTANCE_SCALE = 10
TREE_BONUS = 0.3
# TREE_BONUS = 0.5          # a tile surrounded by trees is weighted this much higher
DISTANCE_WEIGHT = 0.1     # how much travel distance counts against a tile when ranking
TILE_OBSCURITY_WEIGHT = {MOUNTAIN_TOP: 1.25, MOUNTAIN:1.25, TREE:1.5, EMPTY:1, WATER: 1.15, SAND:0.95}
TILE_TRAVERSAL_WEIGHT = {MOUNTAIN_TOP: 5,MOUNTAIN:2.0, TREE:1.5, EMPTY:1, WATER: 2.5, SAND:1}

def tree_density(grid, pos: tuple) -> float:
    """Fraction (0 to 1) of the tiles in the 3x3 block around pos that are trees."""
    x, y = pos
    width, height = get_grid_size(grid)
    trees = 0
    total = 0
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            nx, ny = x + dx, y + dy
            if 0 <= nx < width and 0 <= ny < height:
                total += 1
                if get_cell(grid, (nx, ny)) == TREE:
                    trees += 1
    return trees / total





def travel_distances(grid, lkp: tuple) -> list:
    """
    Return dist[y][x], the cheapest walking cost from lkp to each tile,
    using TILE_TRAVERSAL_WEIGHT. With no lkp, every tile is distance 0.
    """
    width, height = get_grid_size(grid)
    if lkp is None:
        return [[0.0] * width for _ in range(height)]

    lx, ly = lkp
    distances = [
        [float("inf") for _ in range(width)]
        for _ in range(height)
    ]
    distances[ly][lx] = 0
    queue = [(0, lx, ly)]

    directions = [
        (-1, -1, math.sqrt(2)), (0, -1, 1), (1, -1, math.sqrt(2)),
        (-1,  0, 1),                         (1,  0, 1),
        (-1,  1, math.sqrt(2)), (0,  1, 1), (1,  1, math.sqrt(2))
    ]

    while queue:
        current_dist, x, y = heapq.heappop(queue)

        if current_dist > distances[y][x]:
            continue

        for dx, dy, step_length in directions:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < width and 0 <= ny < height):
                continue
            next_tile = get_cell(grid,(nx, ny))
            current_tile = get_cell(grid,(x, y))
            # Average the movement costs of the two tiles.
            movement_cost = (
                traversal_weight(current_tile)
                + traversal_weight(next_tile)
            ) / 2
            new_dist = current_dist + movement_cost * step_length
            if new_dist < distances[ny][nx]:
                distances[ny][nx] = new_dist
                heapq.heappush(queue, (new_dist, nx, ny))
    return distances


def traversal_weight(tile: int) -> float:
    """Walking cost of a tile. Codes not in the table (e.g. big mountains) cost like a mountain or open ground."""
    if tile in TILE_TRAVERSAL_WEIGHT:
        return TILE_TRAVERSAL_WEIGHT[tile]
    return TILE_TRAVERSAL_WEIGHT[MOUNTAIN] if tile in BLOCKING_TILES else TILE_TRAVERSAL_WEIGHT[EMPTY]


def obscurity_weight(tile: int) -> float:
    if tile in TILE_OBSCURITY_WEIGHT:
        return TILE_OBSCURITY_WEIGHT[tile]
    return TILE_OBSCURITY_WEIGHT[MOUNTAIN] if tile in BLOCKING_TILES else TILE_OBSCURITY_WEIGHT[EMPTY]


def build_probability_map(grid, elevation, lkp=None) -> list:
    """
    Return prob[y][x], the chance the person is on each tile. The map sums to 1.

    Args:
        grid: Rows of tile codes or Tile objects, indexed grid[y][x].
        elevation: Rows of tile heights, indexed elevation[y][x].
        lkp: Last known position (x, y). If None, distance doesn't affect the map.

    Every tile starts at 1 and is scaled by:
        distance    farther walking distance from the lkp is less likely
        terrain     TILE_OBSCURITY_WEIGHT (hidden tiles are likelier)
        elevation   lower ground is likelier (down to 1 - ELEVATION_PENALTY)
        trees       more trees around the tile is likelier (up to 1 + TREE_BONUS)
    """
    width, height = get_grid_size(grid)
    low, high = config.MIN_ELEVATION, config.MAX_ELEVATION
    distances = travel_distances(grid, lkp)

    scores = [
        [0.0 for _ in range(width)]
        for _ in range(height)
    ]

    for y in range(height):
        for x in range(width):
            tile = get_cell(grid,(x, y))

            # Unreachable tiles receive zero.
            distance = distances[y][x]
            if math.isinf(distance):
                continue

            # Distance: likelihood decreases with travel distance.
            distance_score = math.exp(-distance / DISTANCE_SCALE)

            # Terrain: use the tile's obscurity multiplier.
            obscurity_score = obscurity_weight(tile)

            # Elevation: lower ground receives a higher score.
            elevation_value = elevation[y][x]
            elevation_range = high - low

            if elevation_range > 0:
                normalized_elevation = (
                    (elevation_value - low) / elevation_range
                )
                normalized_elevation = max(
                    0.0, min(1.0, normalized_elevation)
                )
            else:
                normalized_elevation = 0.0

            elevation_score = (
                1.0 - ELEVATION_PENALTY * normalized_elevation
            )

            # Trees: nearby trees increase the tile's likelihood.
            tree_count = tree_density(grid, (x,y))
            tree_score = 1.0 + TREE_BONUS * tree_count

            # Combine the individual factors.
            scores[y][x] = (
                distance_score
                * obscurity_score
                * elevation_score
                * tree_score
            )

    #  * TILE_OBSCURITY_WEIGHT[get_cell(grid,(x,y))]
    #distance_score = math.exp(-distance / DISTANCE_SCALE)
    # scores = [[math.exp(-distances[y][x] / DISTANCE_SCALE) for x in range(width)] for y in range(height)]
    # print(weights)
    total = sum([sum(i) for i in scores])
    # print(total)
    if total == 0:
        return scores
    return [[round(w / total,10) for w in row] for row in scores]


def tile_score(probability, tile: tuple, pos: tuple) -> float:
    """Value of searching tile from pos: its probability, discounted by travel distance."""
    distance = max(abs(tile[0] - pos[0]), abs(tile[1] - pos[1]))
    return probability[tile[1]][tile[0]] / (1 + DISTANCE_WEIGHT * distance)