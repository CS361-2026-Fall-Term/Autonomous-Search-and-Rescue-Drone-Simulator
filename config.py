"""Shared settings for the simulation and the pygame front end."""

# --- Map ---
MAP_WIDTH = 50    # tiles
MAP_HEIGHT = 40  # tiles

# --- Drone ---
DRONE_SPEED = 3.0           # tiles per second, cruising
DRONE_ACCELERATION = 3.0    # tiles per second per second, speeding up and braking
EQUAL_SPEED_ALL_DIRECTIONS = True   # diagonal steps take sqrt(2) as long, so speed looks the same every way
DRONE_SENSOR_RADIUS = 100   # lidar range used for path planning (covers the whole map)
MAX_FRAME_DT = 0.25         # clamp long frames (e.g. window drag) so the drone never teleports
TURN_SPEED = 240.0          # degrees per second the drone turns toward its heading
REST_TIME = 0.15            # seconds hovering before the drone counts as stopped (starts its next flight from 0)

# --- Altitude ---
METRES_PER_ELEVATION = 10   # one elevation unit is 10 m; lake level is 0 m
CRUISE_HEIGHT = 60          # metres the drone flies above the highest ground nearby
LOOKAHEAD_TILES = 2         # the drone clears the highest ground this many tiles around it
ALTITUDE_SMOOTHING = 0.4    # seconds the drone takes to settle at a new height
MIN_CLEARANCE = 20          # metres; safety floor, the drone never gets closer to the ground

# --- Window ---
SCREEN_WIDTH = 1050         # Tile area is a square, sidebar takes up 250 px on the left side
SCREEN_HEIGHT = 800
SIDEBAR_WIDTH = 250
FPS = 60
WINDOW_TITLE = "Bear Grylls Bot"

# --- Tile-wiggle ---
MAX_ELEVATION = 70
MIN_ELEVATION = -40
