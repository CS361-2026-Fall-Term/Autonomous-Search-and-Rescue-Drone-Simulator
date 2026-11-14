"""
Search-and-rescue simulation: terrain, drone movement, and mission flow.

There is no pygame in this file, so the whole simulation can run headless
and be tested with pytest. The pygame front end (game.py) feeds it operator
input and dt each frame, then draws its state with renderer.py.
"""

import math
import random

from config import (MAP_WIDTH, MAP_HEIGHT, DRONE_SPEED, DRONE_SENSOR_RADIUS, TURN_SPEED, REST_TIME,
                    EQUAL_SPEED_ALL_DIRECTIONS)
from mission import Mission
from motion import lerp_point, HEADING_ANGLES, turn_toward, eased_progress
from probability import build_probability_map
from rover import Rover, SUCCESS, STUCK
from target_identifier import place_objects
from world import TerrainMap


class Drone:
    def __init__(self, pos: tuple):
        self.pos = pos
        self.route = None   # Rover flying the current leg, or None while hovering
        self.angle = HEADING_ANGLES["S"]   # drawn facing, in degrees; turns smoothly toward the heading
        # Drawing only: whether the current flight speeds up / slows down.
        self.at_rest = True      # stopped (not just between two chained flights)
        self.idle_time = 0.0     # seconds hovering with no route
        self.ease_in = False     # current flight starts from rest
        self.ease_out = False    # current flight ends at a stop
    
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
        self.start = start
        self.drone = Drone(start)
        self.speed = speed
        self.log = log
        self.targets = []
        self.current_target = None
        self.paused = False   # set by the pause button in game.py
        self.lkp = None
        self.grid = None
        self.mission = None
        self.probability_map = None
    # --- Mission setup ---

    def new_mission(self, objects: dict = None):
        """
        Build the nav grid, place objects, and start a fresh search on the current map.

        Args:
            objects: Optional dict mapping (x, y) to object type. Placed randomly if None.
        """
        self.terrain.clear(self.drone.pos)   # drone never starts on a mountain
        self.drone.route = None
        self.targets = []
        self.current_target = None
        self.coverage_done = False
        self.unreachable = set()   # tiles autonomous search could not reach

        self.grid = self.terrain.to_nav_grid()
        self.probability_map = build_probability_map(self.terrain.terrain, self.terrain.elevation,self.lkp)
        if objects is None:
                objects = place_objects(self.terrain.terrain, exclude=[self.drone.pos],
                                        seed=self.rng.randrange(2**32),probability=self.probability_map)
        self.mission = Mission(self.terrain.terrain, objects, probability=self.probability_map)
        self.log(f"Objects placed: {objects}")

        self.drone.angle = HEADING_ANGLES[self.mission.heading]   # new mission: face the start heading
        self.drone.at_rest = True
        self._handle_action(self.mission.look(self.drone.pos))

    def regenerate(self):
        """Generate a new random map and start a new mission on it."""
        self.terrain.randomize()
        self.drone.pos = self.start
        self.mission = None

    def post_lkp_setup(self, lkp):
        self.lkp = lkp
        self.new_mission()

    # --- Operator input ---
    

    def clear_targets(self):
        self.targets = []
        self.current_target = None

    def push_target(self, tiles: list[tuple]):
        """
        Operator picked one tile or an area. The new tiles are visited first, in
        order, then the interrupted target, then the rest of the backlog.
        """
        tiles = [t for t in tiles if t is not None]
        if not tiles:
            return
        interrupted = [self.current_target] if self.current_target is not None else []
        self.targets = tiles[1:] + interrupted + self.targets
        self.current_target = tiles[0]
        self.send_drone(self.current_target)


    def send_drone(self, tile: tuple):
        """Operator picked a destination tile."""
        if not self.terrain.in_bounds(tile):
            return
        self.log(f"Destination selected: {tile}")
        self.mission.operator_go(tile)
        if not self._fly_to(tile, stops_there=True):
            self.log(f"{tile} is unreachable on this map. Try a different destination.")
            self._handle_action(self.mission.operator_failed())
        elif not self.drone.moving:   # picked the drone's own tile
            self._handle_action(self.mission.on_arrival(self.drone.pos))


    def _next_target(self)->bool:
        if not self.targets:
            return False
        self.current_target = self.targets.pop(0)
        self.send_drone(self.current_target)
        return True
    # --- Per-frame update ---

    def update(self, dt: float):
        """Advance the simulation by dt seconds."""
        self._update_route(dt)
        self._turn(dt)
        self._track_rest(dt)

    def _track_rest(self, dt: float):
        """A drone hovering for REST_TIME counts as stopped, so its next flight eases in."""
        if self.drone.route is None:
            self.drone.idle_time += dt
            if self.drone.idle_time >= REST_TIME:
                self.drone.at_rest = True
        else:
            self.drone.idle_time = 0.0

    def _turn(self, dt: float):
        """Turn the drawn drone toward the mission's heading at TURN_SPEED."""
        target = HEADING_ANGLES[self.mission.heading]
        self.drone.angle = turn_toward(self.drone.angle, target, TURN_SPEED * dt)

    def _update_route(self, dt: float):
        """Move the drone along its route and react to each cell it enters."""
        route = self.drone.route
        if route is None:
            if not self._next_target():
                self.current_target = None
                self._explore()
            return

        for cell in route.update(dt):
            prev, self.drone.pos = self.drone.pos, cell
            self._handle_action(self.mission.on_move(prev, cell))
            if self.drone.route is not route:   # the mission redirected or stopped the drone
                return

        if route.state == SUCCESS:
            self.drone.route = None
            self.drone.at_rest = self.drone.ease_out   # slowed to a stop, or still at cruise speed
            self.log(f"Arrived at {route.goal}. Steps: {len(route.history)}  Replans: {route.replans}")
            self._handle_action(self.mission.on_arrival(self.drone.pos))
        elif route.state == STUCK:
            self.drone.route = None
            self.drone.at_rest = True
            self.log(f"Drone got stuck on the way to {route.goal}.")
            self._handle_action(self._route_failed())

    def drone_visual(self) -> tuple:
        """
        Where to draw the drone this frame, as (from_cell, to_cell, t):
        the drone is drawn t of the way from from_cell to to_cell.
        Scanning still happens only when a cell is entered.
        """
        route = self.drone.route
        if route is None or route.next_cell is None:
            return (self.drone.pos, self.drone.pos, 0.0)
        first_step = not route.history
        last_step = route.next_cell == route.goal
        t = eased_progress(route.step_progress,
                           speeding_up=first_step and self.drone.ease_in,
                           slowing_down=last_step and self.drone.ease_out)
        return (self.drone.pos, route.next_cell, t)

    def drone_draw_pos(self) -> tuple:
        """The drone's drawn position in (fractional) tile coordinates."""
        start, end, t = self.drone_visual()
        return lerp_point(start, end, t)

    def status(self) -> tuple:
        # Side note: is speed really necessary?
        text, percent = self.mission.status()
        speed = self.speed if self.drone.moving and not self.paused else 0
        return (text, f'Position: {self.drone.pos}', f'% Map searched: {percent}', f'Speed: {speed:g} tiles/s')

    # --- Internal helpers ---

    def _fly_to(self, tile: tuple, stops_there: bool = False) -> bool:
        """
        Plan a route to tile and start flying it. Returns False if tile can't be reached.
        stops_there: the drone comes to rest at tile (operator destinations, inspections),
        so it is drawn slowing down; exploration flights chain at full speed.
        """
        self.drone.route = None
        if tile == self.drone.pos:
            return True

        rover = Rover(self.grid, self.drone.pos, tile,
                      sensor_radius=DRONE_SENSOR_RADIUS, speed=self.speed,
                      diagonal_cost=math.sqrt(2) if EQUAL_SPEED_ALL_DIRECTIONS else 1.0)
        if not rover.is_goal_reachable():
            return False

        rover.plan_ahead()   # know the first cell now, so drawing can move toward it
        self.drone.route = rover
        self.drone.ease_in = self.drone.at_rest
        self.drone.ease_out = stops_there
        self.drone.at_rest = False
        return True

    def _explore(self):
        """Idle drone: fly to the nearest tile it has not seen yet."""
        m = self.mission
        if (m.found is not None or self.coverage_done
                or m.operator_target is not None or m.current_poi is not None):
            return

        # Try a few candidates per frame; the rest get their turn next frame.
        candidates = [t for t in m.search_candidates(self.drone.pos) if t not in self.unreachable]
        for tile in candidates[:10]:
            if self._fly_to(tile):
                self.log(f"Exploring toward {tile}")
                return
            self.unreachable.add(tile)   # don't try it again, but don't count it as searched

        if len(candidates) <= 10:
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
                self.drone.at_rest = True
                self.clear_targets()   # stop the search; queued targets are no longer needed
                self.log(f"PERSON FOUND at {action[1]}")
                return

            if kind == "investigate":
                poi = action[1]
                self.log(f"Investigating {poi}")
                if not self._fly_to(poi, stops_there=True):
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
        """Put the drone back on its start tile, drop operator targets, and resume the search."""
        self.drone.pos = self.start
        self.drone.route = None
        self.drone.at_rest = True
        self.clear_targets()
        self.mission.interrupt()
        self._handle_action(self.mission.look(self.drone.pos))
