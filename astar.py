import heapq


def heuristic(a: tuple, b: tuple) -> int:
    """
    Chebyshev distance between two grid cells.

    Matches 8-connected movement where a diagonal step costs the same as a
    straight one, so it never overestimates and A* paths stay shortest.
    """
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def astar(grid, start: tuple, goal: tuple) -> tuple:
    """
    A* pathfinding on a grid.

    Args:
        grid: Object with a get_neighbors(x, y) method.
        start: (x, y) start cell.
        goal:  (x, y) goal cell.

    Returns:
        path: List of (x, y) from start to goal, or None if unreachable.
        explored: List of visited nodes in order (useful for visualization).
    """
    open_set = []
    heapq.heappush(open_set, (0, start))

    came_from = {}
    g_score = {start: 0}
    explored = []
    visited = set()

    while open_set:
        _, current = heapq.heappop(open_set)

        if current in visited:
            continue
        visited.add(current)
        explored.append(current)

        if current == goal:
            path = []
            while current in came_from:
                path.append(current)
                current = came_from[current]
            path.append(start)
            path.reverse()
            return path, explored

        for neighbor in grid.get_neighbors(*current):
            tentative_g = g_score[current] + 1
            if tentative_g < g_score.get(neighbor, float("inf")):
                came_from[neighbor] = current
                g_score[neighbor] = tentative_g
                heapq.heappush(open_set, (tentative_g + heuristic(neighbor, goal), neighbor))

    return None, explored
