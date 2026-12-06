"""
Search mission logic: decides what the drone does after each move.

There is no pygame in this file, so all of it can be tested with pytest.
The simulation (simulation.py) calls these methods and carries out the actions.

Actions returned by the methods:
    ("found", pos)            person identified at pos; stop the search
    ("investigate", pos)      fly to pos for a close look
    ("cleared", pos, type)    pos was checked and is not the person
    None                      nothing to do
"""

from target_identifier import (
    scan,
    get_pois,
    find_person,
    smoothed_heading,
    inspect,
    get_fov_cells,
    get_grid_size,
    get_visibility,
    DETECT_THRESHOLD,
    is_person,
    weather_effects,
)
from probability import tile_score

# How each kind of person is named on screen.
PERSON_LABELS = {"CLIMBER": "Mountain climber", "HIKER": "Hiker",
                 "SWIMMER": "Swimmer", "TOURIST": "Tourist", "PERSON": "Person"}


class Mission:
    def __init__(self, grid, objects: dict, heading: str = "S", probability: list = None,
                 weather: str = "CLEAR"):
        """
        Args:
            grid: Rows of tile codes or Tile objects, indexed grid[y][x].
            objects: Dict mapping (x, y) to object type (the ground truth).
            heading: Starting heading of the drone.
            probability: Optional probability[y][x] of the person being on each tile.
                If None, the drone explores the nearest unseen tile first.
            weather: CLEAR, RAIN, FOG or NIGHT: how far and how well the drone can see.
        """
        self.grid = grid
        self.objects = objects
        self.heading = heading
        self.probability = probability

        self.found = None            # (x, y) of the person once identified
        self.queue = []              # POIs waiting to be investigated
        self.current_poi = None      # POI the drone is flying to
        self.investigated = set()    # POIs already checked or unreachable
        self.operator_target = None  # tile the operator sent the drone to
        self.inspect_from = None     # tile next to current_poi to look from, when the POI is on a mountain

        self.known = {}              # (x, y) -> best reported type so far
        self.last_fov = []           # cells in the most recent scan
        self.last_detections = []
        self.searched = set()        # tiles the drone has had in view
        self.last_step = None        # (dx, dy) of the previous move, for smooth turning

        self.set_weather(weather)

        self.total_grid_size = len(self.grid) * len(self.grid[0])
        self.percent_searched = 0.0

    def set_weather(self, weather: str):
        """How far the camera cone reaches and how much the drone can make out (target_identifier.WEATHER_EFFECTS)."""
        self.weather = weather
        self.view_depth, self.clarity = weather_effects(weather)

    # --- Called by the game ---

    def look(self, pos: tuple):
        """Scan from pos with the current heading. Use at mission start."""
        # The cone always follows the drone, even after the person is found.
        self.last_fov = get_fov_cells(pos, self.heading, get_grid_size(self.grid), depth=self.view_depth)
        if self.found is not None:
            return None

        # Only count tiles the drone could actually detect something on.
        self.searched.update(
            cell for cell in self.last_fov
            if get_visibility(self.grid, pos, cell, self.heading, clarity=self.clarity) >= DETECT_THRESHOLD
        )
        self.searched.add(pos)

        self.percent_searched = (len(self.searched) / self.total_grid_size) * 100

        detections = scan(self.grid, self.objects, pos, self.heading,
                          depth=self.view_depth, clarity=self.clarity)
        self.last_detections = detections
        self._record(detections)

        person = find_person(detections)
        if person is not None:
            return self._mark_found(person)

        for poi in get_pois(detections):
            self._queue_poi(poi)

        # The POI we were flying to was identified on the way.
        if self.current_poi is not None and self.current_poi in self.investigated:
            poi = self.current_poi
            self.current_poi = None
            return ("cleared", poi, self.known.get(poi))

        if self.current_poi is None and self.operator_target is None:
            return self.start_next()

        return None

    def on_move(self, prev: tuple, cur: tuple):
        """Call each time the drone moves to a new tile."""
        step = (cur[0] - prev[0], cur[1] - prev[1])
        self.heading = smoothed_heading(self.last_step, step, self.heading)
        self.last_step = step
        return self.look(cur)

    def on_arrival(self, pos: tuple):
        """Call when the drone reaches the end of its path."""
        if self.found is not None:
            return None

        if self.operator_target is not None and pos == self.operator_target:
            self.operator_target = None
            return self.start_next()

        if self.current_poi is not None and pos in (self.current_poi, self.inspect_from):
            poi = self.current_poi
            self.current_poi = None
            self.inspect_from = None
            self.investigated.add(poi)

            reported = inspect(self.grid, self.objects, pos, poi, clarity=self.clarity)
            if reported is not None:
                self.known[poi] = reported

            if is_person(reported):
                return self._mark_found(poi)
            return ("cleared", poi, reported)

        return None

    def operator_go(self, tile: tuple):
        """Operator sent the drone somewhere. Pause any investigation."""
        if self.current_poi is not None:
            self.queue.insert(0, self.current_poi)
            self.current_poi = None
        self.operator_target = tile

    def operator_failed(self):
        """The operator's tile could not be reached."""
        self.operator_target = None
        return self.start_next()

    def poi_unreachable(self):
        """The current POI could not be reached. Skip it and try the next."""
        if self.current_poi is not None:
            self.investigated.add(self.current_poi)
            self.current_poi = None
        return self.start_next()

    def start_next(self):
        """Start investigating the next queued POI, if any."""
        while self.queue:
            poi = self.queue.pop(0)
            if poi not in self.investigated:
                self.current_poi = poi
                self.inspect_from = None   # the simulation sets it if the POI is on a mountain
                return ("investigate", poi)
        return None

    def search_candidates(self, pos: tuple) -> list:
        """Tiles the drone has not seen yet, best first. Used to explore when idle."""
        height = len(self.grid)
        width = len(self.grid[0])
        tiles = [(x, y) for y in range(height) for x in range(width)
                 if (x, y) not in self.searched and (x, y) != pos]
        if self.probability is None:
            tiles.sort(key=lambda t: abs(t[0] - pos[0]) + abs(t[1] - pos[1]))
        else:
            tiles.sort(key=lambda t: tile_score(self.probability, t, pos), reverse=True)
        return tiles

    def status(self) -> tuple:
        """Short text for the screen and the % of the map searched."""
        if self.found is not None:
            kind = PERSON_LABELS.get(self.objects.get(self.found), "Person")
            return (f"{kind} found at {self.found}!", str("{:.2f}".format(self.percent_searched)))
        if self.current_poi is not None:
            return (f"Investigating {self.current_poi}", str("{:.2f}".format(self.percent_searched)))
        if self.operator_target is not None:
            return (f"Flying to {self.operator_target}", str("{:.2f}".format(self.percent_searched)))
        return ("Searching autonomously", str("{:.2f}".format(self.percent_searched)))

    # --- Internal helpers ---

    def _record(self, detections: list):
        for pos, reported_type, visibility in detections:
            if reported_type == "UNKNOWN":
                self.known.setdefault(pos, "UNKNOWN")
            else:
                self.known[pos] = reported_type
                self.investigated.add(pos)
                if pos in self.queue:
                    self.queue.remove(pos)

    def _queue_poi(self, poi: tuple):
        if (poi not in self.investigated
                and poi not in self.queue
                and poi != self.current_poi):
            self.queue.append(poi)

    def _mark_found(self, pos: tuple):
        self.found = pos
        self.known[pos] = self.objects.get(pos, "PERSON")
        self.queue = []
        self.current_poi = None
        self.operator_target = None
        return ("found", pos)

    def interrupt(self):
        """
        The drone was moved without flying (e.g. reset to its start tile).
        Drop operator orders and put the current POI back in the queue.
        """
        if self.current_poi is not None:
            self.queue.insert(0, self.current_poi)
            self.current_poi = None
        self.operator_target = None
        self.last_step = None
