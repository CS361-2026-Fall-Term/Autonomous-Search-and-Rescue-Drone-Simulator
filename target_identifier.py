def get_cell(grid, pos):
    col, row = pos
    return grid[row][col]

def get_fov_cells(drone_pos, heading, grid_size, depth=5, half_width=2):
    """
    Return cells (column, row) inside the drone's cone-shaped FOV.

    drone_pos: (column, row)
    heading: "N", "E", "S", or "W"
    grid_size: (number_of_columns, number_of_rows)
    depth: maximum number of cells forward
    half_width: maximum cone width on either side of its center
    """
    col, row = drone_pos
    num_cols, num_rows = grid_size

    # Direction the drone is facing.
    directions = {
        "N": (0, -1),
        "E": (1, 0),
        "S": (0, 1),
        "W": (-1, 0)
    } 

    if heading not in directions:
        raise ValueError("Heading must be N, E, S, or W")

    dc, dr = directions[heading]

    # Perpendicular direction to the drone's heading.
    perp_col = -dr
    perp_row = dc

    visible_cells = []

    for distance in range(1, depth + 1):
        # Width increases with distance, up to half_width.
        width = min(distance - 1, half_width)

        # Center of this row of the cone.
        center_col = col + dc * distance
        center_row = row + dr * distance

        for offset in range(-width, width + 1):
            target_col = center_col + perp_col * offset
            target_row = center_row + perp_row * offset

            # Ignore cells outside the grid.
            if (0 <= target_col < num_cols and
                    0 <= target_row < num_rows):
                visible_cells.append((target_col, target_row))

    return visible_cells


def get_visibility(grid, drone_pos, cell):
    """Return 0-100 based on trees/mountains in between."""
    pass

def classify(obj_type, visibility):
    """Return obj_type, 'UNKNOWN', or None."""
    if visibility >= 75:
        return obj_type
    elif visibility >= 25:
        return 'UNKNOWN'
    else:
        return None

def scan(grid, objects, drone_pos, heading):
    """Combine the above; return list of detections."""
    pass
