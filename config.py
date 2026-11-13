"""Shared settings for the simulation and the pygame front end."""

# --- Map ---
MAP_WIDTH = 50    # tiles
MAP_HEIGHT = 40  # tiles

# --- Drone ---
DRONE_SPEED = 3.0           # tiles per second
EQUAL_SPEED_ALL_DIRECTIONS = True   # diagonal steps take sqrt(2) as long, so speed looks the same every way
DRONE_SENSOR_RADIUS = 100   # lidar range used for path planning (covers the whole map)
MAX_FRAME_DT = 0.25         # clamp long frames (e.g. window drag) so the drone never teleports
TURN_SPEED = 240.0          # degrees per second the drone turns toward its heading (180 deg in 0.5 s)
REST_TIME = 0.15            # seconds hovering before the drone counts as stopped (eases in on its next flight)

# --- Window ---
SCREEN_WIDTH = 1050         # Tile area is a square, sidebar takes up 250 px on the left side
SCREEN_HEIGHT = 800
SIDEBAR_WIDTH = 250
FPS = 60
WINDOW_TITLE = "Bear Grylls Bot"

# --- Tile-wiggle ---
MAX_ELEVATION = 70
MIN_ELEVATION = -40
