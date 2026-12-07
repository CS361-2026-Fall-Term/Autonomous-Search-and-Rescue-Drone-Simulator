"""
Search-and-rescue simulation: terrain, drone movement, and mission flow.

There is no pygame in this file, so the whole simulation can run headless
and be tested with pytest. The pygame front end (game.py) feeds it operator
input and dt each frame, then draws its state with renderer.py.
"""

import math
import random
import time

from astar import astar
from battery import Battery, routes_home
from config import (MAP_WIDTH, MAP_HEIGHT, DRONE_SPEED, DRONE_ACCELERATION, DRONE_SENSOR_RADIUS,
                    TURN_SPEED, TURN_SMOOTHING, LOOK_AHEAD, REST_TIME, EQUAL_SPEED_ALL_DIRECTIONS,
                    CRUISE_HEIGHT, ALTITUDE_SMOOTHING, MIN_CLEARANCE, BATTERY_CAPACITY)
from mission import Mission, PERSON_LABELS
from motion import lerp_point, HEADING_ANGLES, ease_angle, look_ahead_angle
from probability import build_probability_map, person_spawn_map, normalize, weather_behavior
from rover import Rover, SUCCESS, STUCK
from target_identifier import (place_objects, BLOCKING_TILES, is_person, heading_toward,
                               PERSON_TYPE_WEIGHTS, object_counts, weather_effects, weather_label)
from world import TerrainMap, MIN_START_AREA_SHARE

# How a mission ended (Simulation.outcome). None while the mission is still running.
OUTCOME_FOUND = "found"                         # person identified
OUTCOME_LOW_BATTERY = "low_battery"             # flew home and landed before the battery ran out
OUTCOME_BATTERY_DEPLETED = "battery_depleted"   # battery ran out in the air
OUTCOME_ABORTED = "aborted"                     # operator ended the mission early
BATTERY_OUTCOMES = (OUTCOME_LOW_BATTERY, OUTCOME_BATTERY_DEPLETED)


def box_tiles(corner_a: tuple, corner_b: tuple, start_near: tuple = None) -> list:
    """
    Tiles of the box between two corners, in back-and-forth lanes along its longer
    side (like mowing a lawn), so the drone sweeps instead of jumping around.
    If start_near is given, the sweep starts from the corner closest to it.
    """
    x0, x1 = sorted((corner_a[0], corner_b[0]))
    y0, y1 = sorted((corner_a[1], corner_b[1]))
    xs = list(range(x0, x1 + 1))
    ys = list(range(y0, y1 + 1))
    if start_near is not None:
        if abs(start_near[0] - x1) < abs(start_near[0] - x0):
            xs.reverse()
        if abs(start_near[1] - y1) < abs(start_near[1] - y0):
            ys.reverse()

    tiles = []
    if x1 - x0 >= y1 - y0:          # wider than tall: horizontal lanes
        for i, y in enumerate(ys):
            lane = xs if i % 2 == 0 else xs[::-1]
            tiles += [(x, y) for x in lane]
    else:                           # taller than wide: vertical lanes
        for i, x in enumerate(xs):
            lane = ys if i % 2 == 0 else ys[::-1]
            tiles += [(x, y) for y in lane]
    return tiles


START_CLEAR_RADIUS = 5   # tiles around the launch point kept free of objects, so nothing is found at once
NOTICE_SECONDS = 3.0     # how long a message to the operator stays on screen

class Drone:
    def __init__(self, pos: tuple):
        self.pos = pos
        self.route = None   # Rover flying the current leg, or None while hovering
        self.angle = HEADING_ANGLES["S"]   # drawn facing, in degrees; turns smoothly toward the heading
        self.speed = 0.0         # tiles per second right now (speeds up and brakes smoothly)
        self.idle_time = 0.0     # seconds hovering with no route
        self.altitude = 0.0      # metres above lake level
        self.ground = 0.0        # metres above lake level of the ground below
    
    @property
    def moving(self) -> bool:
        return self.route is not None

    @property
    def height_above_ground(self) -> float:
        return self.altitude - self.ground


class Simulation:
    def __init__(self, width: int = MAP_WIDTH, height: int = MAP_HEIGHT,
                 start: tuple = (0, 0), speed: float = DRONE_SPEED,
                 seed=None, log=print, acceleration: float = DRONE_ACCELERATION,
                 battery_capacity: float = BATTERY_CAPACITY, landscape: dict = None):
        """
        Args:
            width, height: Map size in tiles.
            start: Drone start tile (x, y).
            speed: Drone cruising speed in tiles per second.
            acceleration: Tiles per second per second for speeding up and braking
                (None: full speed instantly).
            battery_capacity: Seconds the drone can hover on a full charge.
            seed: Optional seed so the same map and objects can be reproduced.
            log: Function used for event messages (print by default).
            landscape: Optional setup-screen choices for the map, e.g.
                {"cover": "PLAINS", "fields": False, "trails": True} (see world.TerrainMap).
        """
        self.rng = random.Random(seed)
        self.landscape = dict(landscape or {})
        self.weather = "CLEAR"       # CLEAR, RAIN, FOG or NIGHT: chosen on the setup screen, W changes it
        self.terrain = TerrainMap(width, height, seed=self.rng.randrange(2**32), **self.landscape)
        self.start = start
        self.terrain.open_start(start)   # now, so the map doesn't change (and redraw) after the LKP click
        self.drone = Drone(start)
        self.speed = speed
        self.acceleration = acceleration
        self.log = log
        self.targets = []
        self.current_target = None
        self.area_tiles = set()   # tiles queued from search boxes (skipped once the camera covers them)
        self.paused = False   # set by the pause button in game.py
        self.lkp = None
        self.person_type = "TOURIST"
        self.setup_person_type = self.person_type
        self.elapsed_minutes = 60
        self.setup_elapsed_hours = 1.0
        self.grid = None
        self.mission = None
        self.probability_map = None
        self.battery_capacity = battery_capacity
        self.battery = Battery(battery_capacity)
        self.home_routes = {}        # tile -> (distance home in tiles, metres climbed on the way)
        self.returning_home = False  # low battery: flying back to the start tile
        self.landed = False          # person found, then the drone flew home and landed
        self.outcome = None          # how the mission ended (OUTCOME_*), None while running
        self.elapsed = 0.0           # seconds of mission time (stops when paused or once the mission ends)
        self.look_at = None          # mountain tile to turn and look at once the drone arrives beside it
        self.mission_summary = None  # frozen snapshot shown by the sidebar after mission end
        self.traveled_path = []      # every tile the drone entered during the mission
        self.notice = None           # short message for the operator, shown over the map
        self.notice_until = 0.0      # time.monotonic() when the notice goes away
        self._reachable = None       # (map key, tiles the drone can fly to): see _reachable_tiles
    # --- Mission setup ---

    def new_mission(self, objects: dict = None):
        """
        Build the nav grid, place objects, and start a fresh search on the current map.

        Args:
            objects: Optional dict mapping (x, y) to object type. Placed randomly if None.
        """
        self.terrain.open_start(self.drone.pos)   # never start on a mountain or walled in
        self.drone.route = None
        self.targets = []
        self.current_target = None
        self.area_tiles = set()
        self.coverage_done = False
        self.unreachable = set()   # tiles autonomous search could not reach
        self.look_at = None

        self.grid = self.terrain.to_nav_grid()
        self.battery = Battery(self.battery_capacity)   # every mission starts fully charged
        self.returning_home = False
        self.landed = False
        self.outcome = None
        self.elapsed = 0.0
        self.mission_summary = None
        self.traveled_path = [self.drone.pos]
        self.home_routes = routes_home(
            self.grid, self.start, math.sqrt(2) if EQUAL_SPEED_ALL_DIRECTIONS else 1.0,
            altitude=self.terrain.flight_altitude)
        terrain = self.terrain
        # Only where the drone can fly to, or the person could never be found. The drone can
        # fly over ordinary mountain tiles, so only the peaks (and anything cut off by them) are left out.
        visible = terrain.reachable_from(self.drone.pos)
        if objects is None:
            # Pick who is missing first: their profile decides where they are likely to be,
            # and the operator (and so the drone) knows it, like a real lost-person profile.
            kind = self.person_type if self.person_type in PERSON_TYPE_WEIGHTS else self.rng.choice(sorted(PERSON_TYPE_WEIGHTS))
            # The weather when the mission starts decides where they went (sheltering in rain, and so on).
            spawn = person_spawn_map(terrain.terrain, terrain.elevation, self.lkp, kind, self.setup_elapsed_hours,
                                     weather=self.weather)
            counts = {kind: 1, **{t: n for t, n in object_counts(terrain.width, terrain.height).items()
                                  if not is_person(t)}}
            cut_off = [(x, y) for y in range(terrain.height) for x in range(terrain.width)
                       if (x, y) not in visible]
            near_start = [(x, y) for y in range(terrain.height) for x in range(terrain.width)
                          if max(abs(x - self.drone.pos[0]), abs(y - self.drone.pos[1])) <= START_CLEAR_RADIUS]
            if len(visible) - len(set(near_start) & visible) < 4 * sum(counts.values()):
                near_start = [self.drone.pos]   # tiny map: only keep the launch tile itself free
            objects = place_objects(terrain.terrain, counts, exclude=near_start + cut_off,
                                    seed=self.rng.randrange(2**32), people_on_mountains=True,
                                    spawn_map=lambda _: spawn)
        else:
            kind = next((t for t in objects.values() if t in PERSON_TYPE_WEIGHTS), None)
            spawn = (person_spawn_map(terrain.terrain, terrain.elevation, self.lkp, kind, self.setup_elapsed_hours,
                                      weather=self.weather)
                     if kind else None)
        # The map the drone searches by and the operator sees: this kind of person's own
        # map when known, else the general one.
        if spawn is not None:
            self.probability_map = normalize([[w if (x, y) in visible else 0.0
                                               for x, w in enumerate(row)]
                                              for y, row in enumerate(spawn)])
        else:
            self.probability_map = build_probability_map(terrain.terrain, terrain.elevation, self.lkp,
                                                         weather=self.weather)
        self.mission = Mission(self.terrain.terrain, objects, probability=self.probability_map,
                               weather=self.weather)
        self.log(f"Weather: {self._weather_note()}")
        behavior = weather_behavior(self.weather)["note"]
        if behavior:
            self.log(f"Weather: {behavior[0].upper()}{behavior[1:]}, so the search looks there first.")

        self.drone.angle = HEADING_ANGLES[self.mission.heading]   # new mission: face the start heading
        self.drone.speed = 0.0
        self._update_altitude(None)
        self._handle_action(self.mission.look(self.drone.pos))

    def mountain_edge(self, reachable: set) -> set:
        """Mountain tiles right next to tiles the drone can fly to."""
        edge = set()
        for x, y in reachable:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    n = (x + dx, y + dy)
                    if (self.terrain.in_bounds(n)
                            and self.terrain.terrain[n[1]][n[0]] in BLOCKING_TILES):
                        edge.add(n)
        return edge

    def _lookout_for(self, poi: tuple):
        """
        Tile to fly to for a close look at poi: poi itself, or, if it is on a
        mountain the drone can't fly over, the reachable tile next to it nearest
        the drone. None if there is no such tile.
        """
        x, y = poi
        if self.terrain.terrain[y][x] not in BLOCKING_TILES:
            return poi
        around = [(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                  if (dx or dy) and (x + dx, y + dy) in self.home_routes]
        if not around:
            return None
        here = self.drone.pos
        return min(around, key=lambda t: max(abs(t[0] - here[0]), abs(t[1] - here[1])))

    def regenerate(self):
        """Generate a new random map and start a new mission on it."""
        self.terrain.randomize()
        self.terrain.open_start(self.start)
        self.drone.pos = self.start
        self.drone.route = None
        self.drone.speed = 0.0
        self.targets = []
        self.current_target = None
        self.area_tiles = set()
        self.lkp = None
        self.person_type = "TOURIST"
        self.setup_person_type = self.person_type
        self.elapsed_minutes = 60
        self.setup_elapsed_hours = 1.0
        self.probability_map = None
        self.mission = None
        self.mission_summary = None
        self.outcome = None
        self.returning_home = False
        self.landed = False
        self.elapsed = 0.0
        self.traveled_path = []

    def post_lkp_setup(self, lkp, person_type=None, elapsed_minutes=None, elapsed_hours=None):
        self.lkp = lkp
        if person_type in PERSON_TYPE_WEIGHTS:
            self.person_type = person_type
            self.setup_person_type = person_type
        if elapsed_hours is not None:
            self.elapsed_minutes = max(0, round(float(elapsed_hours) * 60))
            self.setup_elapsed_hours = max(0.0, float(elapsed_hours))
        elif elapsed_minutes is not None:
            self.elapsed_minutes = max(0, int(elapsed_minutes))
            self.setup_elapsed_hours = self.elapsed_minutes / 60.0
        # The drone launches from the last known position (or the nearest tile it can start on),
        # and that's also "home" for the battery.
        self.start = self._start_tile_near(lkp)
        self.drone.pos = self.start
        self.drone.route = None
        self.drone.speed = 0.0
        self.new_mission()

    def _start_tile_near(self, tile: tuple) -> tuple:
        """
        tile itself, or if the drone can't start there (a mountain peak, or a pocket cut
        off by peaks), the nearest tile in the main open area.
        """
        terrain = self.terrain
        open_tiles = [(x, y) for y in range(terrain.height) for x in range(terrain.width)
                      if terrain.terrain[y][x] not in BLOCKING_TILES]
        enough = MIN_START_AREA_SHARE * len(open_tiles)
        by_distance = sorted(open_tiles, key=lambda t: (t[0] - tile[0]) ** 2 + (t[1] - tile[1]) ** 2)
        checked = set()
        for candidate in by_distance:
            if candidate in checked:
                continue
            area = terrain.reachable_from(candidate)
            if len(area) >= enough:
                return candidate
            checked |= area          # the whole pocket is too small: skip the rest of it
        return tile

    # --- Operator input ---
    

    def clear_targets(self):
        self.targets = []
        self.current_target = None
        self.area_tiles = set()

    def search_box(self, corner_a: tuple, corner_b: tuple):
        """
        Operator dragged a search box. Queue its tiles in back-and-forth lanes,
        starting from the corner nearest the drone. Tiles the drone's camera has
        already covered are skipped, now and while the box is being searched.
        """
        if self.mission is None or not self._accepting_orders():
            return
        tiles = box_tiles(corner_a, corner_b, self.drone.pos)
        self.area_tiles.update(tiles)
        tiles = [t for t in tiles if t not in self.mission.searched]
        if not tiles:
            self.log("Search box already covered.")
            return
        self.push_target(tiles)

    def _drop_covered_area_targets(self):
        """Remove queued search-box tiles the camera has already covered."""
        self.targets = [t for t in self.targets
                        if t not in self.area_tiles or t not in self.mission.searched]

    def _skip_covered_target(self) -> bool:
        """
        The drone is flying to a search-box tile its camera just covered:
        move on to the next box tile instead of finishing the trip.
        Returns True if the drone was redirected.
        """
        target = self.current_target
        if (target is None or target not in self.area_tiles
                or target not in self.mission.searched
                or self.mission.operator_target != target):
            return False
        self.drone.route = None
        self.mission.operator_target = None
        self._next_target()   # next box tile, or finish the box and resume investigations
        return True


    def push_target(self, tiles: list[tuple]):
        """
        Operator picked one tile or an area. The new tiles are visited first, in
        order, then the interrupted target, then the rest of the backlog.
        """
        tiles = [t for t in tiles if t is not None]
        if not tiles or self.mission is None or not self._accepting_orders():
            return
        if len(tiles) == 1:                  # one clicked tile: a peak becomes the nearest tile it can reach
            tiles = [self._reachable_destination(tiles[0])]
            if tiles[0] is None:
                return
        if tiles == [self.current_target]:   # clicked the tile it's already flying to: nothing new
            return
        interrupted = ([self.current_target]
                       if self.current_target is not None and self.current_target not in tiles else [])
        # Each tile is queued once: clicking a queued tile again moves it up instead of adding a copy.
        new = set(tiles) | set(interrupted)
        earlier = [t for t in self.targets if t not in new]
        self.targets = tiles[1:] + interrupted + earlier
        self.current_target = tiles[0]
        self.send_drone(self.current_target)

    def set_weather(self, weather: str):
        """Change the weather (also during a mission: the drone sees as well as the weather lets it)."""
        changed = weather != self.weather
        self.weather = weather
        if self.mission is not None and hasattr(self.mission, "set_weather"):
            self.mission.set_weather(weather)
            if changed and self.outcome is None:
                self.log(f"Weather changed to {self._weather_note()}")

    def _weather_note(self) -> str:
        """The weather and what it does to the search, for the log."""
        depth, clarity = weather_effects(self.weather)
        return f"{weather_label(self.weather)} (the camera sees {depth} tiles, at {clarity:.0%} visibility)"

    def _reachable_tiles(self) -> set:
        """Tiles the drone can fly to from where it is (worked out again only when the map changes)."""
        key = (self.terrain.version, id(self.terrain.terrain))
        if self._reachable is None or self._reachable[0] != key or self.drone.pos not in self._reachable[1]:
            self._reachable = (key, self.terrain.reachable_from(self.drone.pos))
        return self._reachable[1]

    def _reachable_destination(self, tile: tuple):
        """
        tile if the drone can fly there. If not (a peak too high to fly over, or ground walled
        in by peaks), the nearest tile it can reach instead, and a notice for the operator.
        None if tile is off the map.
        """
        if not self.terrain.in_bounds(tile):
            return None
        reachable = self._reachable_tiles()
        if tile in reachable:
            return tile
        here = self.drone.pos
        nearest = min(reachable, key=lambda t: ((t[0] - tile[0]) ** 2 + (t[1] - tile[1]) ** 2,
                                                (t[0] - here[0]) ** 2 + (t[1] - here[1]) ** 2))
        if self.terrain.terrain[tile[1]][tile[0]] in BLOCKING_TILES:
            reason = "Drone can't fly over that peak (too high)."
        else:
            reason = "Drone can't reach that area (walled in by peaks)."
        self.show_notice(f"{reason} Rerouting to the nearest spot {nearest}.")
        self.log(f"{tile} can't be reached. Rerouting to the nearest reachable tile {nearest}.")
        return nearest

    def show_notice(self, text: str):
        """Put a short message for the operator over the map for NOTICE_SECONDS."""
        self.notice = text
        self.notice_until = time.monotonic() + NOTICE_SECONDS

    def current_notice(self):
        """(text, seconds left) of the message to show now, or None."""
        left = self.notice_until - time.monotonic()
        return (self.notice, left) if self.notice and left > 0 else None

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
        """
        Fly to the next queued operator target. Search-box tiles that can't be
        reached are skipped without interrupting the box. When the last box tile
        is done, paused investigations resume (those inside the box first).
        """
        self._drop_covered_area_targets()
        box_active = bool(self.area_tiles)
        while self.targets:
            tile = self.targets.pop(0)
            self.current_target = tile
            if tile not in self.area_tiles:
                self.send_drone(tile)
                return True
            if self._send_area_target(tile):
                return True
        self.current_target = None
        if box_active:
            self._finish_box()
        return False

    def _send_area_target(self, tile: tuple) -> bool:
        """
        Fly to a search-box tile. Unlike send_drone, failing here doesn't resume
        investigations, so the drone stays on the box. Returns True if flying.
        """
        if not self.terrain.in_bounds(tile):
            return False
        self.mission.operator_go(tile)
        if self._fly_to(tile) and self.drone.moving:
            return True
        self.mission.operator_target = None   # unreachable, or already there: next tile
        return False

    def _finish_box(self):
        """The search box is done: resume paused investigations, inside the box first."""
        box = self.area_tiles
        self.area_tiles = set()
        self.mission.queue.sort(key=lambda poi: poi not in box)
        self.log("Search box finished.")
        self._handle_action(self.mission.start_next())

    def _continue_operator_queue(self) -> bool:
        """
        The drone reached an operator target. If more operator targets are queued
        (e.g. the rest of a search box), go straight to the next one instead of
        resuming investigations. Returns True if it handled the arrival.
        """
        if self.mission.operator_target != self.drone.pos or not self.targets:
            return False
        self.mission.operator_target = None
        if not self._next_target():
            self._handle_action(self.mission.start_next())
        return True

    def update(self, dt: float):
        """Advance the simulation by dt seconds."""
        if self.mission is None:   # still waiting for the last known position
            return
        if self.mission_summary is not None:
            return
        if self.outcome in BATTERY_OUTCOMES or self.landed:   # landed or went down: nothing moves
            return
        if self.outcome is None and dt > 0:   # the clock stops once the person is found
            self.elapsed += dt
        altitude_before = self.drone.altitude
        self._update_route(dt)
        self._turn(dt)
        self._track_rest(dt)
        self._update_altitude(dt)
        self._update_battery(dt, self.drone.altitude - altitude_before)

    # --- Battery ---

    @property
    def mission_over(self) -> bool:
        return self.outcome is not None

    def tiles_home(self) -> float:
        """Flying distance in tiles from the drone's tile back to the start tile."""
        return self.home_routes.get(self.drone.pos, (0.0, 0.0))[0]

    def climb_home(self) -> float:
        """Metres the drone has to climb on its way back to the start tile."""
        return self.home_routes.get(self.drone.pos, (0.0, 0.0))[1]

    def _update_battery(self, dt: float, climb: float):
        """Drain the battery, and fly home once the charge left is only just enough."""
        if self.outcome in BATTERY_OUTCOMES or self.landed or dt <= 0:
            return   # on the ground: nothing to drain (it keeps draining after the person is found)
        self.battery.drain(dt, self.drone.speed / self.speed, climb)
        if self.battery.empty:
            self.end_mission(OUTCOME_BATTERY_DEPLETED,
                             f"Battery empty: the drone went down at {self.drone.pos}.")
        elif not self.returning_home and self.battery.must_return(
                self.tiles_home(), self.climb_home(), self.speed):
            self._return_home()

    def _return_home(self):
        """Low battery: drop the search and fly straight back to the start tile."""
        self.returning_home = True
        self.log(f"Low battery ({self.battery.percent:.0f}%): returning home.")
        self.clear_targets()
        if self.outcome is None:   # still searching: stop the search on the way home
            self.mission.interrupt()
            self.mission.operator_go(self.start)   # the mission queues new unknowns instead of chasing them
        if self.drone.pos == self.start:
            self._land_home()
        elif not self._fly_to(self.start, stops_there=True):
            self.log("Can't find a way home.")

    def end_mission(self, outcome: str, message: str):
        """
        The mission is over: record how it ended (an OUTCOME_* value) and stop the drone.
        Other end conditions (e.g. a time limit) can call this with their own outcome.
        """
        self.outcome = outcome
        self.returning_home = False
        self.drone.route = None
        self.drone.speed = 0.0
        self.clear_targets()
        self._capture_mission_summary()
        self.log(message)

    def _capture_mission_summary(self):
        """Freeze mission statistics at the moment the mission result is known."""
        if self.mission_summary is not None:
            return
        battery_consumed = 100.0 - self.battery.percent
        percent_scanned = getattr(self.mission, "percent_searched", 0.0)
        success = self.outcome == OUTCOME_FOUND
        found_at = next((pos for pos, kind in self.mission.objects.items() if is_person(kind)), None)
        if self.outcome in BATTERY_OUTCOMES:
            reason = "battery died"
        elif self.outcome == OUTCOME_ABORTED:
            reason = "mission aborted"
        else:
            reason = None
        self.mission_summary = {
            "person_type": self.person_label() or PERSON_LABELS.get(self.person_type, "Person"),
            "weather": weather_label(self.weather),
            "found_at": found_at if success else None,   # the person's tile, only when they were found
            "battery_consumed": round(max(0.0, battery_consumed), 1),
            "time_elapsed": self.elapsed,
            "tiles_checked": len(self.mission.searched),
            "percent_tiles_scanned": round(max(0.0, percent_scanned), 1),
            "result": "MISSION SUCCESS" if success else "MISSION FAILURE",
            "reason": reason,
            "traveled_path": list(self.traveled_path),
        }

    def _land_home(self):
        """Back at the start tile on a low battery: land."""
        if self.outcome == OUTCOME_FOUND:   # person already found: just park the drone, it's still a success
            self.returning_home = False
            self.landed = True
            self.drone.route = None
            self.drone.speed = 0.0
            self.log("Landed at home after finding the person.")
        else:
            self.end_mission(OUTCOME_LOW_BATTERY, "Landed at home with a low battery.")

    def _accepting_orders(self) -> bool:
        if (self.mission_summary is not None or self.returning_home or self.landed
                or self.outcome in BATTERY_OUTCOMES):
            self.log("Not accepting new targets: the drone is returning home or has landed.")
            return False
        return True

    def _track_rest(self, dt: float):
        """A drone hovering for REST_TIME has stopped, so its next flight starts from 0."""
        if self.drone.route is None:
            self.drone.idle_time += dt
            if self.drone.idle_time >= REST_TIME:
                self.drone.speed = 0.0
        else:
            self.drone.idle_time = 0.0
            self.drone.speed = self.drone.route.velocity

    def _update_altitude(self, dt):
        """
        Fly CRUISE_HEIGHT above the highest ground or treetops nearby (so the drone
        climbs before ridges and tall stands, not into them), but never above
        DRONE_MAX_ALTITUDE (taller mountains are flown around, see world.flight_altitude).
        Eases to each new height over about ALTITUDE_SMOOTHING seconds, and never gets
        closer than MIN_CLEARANCE to the ground or trees below. dt=None jumps straight there.
        """
        drone = self.drone
        pos = self.drone_draw_pos()
        drone.ground = self.terrain.ground_altitude(pos)
        target = self.terrain.flight_altitude(pos)
        if dt is None:
            drone.altitude = target
        else:
            drone.altitude += (target - drone.altitude) * (1 - math.exp(-dt / ALTITUDE_SMOOTHING))
        drone.altitude = max(drone.altitude, self.terrain.obstacle_altitude(pos) + MIN_CLEARANCE)

    def _turn(self, dt: float):
        """
        Turn the drawn drone (and its view cone) toward where it is about to fly:
        LOOK_AHEAD tiles along its route, so it turns into corners as they come.
        Hovering, it faces the mission's heading, so the drawn cone matches the scan.
        Drawing only: scanning still uses the mission's heading.
        """
        self.drone.angle = ease_angle(self.drone.angle, self._view_target(), dt,
                                      TURN_SMOOTHING, TURN_SPEED)

    def _view_target(self) -> float:
        """Angle the drone should face this frame."""
        route = self.drone.route
        if route is not None and route.next_cell is not None:
            points = [self.drone_draw_pos()] + list(route.path[1:5])
            angle = look_ahead_angle(points, LOOK_AHEAD)
            if angle is not None:
                return angle
        return HEADING_ANGLES[self.mission.heading]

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
            self.traveled_path.append(cell)
            self._handle_action(self.mission.on_move(prev, cell))
            if self.drone.route is not route:   # the mission redirected or stopped the drone
                return
            if self._skip_covered_target():     # camera already covered this box tile
                return

        if route.state == SUCCESS:
            self.drone.route = None
            # Braked to a stop, or still at speed for the next leg (exploring).
            self.drone.speed = 0.0 if route.brake_at_goal else route.velocity
            self.log(f"Arrived at {route.goal}. Steps: {len(route.history)}  Replans: {route.replans}")
            if self.returning_home and self.drone.pos == self.start:
                self._land_home()
            elif self.look_at is not None:
                self._look_at_mountain()
            elif not self._continue_operator_queue():
                self._handle_action(self.mission.on_arrival(self.drone.pos))
        elif route.state == STUCK:
            self.drone.route = None
            self.drone.speed = 0.0
            self.log(f"Drone got stuck on the way to {route.goal}.")
            if self.returning_home:
                self._fly_to(self.start, stops_there=True)   # keep trying to get home
            else:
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
        # The route's speed changes smoothly, so its progress needs no extra easing.
        return (self.drone.pos, route.next_cell, route.step_progress)

    def drone_draw_pos(self) -> tuple:
        """The drone's drawn position in (fractional) tile coordinates."""
        start, end, t = self.drone_visual()
        return lerp_point(start, end, t)

    def status(self) -> tuple:
        text, percent = self.mission.status()
        if self.outcome == OUTCOME_LOW_BATTERY:
            text = "Landed: low battery"
        elif self.outcome == OUTCOME_BATTERY_DEPLETED:
            text = "Battery empty: drone lost"
        elif self.returning_home and self.outcome is None:
            text = "Returning home"   # the battery row shows why (once found, the headline keeps saying so)
        speed = 0.0 if self.paused else self.drone.speed
        return (text, f'Position: {self.drone.pos}', f'Map searched: {percent}%',
                f'Speed: {speed:.1f} tiles/s', f'Altitude: {self.drone.altitude:.0f} m',
                f'Battery: {self.battery.percent:.0f}%{self._battery_note()}')

    @property
    def hours_since_seen(self) -> float:
        """Time since the person was last seen: the time entered at setup plus mission time."""
        return self.setup_elapsed_hours + self.elapsed / 3600

    @property
    def elapsed_hours(self) -> float:
        """Mission time so far, in hours (real time: 3600 seconds is one hour)."""
        return self.elapsed / 3600

    @property
    def elapsed_time(self) -> float:
        """Backward-compatible alias for mission elapsed seconds."""
        return self.elapsed

    @elapsed_time.setter
    def elapsed_time(self, seconds: float):
        self.elapsed = seconds

    def person_label(self):
        """What kind of person the mission is searching for, e.g. "Hiker", or None."""
        if self.mission is None:
            return None
        for kind in self.mission.objects.values():
            if is_person(kind):
                return PERSON_LABELS.get(kind, "Person")
        return None

    def _battery_note(self) -> str:
        """What the battery row says after the percentage."""
        if self.outcome == OUTCOME_LOW_BATTERY:
            return " · landed"
        if self.outcome == OUTCOME_BATTERY_DEPLETED:
            return " · empty"
        if self.landed:
            return " · landed"
        if self.returning_home:
            return " · returning home"
        minutes = int(self.battery.seconds_left() // 60)   # round down: never promise more than is left
        if minutes >= 1:
            return f" · {minutes} min remaining"
        return " · under 1 min remaining"

    # --- Internal helpers ---

    def _fly_to(self, tile: tuple, stops_there: bool = False) -> bool:
        """
        Plan a route to tile and start flying it. Returns False if tile can't be reached.
        stops_there: the drone brakes to a stop at tile (operator destinations, inspections);
        exploration flights keep their speed into the next leg.
        """
        old = self.drone.route
        self.drone.route = None
        self.look_at = None   # a new flight cancels any pending look at a mountain tile
        if tile == self.drone.pos:
            if old is not None and old.next_cell is not None and old.step_progress > 0:
                self._turn_back(old, tile)   # partway out of this tile: fly back into it
            return True

        rover = Rover(self.grid, self.drone.pos, tile,
                      sensor_radius=DRONE_SENSOR_RADIUS, speed=self.speed,
                      diagonal_cost=math.sqrt(2) if EQUAL_SPEED_ALL_DIRECTIONS else 1.0,
                      acceleration=self.acceleration, start_speed=self.drone.speed,
                      brake_at_goal=stops_there)
        if not rover.is_goal_reachable():
            return False

        rover.plan_ahead()   # know the first cell now, so drawing can move toward it
        self._finish_current_step(old, rover, tile)
        self.drone.route = rover
        return True

    def _turn_back(self, old, tile):
        """
        The new destination is the tile the drone is partway out of. Turn around on
        the spot and fly back into it, from where it is drawn now (no snap back).
        """
        step_to, cost, done = old.next_cell, old._step_cost(), old._step_timer
        self.drone.pos = step_to          # fly the step in reverse: from step_to back to tile
        rover = Rover(self.grid, step_to, tile,
                      sensor_radius=DRONE_SENSOR_RADIUS, speed=self.speed,
                      diagonal_cost=math.sqrt(2) if EQUAL_SPEED_ALL_DIRECTIONS else 1.0,
                      acceleration=self.acceleration, start_speed=0.0, brake_at_goal=True)
        rover.plan_ahead()
        rover._step_timer = max(0.0, cost - done)
        self.drone.route = rover

    def _finish_current_step(self, old, rover, tile):
        """
        A new route was planned while the drone was partway into a step. Keep that
        step (and how far along it the drone is) instead of starting again from the
        cell it is leaving: otherwise every replan snaps the drone back, and clicking
        quickly keeps it stuck in place. If the new route goes another way, the drone
        finishes the step first, then turns.
        """
        if old is None or old.next_cell is None or old.step_progress <= 0 or not rover.path:
            return
        step_to = old.next_cell
        if len(rover.path) < 2 or rover.path[1] != step_to:
            onward, _ = astar(self.grid, step_to, tile)
            if onward is None:
                return
            rover.path = [self.drone.pos] + onward
            rover.current_target = tile
        rover._step_timer = old._step_timer

    def _explore(self):
        """Idle drone: fly to the nearest tile it has not seen yet."""
        m = self.mission
        if (m.found is not None or self.coverage_done or self.returning_home
                or m.operator_target is not None or m.current_poi is not None):
            return

        # Try a few candidates per frame; the rest get their turn next frame.
        candidates = [t for t in m.search_candidates(self.drone.pos) if t not in self.unreachable]
        for tile in candidates[:10]:
            if self.terrain.terrain[tile[1]][tile[0]] in BLOCKING_TILES:
                pass   # a mountain peak: no-fly and no-person zone, nothing to search there
            elif self._fly_to(tile):
                self.log(f"Exploring toward {tile}")
                return
            self.unreachable.add(tile)   # don't try it again, but don't count it as searched

        if len(candidates) <= 10:
            self.coverage_done = True
            self.log("Search area fully covered.")

    def _look_at_mountain(self):
        """Arrived beside a mountain tile: turn to face it and scan."""
        tile, self.look_at = self.look_at, None
        self.mission.heading = heading_toward(self.drone.pos, tile)
        self.mission.last_step = None
        self._handle_action(self.mission.look(self.drone.pos))
        if tile not in self.mission.searched:   # still hidden (e.g. behind another mountain): skip it
            self.unreachable.add(tile)

    def _route_failed(self):
        if self.current_target in self.area_tiles and self.mission.operator_target == self.current_target:
            self.mission.operator_target = None   # skip this box tile and keep searching the box
            self._next_target()
            return None
        if self.mission.operator_target is not None:
            return self.mission.operator_failed()
        return self.mission.poi_unreachable()

    def _handle_action(self, action):
        """Carry out what the mission decided."""
        while action is not None:
            kind = action[0]

            if kind == "found":
                self.drone.route = None
                self.drone.speed = 0.0
                self.clear_targets()   # stop the search; queued targets are no longer needed
                if self.outcome is None:
                    self.outcome = OUTCOME_FOUND
                    self._capture_mission_summary()
                self.returning_home = False
                self.log(f"PERSON FOUND ({self.mission.objects.get(action[1])}) at {action[1]}")
                return

            if kind == "investigate":
                poi = action[1]
                self.log(f"Investigating {poi}")
                lookout = self._lookout_for(poi)
                self.mission.inspect_from = lookout
                if lookout is None or not self._fly_to(lookout, stops_there=True):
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
        if (self.mission is None or self.mission_summary is not None
                or self.outcome in BATTERY_OUTCOMES or self.landed):
            return
        self.drone.pos = self.start
        self.drone.route = None
        self.drone.speed = 0.0
        self._update_altitude(None)
        if self.returning_home:   # already heading home: this just gets it there
            self._land_home()
            return
        self.clear_targets()
        self.mission.interrupt()
        self._handle_action(self.mission.look(self.drone.pos))
