"""
Target identification: drone FOV, visibility, and object classification.

Grid format matches the terrain map (world.py):
  - grid is a list of rows (or a numpy array), indexed grid[y][x]
  - each cell holds a tile code (int), or any object with an .icon_num tile code
Positions are (x, y): x = column, y = row.
"""

import math
import random

# Tile codes (used by world.py and renderer.py)
EMPTY = 0               # any code not listed here also counts as empty
TREE = 1
MOUNTAIN = 2
BIG_MOUNTAIN = 3        # top-left tile of a 2x2 mountain
BIG_MOUNTAIN_PART = 4   # other three tiles of a 2x2 mountain
WATER = 5
SAND = 6
MOUNTAIN_TOP = 7

BLOCKING_TILES = {MOUNTAIN, MOUNTAIN_TOP, BIG_MOUNTAIN, BIG_MOUNTAIN_PART}

# Visibility rules
TREE_FACTOR = 0.5         # each tree in the way halves visibility
IDENTIFY_THRESHOLD = 75   # at or above: true type is reported
DETECT_THRESHOLD = 25     # at or above: reported as UNKNOWN

# PBI-16: how likely a lost person is to be on each terrain type
# Bigger number = more likely. These are guesses we can tune later.
TERRAIN_PRIORS = {
    EMPTY: 1.0,      # open ground
    SAND: 0.8,       # beach near water
    WATER: 0.5,      # people are less likely to be in the water
    TREE: 1.2,       # people often get lost in the forest
    MOUNTAIN: 0.4,   # hard to reach
}

DRONE_TREE_MULTIPLIERS = {
    "STANDARD": 1.0,   # each tree halves visibility (0.5)
    "THERMAL": 1.6,    # each tree keeps 80% of visibility (0.8)
}
DEFAULT_DRONE_TYPE = "STANDARD"

DIRECTIONS = {
    "N":  (0, -1),
    "NE": (1, -1),
    "E":  (1, 0),
    "SE": (1, 1),
    "S":  (0, 1),
    "SW": (-1, 1),
    "W":  (-1, 0),
    "NW": (-1, -1),
}

# Headings in order around the compass, starting east and turning clockwise
# (y grows downward on the map, so +90 degrees points south).
COMPASS = ["E", "SE", "S", "SW", "W", "NW", "N", "NE"]

DEFAULT_OBJECT_COUNTS = {"PERSON": 1, "ANIMAL": 3, "ROCK": 3}


def get_cell(grid, pos: tuple) -> int:
    """Return the tile code at (x, y). Works with ints or Tile objects."""
    x, y = pos
    cell = grid[y][x]
    return getattr(cell, "icon_num", cell)


def get_grid_size(grid) -> tuple:
    """Return (width, height) of a grid stored as rows."""
    height = len(grid)
    width = len(grid[0]) if height > 0 else 0
    return width, height


def heading_from_move(prev: tuple, cur: tuple, last_heading: str) -> str:
    """
    Return the drone's heading after moving from prev to cur.

    The heading is the direction of the move, including diagonals
    (e.g. moving down and right gives "SE").
    If the drone did not move, keep the last heading.
    """
    dx, dy = cur[0] - prev[0], cur[1] - prev[1]
    step = ((dx > 0) - (dx < 0), (dy > 0) - (dy < 0))

    if step == (0, 0):
        return last_heading

    for name, direction in DIRECTIONS.items():
        if direction == step:
            return name
    return last_heading


def smoothed_heading(last_step, step: tuple, last_heading: str) -> str:
    """
    Return a heading that follows the last two moves combined.

    Paths often zig-zag between a straight and a diagonal step (E, SE, E, SE).
    Facing each single step would make the cone flip back and forth, so the
    drone faces the direction of the two steps added together instead:
    E + SE points between them and rounds to SE, which stays steady.
    A turn (E then N) gives the in-between heading (NE) for one step.

    Args:
        last_step: (dx, dy) of the previous move, or None for the first move.
        step: (dx, dy) of this move.
        last_heading: Heading to keep if the drone did not move.
    """
    if step == (0, 0):
        return last_heading
    if last_step is not None:
        combined = (last_step[0] + step[0], last_step[1] + step[1])
        if combined != (0, 0):
            return heading_toward((0, 0), combined)
    return heading_from_move((0, 0), step, last_heading)


def heading_toward(drone_pos: tuple, target: tuple) -> str:
    """
    Return the heading (one of 8) that best faces the target.

    Each heading covers a 45-degree slice of the compass; the target's
    direction is rounded to the nearest one. If the target is the drone's
    own tile, "S" is returned.
    """
    dx = target[0] - drone_pos[0]
    dy = target[1] - drone_pos[1]

    if dx == 0 and dy == 0:
        return "S"

    angle = math.atan2(dy, dx)
    sector = round(angle / (math.pi / 4)) % 8
    return COMPASS[sector]


def is_diagonal(heading: str) -> bool:
    dx, dy = DIRECTIONS[heading]
    return dx != 0 and dy != 0


def get_fov_cells(drone_pos: tuple, heading: str, grid_size: tuple,
                  depth: int = 5, half_width: int = 2) -> list:
    """
    Return cells (x, y) inside the drone's cone-shaped FOV, nearest first.

    The cone holds the cells strictly within 45 degrees of the heading,
    up to `depth` steps away and at most `half_width` cells to either side
    of the center line. With the defaults, cardinal and diagonal cones
    both cover 19 cells on an open map.

    Args:
        drone_pos: (x, y) of the drone.
        heading: "N", "NE", "E", "SE", "S", "SW", "W", or "NW".
        grid_size: (width, height) of the grid.
        depth: Maximum number of cells forward.
        half_width: Maximum cone width on either side of its center.
    """
    if heading not in DIRECTIONS:
        raise ValueError("Heading must be one of " + ", ".join(DIRECTIONS))

    x, y = drone_pos
    width, height = grid_size
    dx, dy = DIRECTIONS[heading]

    candidates = []

    if not is_diagonal(heading):
        # Straight cone: rows that widen by one cell per step, up to half_width.
        perp_x, perp_y = -dy, dx
        for distance in range(1, depth + 1):
            cone_width = min(distance - 1, half_width)
            center_x = x + dx * distance
            center_y = y + dy * distance
            for offset in range(-cone_width, cone_width + 1):
                candidates.append((center_x + perp_x * offset,
                                   center_y + perp_y * offset))
    else:
        # Diagonal cone: cells that are at least one step along both parts
        # of the heading (e.g. right AND down for SE), within `depth` steps,
        # and at most `half_width` cells off the center diagonal.
        for distance in range(1, depth + 1):
            for step_x in range(1, distance + 1):
                for step_y in range(1, distance + 1):
                    if max(step_x, step_y) != distance:
                        continue
                    if abs(step_x - step_y) > half_width:
                        continue
                    candidates.append((x + dx * step_x, y + dy * step_y))

    return [(cx, cy) for cx, cy in candidates
            if 0 <= cx < width and 0 <= cy < height]


def step_toward(start: int, end: int) -> int:
    return 1 if end > start else -1


def get_path_cells(drone_pos: tuple, heading: str, cell: tuple) -> list:
    """
    Return the cells between the drone and the target, not including either.

    Straight headings: go forward along the heading until level with the
    target, then sideways to it (no diagonal steps).
    Diagonal headings: step diagonally until level with the target in one
    direction, then straight to it.
    Either way the path stays inside the cone.
    """
    if heading not in DIRECTIONS:
        raise ValueError("Heading must be one of " + ", ".join(DIRECTIONS))

    x, y = drone_pos
    target_x, target_y = cell
    path = []

    if is_diagonal(heading):
        while x != target_x and y != target_y:
            x += step_toward(x, target_x)
            y += step_toward(y, target_y)
            path.append((x, y))
        while x != target_x:
            x += step_toward(x, target_x)
            path.append((x, y))
        while y != target_y:
            y += step_toward(y, target_y)
            path.append((x, y))
    elif heading in ("N", "S"):
        # Forward = along y, then sideways = along x.
        while y != target_y:
            y += step_toward(y, target_y)
            path.append((x, y))
        while x != target_x:
            x += step_toward(x, target_x)
            path.append((x, y))
    else:
        # Forward = along x, then sideways = along y.
        while x != target_x:
            x += step_toward(x, target_x)
            path.append((x, y))
        while y != target_y:
            y += step_toward(y, target_y)
            path.append((x, y))

    # Drop the target cell itself.
    if path and path[-1] == cell:
        path.pop()

    return path


def terrain_prior(tile: int) -> float:
    """How likely a person is to be on this tile. Big mountains count as mountains."""
    if tile in BLOCKING_TILES:
        return TERRAIN_PRIORS[MOUNTAIN]
    return TERRAIN_PRIORS.get(tile, TERRAIN_PRIORS[EMPTY])


def starting_probabilities(grid) -> list:
    """
    Make the starting probability map from the terrain priors.

    Returns rows indexed [y][x] like the grid.
    Likely terrain gets a bigger number and all the numbers add up to 1.
    """
    width, height = get_grid_size(grid)
    weights = [[terrain_prior(get_cell(grid, (x, y))) for x in range(width)]
               for y in range(height)]
    total = sum(sum(row) for row in weights)
    if total == 0:
        return weights
    return [[w / total for w in row] for row in weights]

def tree_factor(drone_type: str = DEFAULT_DRONE_TYPE) -> float:
    """How much visibility one tree keeps for this drone type (0 to 1)."""
    return min(1.0, TREE_FACTOR * DRONE_TREE_MULTIPLIERS[drone_type])
  
def get_visibility(grid, drone_pos: tuple, cell: tuple, heading: str, drone_type: str = DEFAULT_DRONE_TYPE) -> int:
    """
    Return visibility from 0 to 100 for a target cell.

    Each tree on the path lowers visibility by tree_factor(drone_type).
    Any mountain tile on the path blocks visibility completely.
    Terrain in the target cell itself does not count.
    """
    visibility = 100
    factor = tree_factor(drone_type)
  
    for pos in get_path_cells(drone_pos, heading, cell):
        tile = get_cell(grid, pos)

        if tile in BLOCKING_TILES:
            return 0

        if tile == TREE:
            visibility *= factor

    return int(visibility)


def classify(obj_type: str, visibility: int):
    """Return the true type, 'UNKNOWN', or None."""
    if visibility >= IDENTIFY_THRESHOLD:
        return obj_type
    elif visibility >= DETECT_THRESHOLD:
        return "UNKNOWN"
    else:
        return None

def scan(grid, objects: dict, drone_pos: tuple, heading: str, depth: int = 5, half_width: int = 2, drone_type: str = DEFAULT_DRONE_TYPE) -> list:
    """
    Scan cells in the drone's FOV.

    Args:
        grid: Rows of tile codes or Tile objects, indexed grid[y][x].
        objects: Dict mapping (x, y) to object type, e.g. {(3, 4): "PERSON"}.
        drone_pos: (x, y) of the drone.
        heading: One of the 8 headings in DIRECTIONS.

    Returns:
        List of (position, reported_type, visibility).
        Objects below the detection threshold are left out.

    The drone also looks straight down at its own tile. An object directly
    below it is always identified, the same as hovering over it in inspect().
    """
    fov_cells = get_fov_cells(drone_pos, heading, get_grid_size(grid),
                              depth, half_width)

    detections = []

    if drone_pos in objects:
        detections.append((drone_pos, classify(objects[drone_pos], 100), 100))

    for cell in fov_cells:
        if cell not in objects:
            continue

        visibility = get_visibility(grid, drone_pos, cell, heading, drone_type)
        reported_type = classify(objects[cell], visibility)

        if reported_type is not None:
            detections.append((cell, reported_type, visibility))

    return detections


def inspect(grid, objects: dict, drone_pos: tuple, target: tuple, drone_type: str = DEFAULT_DRONE_TYPE):
    """
    Take a close look at one target cell, ignoring the cone.

    Used after the drone flies to a POI. If the drone is hovering over
    the target, it is always identified. Otherwise the drone faces the
    target and the normal visibility rules apply.

    Returns the true type, 'UNKNOWN', or None (nothing there / not visible).
    """
    if target not in objects:
        return None

    if drone_pos == target:
        return classify(objects[target], 100)

    heading = heading_toward(drone_pos, target)
    visibility = get_visibility(grid, drone_pos, target, heading, drone_type)
    return classify(objects[target], visibility)


def get_pois(detections: list) -> list:
    """Return positions (x, y) worth investigating (seen but not identified)."""
    return [pos for pos, reported_type, visibility in detections
            if reported_type == "UNKNOWN"]


def find_person(detections: list):
    """Return the (x, y) of an identified person, or None."""
    for pos, reported_type, visibility in detections:
        if reported_type == "PERSON":
            return pos
    return None


def place_objects(grid, counts: dict = None, exclude=(), seed=None, probability=None) -> dict:
    """
    Randomly place objects on tiles that are not mountains.

    Args:
        grid: Rows of tile codes or Tile objects, indexed grid[y][x].
        counts: How many of each type, e.g. {"PERSON": 1, "ANIMAL": 3}.
        exclude: Positions (x, y) to keep free, e.g. the drone's start.
        seed: Optional seed so the same layout can be reproduced.

    Returns:
        Dict mapping (x, y) to object type.
    """
    if counts is None:
        counts = DEFAULT_OBJECT_COUNTS

    rng = random.Random(seed)
    width, height = get_grid_size(grid)
    exclude = set(exclude)

    free_cells = [
        (x, y)
        for y in range(height)
        for x in range(width)
        if get_cell(grid, (x, y)) not in BLOCKING_TILES and (x, y) not in exclude
    ]
    total = sum(counts.values())
    if total > len(free_cells):
        raise ValueError("Not enough free tiles to place all objects")

    if probability is not None and counts.get("Person", 0) > 0:
        weights = [probability[y][x] for x, y in free_cells]

        if sum(weights) <= 0:
            raise ValueError("No valid cells have positive probability")

        person_cell = rng.choices(
            free_cells,
            weights=weights,
            k=1
        )[0]
        
        free_cells.remove(person_cell)

    else:
        person_cell = None

    # Randomly select positions for remaining objects
    chosen = rng.sample(free_cells, total - (1 if person_cell else 0))

    objects = {}
    i = 0

    for obj_type, count in counts.items():
        for _ in range(count):
            if obj_type == "Person" and person_cell is not None:
                objects[person_cell] = obj_type
                person_cell = None
            else:
                objects[chosen[i]] = obj_type
                i += 1

    return objects
