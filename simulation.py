"""
Search-and-rescue simulation: terrain, drone movement, and mission flow.

There is no pygame in this file, so the whole simulation can run headless
and be tested with pytest. The pygame front end (game.py) feeds it operator
input and dt each frame, then draws its state with renderer.py.
"""

import random

from config import MAP_WIDTH, MAP_HEIGHT, DRONE_SPEED, DRONE_SENSOR_RADIUS
from mission import Mission
from probability import build_probability_map
from rover import Rover, SUCCESS, STUCK
from target_identifier import place_objects
from world import TerrainMap


class Drone:
    def __init__(self, pos: tuple):
        self.pos = pos
        self.route = None   # Rover flying the current leg, or None while hovering

    @property
    def moving(self) -> bool:
        return self.route is not None


class Simulation:
    def __init__(self, width: int = MAP_WIDTH, height: int = MAP_HEIGHT,
                 start: tuple = (0, 0), speed: float = DRONE_SPEED,
                 seed=None, log=print):
        """
        Args:
            width, height: Map size in tiles.
            start: Drone start tile (x, y).
            speed: Drone speed in tiles per second.
            seed: Optional seed so the same map and objects can be reproduced.
            log: Function used for event messages (print by default).
        """
        self.rng = random.Random(seed)
        self.terrain = TerrainMap(width, height, seed=self.rng.randrange(2**32))
        self.drone = Drone(start)
        self.speed = speed
        self.log = log
        self.targets = []
        self.current_target = None
        self.paused = False   # set by the pause button in game.py

        self.grid = None
        self.mission = None
        self.new_mission()

    # --- Mission setup ---

    def new_mission(self, objects: dict = None):
        """
        Build the nav grid, place objects, and start a fresh search on the current map.

        Args:
            objects: Optional dict mapping (x, y) to object type. Placed randomly if None.
        """
        self.terrain.clear(self.drone.pos)   # drone never starts on a mountain
        self.drone.route = None
        self.targets = None
        self.current_target = None
        self.coverage_done = False

        self.grid = self.terrain.to_nav_grid()
        if objects is None:
            objects = place_objects(self.terrain.terrain, exclude=[self.drone.pos],
                                    seed=self.rng.randrange(2**32))
        probability = build_probability_map(self.terrain.terrain, self.terrain.elevation)
        self.mission = Mission(self.terrain.terrain, objects, probability=probability)
        self.log(f"Objects placed: {objects}")

        self._handle_action(self.mission.look(self.drone.pos))

    def regenerate(self):
        """Generate a new random map and start a new mission on it."""
        self.terrain.randomize()
        self.reset_drone_pos()
        self.new_mission()
        

    # --- Operator input ---


    def clear_targets(self):
        self.targets = []
        self.current_target = None

    def push_target(self,tiles: list[tuple]):
        # print('trying',tiles)
        if self.current_target:
            self.targets.append(self.current_target)
        self.current_target = tiles[0]
        if len(tiles) > 1:
            self.targets += tiles[1:]
        self.send_drone(self.current_target)
        # print(self.targets)


    def send_drone(self, tile: tuple):
        """Operator picked a destination tile."""
        if not self.terrain.in_bounds(tile):
            return
        self.log(f"Destination selected: {tile}")
        self.mission.operator_go(tile)
        if not self._fly_to(tile):
            self._handle_action(self.mission.operator_failed())
        elif not self.drone.moving:   # picked the drone's own tile
            self._handle_action(self.mission.on_arrival(self.drone.pos))


    def _next_target(self)->bool:
        if not self.targets: return False
        self.current_target = self.targets.pop()
        self.send_drone(self.current_target)
        return True
    # --- Per-frame update ---

    def update(self, dt: float):
        """Advance the simulation by dt seconds."""
        route = self.drone.route
        if route is None:
            if not self._next_target():
                self.current_target = None
                self._explore()
            return

        for cell in route.update(dt):
            self.log(f"Entered {cell}, nav cell = {self.grid.grid[cell[1]][cell[0]]}")
            prev, self.drone.pos = self.drone.pos, cell
            self._handle_action(self.mission.on_move(prev, cell))
            if self.drone.route is not route:   # the mission redirected or stopped the drone
                return

        if route.state == SUCCESS:
            self.drone.route = None
            self.log(f"Arrived at {route.goal}. Steps: {len(route.history)}  Replans: {route.replans}")
            self._handle_action(self.mission.on_arrival(self.drone.pos))
        elif route.state == STUCK:
            self.drone.route = None
            self.log(f"Drone got stuck on the way to {route.goal}.")
            self._handle_action(self._route_failed())

    def status(self) -> tuple:
        # Side note: is speed really necessary?
        text, percent = self.mission.status()
        speed = self.speed if self.drone.moving and not self.paused else 0
        return (text, f'Position: {self.drone.pos}', f'% Map searched: {percent}', f'Speed: {speed:g} tiles/s')

    # --- Internal helpers ---

    def _fly_to(self, tile: tuple) -> bool:
        """Plan a route to tile and start flying it. Returns False if tile can't be reached."""
        self.drone.route = None
        if tile == self.drone.pos:
            return True

        rover = Rover(self.grid, self.drone.pos, tile,
                      sensor_radius=DRONE_SENSOR_RADIUS, speed=self.speed)
        if not rover.is_goal_reachable():
            self.log(f"{tile} is unreachable on this map. Try a different destination.")
            return False

        self.drone.route = rover
        return True

    def _explore(self):
        """Idle drone: fly to the nearest tile it has not seen yet."""
        m = self.mission
        if (m.found is not None or self.coverage_done
                or m.operator_target is not None or m.current_poi is not None):
            return

        for tile in m.search_candidates(self.drone.pos)[:10]:
            if self._fly_to(tile):
                self.log(f"Exploring toward {tile}, nav cell = {self.grid.grid[tile[1]][tile[0]]}")
                return
            m.searched.add(tile)   # unreachable, so don't try it again

        if not m.search_candidates(self.drone.pos):
            self.coverage_done = True
            self.log("Search area fully covered.")

    def _route_failed(self):
        if self.mission.operator_target is not None:
            return self.mission.operator_failed()
        return self.mission.poi_unreachable()

    def _handle_action(self, action):
        """Carry out what the mission decided."""
        while action is not None:
            kind = action[0]

            if kind == "found":
                self.drone.route = None
                self.clear_targets()   # stop the search; queued targets are no longer needed
                self.log(f"PERSON FOUND at {action[1]}")
                return

            if kind == "investigate":
                poi = action[1]
                self.log(f"Investigating {poi}")
                if not self._fly_to(poi):
                    action = self.mission.poi_unreachable()
                    continue
                if not self.drone.moving:   # already on the POI
                    action = self.mission.on_arrival(self.drone.pos)
                    continue
                return

            if kind == "cleared":
                self.log(f"{action[1]} checked: {action[2]}")
                action = self.mission.start_next()
                if action is None:
                    self.drone.route = None
                continue

            return

    def reset_drone_pos(self):
        self.drone.pos = (0, 0)
        self.drone.route = None
        self.mission.cancel_operator_command()