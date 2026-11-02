"""Shared settings for the simulation and the pygame front end."""

# --- Map ---
MAP_WIDTH = 20    # tiles
MAP_HEIGHT = 16   # tiles

# --- Drone ---
DRONE_SPEED = 3.0           # tiles per second
DRONE_SENSOR_RADIUS = 100   # lidar range used for path planning (covers the whole map)
MAX_FRAME_DT = 0.25         # clamp long frames (e.g. window drag) so the drone never teleports

# --- Window ---
SCREEN_WIDTH = 800
SCREEN_HEIGHT = 800
FPS = 60
WINDOW_TITLE = "Bear Grylls Bot"
