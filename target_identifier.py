"""
Target identification: drone FOV, visibility, and object classification.

Grid format matches the terrain map (world.py):
  - grid is a list of rows (or a numpy array), indexed grid[y][x]
  - each cell holds a tile code (int), or any object with an .icon_num tile code
Positions are (x, y): x = column, y = row.
"""

import random

# Tile codes (used by world.py and renderer.py)
EMPTY = 0               # any code not listed here also counts as empty
TREE = 1
MOUNTAIN = 2
BIG_MOUNTAIN = 3        # top-left tile of a 2x2 mountain
BIG_MOUNTAIN_PART = 4   # other three tiles of a 2x2 mountain
WATER = 5
SAND = 6

BLOCKING_TILES = {MOUNTAIN, BIG_MOUNTAIN, BIG_MOUNTAIN_PART,WATER}

# Visibility rules
TREE_FACTOR = 0.5         # each tree in the way halves visibility
IDENTIFY_THRESHOLD = 75   # at or above: true type is reported
DETECT_THRESHOLD = 25     # at or above: reported as UNKNOWN

DIRECTIONS = {
    "N": (0, -1),
    "E": (1, 0),
    "S": (0, 1),
    "W": (-1, 0),
}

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

    The drone can move diagonally, but the FOV cone only faces N/E/S/W.
    For a diagonal move, keep the last heading if it matches one part
    of the move; otherwise pick the vertical direction.
    If the drone did not move, keep the last heading.
    """
    dx, dy = cur[0] - prev[0], cur[1] - prev[1]

    options = []
    if dy < 0:
        options.append("N")
    if dy > 0:
        options.append("S")
    if dx > 0:
        options.append("E")
    if dx < 0:
        options.append("W")

    if not options:
        return last_heading
    if last_heading in options:
        return last_heading
    return options[0]


def heading_toward(drone_pos: tuple, target: tuple) -> str:
    """
    Return the N/E/S/W heading that best faces the target.
    Uses the larger of the two distances; ties go to N/S.
    """
    dx = target[0] - drone_pos[0]
    dy = target[1] - drone_pos[1]

    if abs(dy) >= abs(dx):
        return "S" if dy > 0 else "N"
    return "E" if dx > 0 else "W"


def get_fov_cells(drone_pos: tuple, heading: str, grid_size: tuple,
                  depth: int = 5, half_width: int = 2) -> list:
    """
    Return cells (x, y) inside the drone's cone-shaped FOV.

    Args:
        drone_pos: (x, y) of the drone.
        heading: "N", "E", "S", or "W".
        grid_size: (width, height) of the grid.
        depth: Maximum number of cells forward.
        half_width: Maximum cone width on either side of its center.
    """
    if heading not in DIRECTIONS:
        raise ValueError("Heading must be N, E, S, or W")

    x, y = drone_pos
    width, height = grid_size
    dx, dy = DIRECTIONS[heading]

    # Perpendicular to the heading, used to widen the cone.
    perp_x = -dy
    perp_y = dx

    visible_cells = []

    for distance in range(1, depth + 1):
        cone_width = min(distance - 1, half_width)

        center_x = x + dx * distance
        center_y = y + dy * distance

        for offset in range(-cone_width, cone_width + 1):
            target_x = center_x + perp_x * offset
            target_y = center_y + perp_y * offset

            if 0 <= target_x < width and 0 <= target_y < height:
                visible_cells.append((target_x, target_y))

    return visible_cells


def step_toward(start: int, end: int) -> int:
    return 1 if end > start else -1


def get_path_cells(drone_pos: tuple, heading: str, cell: tuple) -> list:
    """
    Return the cells between the drone and the target, not including either.

    No diagonal steps: the path goes straight forward along the heading
    until it is level with the target, then sideways to the target.
    This keeps the path inside the cone.
    """
    if heading not in DIRECTIONS:
        raise ValueError("Heading must be N, E, S, or W")

    x, y = drone_pos
    target_x, target_y = cell
    path = []

    if heading in ("N", "S"):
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


def get_visibility(grid, drone_pos: tuple, cell: tuple, heading: str) -> int:
    """
    Return visibility from 0 to 100 for a target cell.

    Each tree on the path halves visibility.
    Any mountain tile on the path blocks visibility completely.
    Terrain in the target cell itself does not count.
    """
    visibility = 100

    for pos in get_path_cells(drone_pos, heading, cell):
        tile = get_cell(grid, pos)

        if tile in BLOCKING_TILES:
            return 0

        if tile == TREE:
            visibility *= TREE_FACTOR

    return int(visibility)


def classify(obj_type: str, visibility: int):
    """Return the true type, 'UNKNOWN', or None."""
    if visibility >= IDENTIFY_THRESHOLD:
        return obj_type
    elif visibility >= DETECT_THRESHOLD:
        return "UNKNOWN"
    else:
        return None


def scan(grid, objects: dict, drone_pos: tuple, heading: str,
         depth: int = 5, half_width: int = 2) -> list:
    """
    Scan cells in the drone's FOV.

    Args:
        grid: Rows of tile codes or Tile objects, indexed grid[y][x].
        objects: Dict mapping (x, y) to object type, e.g. {(3, 4): "PERSON"}.
        drone_pos: (x, y) of the drone.
        heading: "N", "E", "S", or "W".

    Returns:
        List of (position, reported_type, visibility).
        Objects below the detection threshold are left out.
    """
    fov_cells = get_fov_cells(drone_pos, heading, get_grid_size(grid),
                              depth, half_width)

    detections = []

    for cell in fov_cells:
        if cell not in objects:
            continue

        visibility = get_visibility(grid, drone_pos, cell, heading)
        reported_type = classify(objects[cell], visibility)

        if reported_type is not None:
            detections.append((cell, reported_type, visibility))

    return detections


def inspect(grid, objects: dict, drone_pos: tuple, target: tuple):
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
    visibility = get_visibility(grid, drone_pos, target, heading)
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


def place_objects(grid, counts: dict = None, exclude=(), seed=None) -> dict:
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

    chosen = rng.sample(free_cells, total)

    objects = {}
    i = 0
    for obj_type, count in counts.items():
        for _ in range(count):
            objects[chosen[i]] = obj_type
            i += 1

    return objects