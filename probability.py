"""
Where the missing person is most likely to be.

Each tile gets a weight from its terrain, its elevation, and the trees around
it. The weights are normalized so the whole map adds up to 1.

There is no pygame in this file, so all of it can be tested with pytest.
Both grids are indexed [y][x], like the rest of the project.
"""

import config
from target_identifier import TREE, WATER, BLOCKING_TILES, get_cell, get_grid_size

# How each factor changes a tile's weight. 1.0 would mean no change.
WATER_FACTOR = 0.1        # a person is unlikely to be in water
ELEVATION_PENALTY = 0.5   # the highest ground is weighted this much lower than the lowest
TREE_BONUS = 0.5          # a tile surrounded by trees is weighted this much higher
DISTANCE_WEIGHT = 0.1     # how much travel distance counts against a tile when ranking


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


def build_probability_map(grid, elevation) -> list:
    """
    Return prob[y][x], the chance the person is on each tile. The map sums to 1.

    Args:
        grid: Rows of tile codes or Tile objects, indexed grid[y][x].
        elevation: Rows of tile heights, indexed elevation[y][x].

    Mountain tiles get 0, since people are never placed on them. Every other
    tile starts at 1 and is scaled by:
        water       WATER_FACTOR
        elevation   lower ground is likelier (down to 1 - ELEVATION_PENALTY)
        trees       more trees around the tile is likelier (up to 1 + TREE_BONUS)
    """
    width, height = get_grid_size(grid)
    low, high = config.MIN_ELEVATION, config.MAX_ELEVATION

    weights = [[0.0] * width for _ in range(height)]
    for y in range(height):
        for x in range(width):
            tile = get_cell(grid, (x, y))
            if tile in BLOCKING_TILES:
                continue

            weight = 1.0
            if tile == WATER:
                weight *= WATER_FACTOR
            altitude = (elevation[y][x] - low) / (high - low)
            weight *= 1 - ELEVATION_PENALTY * altitude
            weight *= 1 + TREE_BONUS * tree_density(grid, (x, y))
            weights[y][x] = weight

    total = sum(map(sum, weights))
    if total == 0:
        return weights
    return [[w / total for w in row] for row in weights]


def tile_score(probability, tile: tuple, pos: tuple) -> float:
    """Value of searching tile from pos: its probability, discounted by travel distance."""
    distance = max(abs(tile[0] - pos[0]), abs(tile[1] - pos[1]))
    return probability[tile[1]][tile[0]] / (1 + DISTANCE_WEIGHT * distance)