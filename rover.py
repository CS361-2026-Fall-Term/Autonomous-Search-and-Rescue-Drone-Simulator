from grid import Grid, DIRECTIONS
from sensor import LidarSensor
from astar import astar
from frontier import nearest_frontier, UNKNOWN
import numpy as np

# Rover states
MOVING = 'moving'
SUCCESS = 'success'
STUCK = 'stuck'


class OptimisticGrid:
    """Wrapper that treats UNKNOWN cells as free for optimistic planning."""

    def __init__(self, known_map):
        self.km = known_map
        self.width = known_map.width
        self.height = known_map.height
        self.grid = known_map.grid  # for visualizer compatibility

    def get_neighbors(self, x, y):
        result = []
        for dx, dy in DIRECTIONS:
            nx, ny = x+dx, y+dy
            if 0 <= nx < self.width and 0 <= ny < self.height:
                if self.km.grid[ny][nx] != 1:  # free or unknown = passable
                    result.append((nx, ny))
        return result


class Rover:
    """
    Autonomous rover using Optimistic A*:
    - Unknown cells assumed free (optimistic)
    - Replans only when obstacle found on current path
    - Falls back to frontier exploration if goal appears unreachable

    Can be driven two ways:
    - run(): plan and drive the whole route at once (headless / replay)
    - update(dt): drive in real time, `speed` cells per second
    """

    def __init__(self, grid: Grid, start: tuple, goal: tuple, sensor_radius: int = 4,
                 speed: float = 3.0, max_steps: int = 5000, diagonal_cost: float = 1.0):
        """
        diagonal_cost: how many straight steps' worth of time a diagonal step takes.
            1.0 (default) treats diagonals like straight steps; sqrt(2) makes the
            rover move at the same real speed in every direction.
        """
        self.ground_truth = grid
        self.start = start
        self.goal = goal
        self.position = start
        self.sensor = LidarSensor(radius=sensor_radius)
        self.speed = speed
        self.max_steps = max_steps
        self.diagonal_cost = diagonal_cost

        self.known_map = Grid(grid.width, grid.height, obstacle_ratio=0.0)
        self.known_map.grid = np.full((grid.height, grid.width), UNKNOWN, dtype=int)

        self.path = []
        self.history = []
        self.scan_history = []
        self.replans = 0
        self.mode_history = []
        self.current_target = None

        self.state = SUCCESS if start == goal else MOVING
        self._step_timer = 0.0

    def is_goal_reachable(self) -> bool:
        """Check against the ground truth whether the goal can be reached at all."""
        path, _ = astar(self.ground_truth, self.position, self.goal)
        return path is not None

    def _obstacle_on_path(self):
        """Check if any known obstacle appeared on the upcoming path."""
        for (x, y) in self.path[1:self.sensor.radius + 2]:
            if self.known_map.grid[y][x] == 1:
                return True
        return False

    def _plan_optimistic(self, target):
        """Plan to target treating unknowns as free."""
        og = OptimisticGrid(self.known_map)
        path, _ = astar(og, self.position, target)
        return path

    def _replan(self):
        # Primary: optimistic path to goal
        path = self._plan_optimistic(self.goal)
        if path:
            self.current_target = self.goal
            self.mode_history.append('goal')
            return path

        # Fallback: frontier exploration
        f = nearest_frontier(self.known_map, self.position)
        if f:
            path = self._plan_optimistic(f)
            if path:
                self.current_target = f
                self.mode_history.append('frontier')
                return path

        self.mode_history.append('stuck')
        return None

    def _sense(self) -> bool:
        """Scan from the current cell and update the known map. Returns True if it changed."""
        obs = self.sensor.scan(self.ground_truth, *self.position)
        self.scan_history.append((self.position, obs))

        map_changed = False
        for (x, y), val in obs.items():
            if self.known_map.grid[y][x] != val:
                self.known_map.grid[y][x] = val
                map_changed = True
        return map_changed

    def plan_ahead(self):
        """
        Scan and plan before the first move, so the next cell is known while
        the drone is still flying toward it. Does nothing once a path exists.
        """
        if self.state != MOVING or self.path:
            return
        self._sense()
        self.path = self._replan()
        self.replans += 1

    @property
    def next_cell(self):
        """The cell the rover is currently flying toward, or None."""
        if self.state == MOVING and self.path and len(self.path) >= 2:
            return self.path[1]
        return None

    def _step_cost(self) -> float:
        """Time cost of the next step, in straight steps: diagonal_cost for diagonals."""
        nxt = self.next_cell
        if nxt is not None and nxt[0] != self.position[0] and nxt[1] != self.position[1]:
            return self.diagonal_cost
        return 1.0

    @property
    def step_progress(self) -> float:
        """How far (0 to 1) the rover is through its current step."""
        if self.next_cell is None:
            return 0.0
        return min(self._step_timer / self._step_cost(), 1.0)

    def step(self):
        """Scan, replan if needed, and move one cell. Returns False if no move was made."""
        if self.position == self.goal:
            return False

        map_changed = self._sense()

        needs_replan = (
            not self.path
            or self.position == self.current_target
            or (map_changed and self._obstacle_on_path())
        )

        if needs_replan:
            self.path = self._replan()
            self.replans += 1
        else:
            self.mode_history.append('goal' if self.current_target == self.goal else 'frontier')

        if not self.path or len(self.path) < 2:
            return False

        self.history.append(self.position)
        self.position = self.path[1]
        self.path = self.path[1:]
        return True

    def _advance(self):
        """Take one step and update the rover's state."""
        moved = self.step()
        if self.position == self.goal:
            self.state = SUCCESS
        elif not moved or len(self.history) >= self.max_steps:
            self.state = STUCK
        return moved

    def update(self, dt: float) -> list:
        """
        Drive the rover in real time.

        Args:
            dt: Seconds since the last update.

        Returns:
            The cells entered during this update, in order (usually zero or one).
        """
        entered = []
        if self.state != MOVING:
            return entered

        self.plan_ahead()
        self._step_timer += dt * self.speed
        while self.state == MOVING:
            cost = self._step_cost()
            if self._step_timer < cost:
                break
            self._step_timer -= cost
            if self._advance():
                entered.append(self.position)
        return entered

    def run(self, max_steps=None):
        """Drive the whole route at once. Returns 'success', 'unreachable', or 'stuck'."""
        if max_steps is not None:
            self.max_steps = max_steps
        if not self.is_goal_reachable():
            return 'unreachable'
        while self.state == MOVING:
            self._advance()
        return self.state
