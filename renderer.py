"""
Pygame drawing for the simulation. Reads simulation state; never changes it.

The map is a flat, top-down satellite-style picture (see satellite.py). It is
painted once per map and cached on one surface, so each frame only blits that
surface and draws the moving parts on top: view cone, route, objects, drone.
"""

import os
import math

import numpy as np
import pygame

import config
import satellite
from motion import cone_weights, fade_toward, beam_brightness

IMAGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")

# Overlay colors, picked to stand out on greens, browns, blues, and snow alike.
TEXT_COLOR = (50, 50, 50)
FONT_SIZE = 18
FOV_COLOR = (120, 210, 255, 110)      # light cyan beam
SELECT_COLOR = (80, 255, 120)         # area being dragged
TARGET_COLOR = (255, 60, 60)          # current operator target
QUEUED_TARGET_COLOR = (255, 220, 0)   # queued operator targets
VISITED_COLOR = (255, 255, 255)       # tiles the camera has covered
HOVER_COLOR = (255, 255, 255)         # tile under the mouse
FILL_ALPHA = 80                       # see-through fill of target, selection, and visited tiles
ROUTE_COLOR = (255, 40, 200)          # magenta: almost never seen in nature, so it reads anywhere
ROUTE_CASING = (20, 20, 20)           # dark edge so the route also reads on light ground
ROUTE_WIDTH = 3                       # pixels, plus 1 pixel of casing on each side
HEADING_COLOR = (255, 120, 20)        # marker showing which way the drone faces
OUTLINE_COLOR = (20, 20, 20)
MAP_FRAME_COLOR = (25, 25, 25)
MAP_MARGIN = 16                       # pixels between the map and the window edge
DRONE_HALO_ALPHA = 120                # dark disc under the drone so it reads on light ground
SHADOW_OFFSET = (3, 4)                # pixels; the sun is in the north-west, so shadows fall south-east
SHADOW_ALPHA = 110
TINT_ALPHA = 150                      # opacity of the elevation / probability color layers

DRONE_IMAGE_FACING = 90         # direction the drone image faces as drawn (90 = north): its wide side is the front
DRONE_WIDTH_TILES = 1.6         # drone image width, in tiles; height keeps the image's own proportions
ICON_HEIGHT_TILES = 1.75        # height of the person, animal, rock, and "?" icons, in tiles
ROTATION_STEP = 5               # rotated drone images are cached every 5 degrees
FOV_SHADE_LEVELS = 32           # shades between transparent and full FOV_COLOR

# Layers the operator can switch on and off (keys in game.py).
VIEWS = ("elevation", "targets", "searched", "probability", "route")
EXCLUSIVE_VIEWS = {"elevation": "probability", "probability": "elevation"}   # both tint the map


def load_image(name: str, size: tuple, alpha: bool = True) -> pygame.Surface:
    image = pygame.image.load(os.path.join(IMAGE_DIR, name))
    image = image.convert_alpha() if alpha else image.convert()
    return pygame.transform.smoothscale(image, (round(size[0]), round(size[1])))


def load_icon(name: str, height: float) -> pygame.Surface:
    """Load an image `height` pixels tall, keeping its proportions."""
    image = pygame.image.load(os.path.join(IMAGE_DIR, name))
    width = height * image.get_width() / image.get_height()
    return load_image(name, (width, height))


def gradient_color(value: float, sharpness: float = 1.5) -> tuple:
    """Blue -> cyan -> green -> yellow -> red for value 0 -> 1, with extra contrast around the middle."""
    value = max(0.0, min(1.0, value))
    if value < 0.5:
        value = 0.5 * math.pow(value * 2, sharpness)
    else:
        value = 1.0 - 0.5 * math.pow((1.0 - value) * 2, sharpness)

    scaled = value * 4.0
    segment = min(int(scaled), 3)
    f = scaled - segment
    if segment == 0:      # blue to cyan
        return (0, int(255 * f), 255)
    if segment == 1:      # cyan to green
        return (0, 255, int(255 * (1 - f)))
    if segment == 2:      # green to yellow
        return (int(255 * f), 255, 0)
    return (255, int(255 * (1 - f)), 0)   # yellow to red


class Renderer:
    def __init__(self, screen: pygame.Surface, map_width: int, map_height: int, sidebar_width: int):
        self.screen = screen
        self.map_width = map_width
        self.map_height = map_height
        self.sidebar_width = sidebar_width
        self.probability_map = None   # set by game.py once the last known position is picked
        self.p_max = None
        self.show_hidden_objects = True   # Debug button: show objects the drone hasn't found yet
        self.views = {name: False for name in VIEWS}

        # Square tiles, with the map centered in the space right of the sidebar.
        area_w = screen.get_width() - sidebar_width - 2 * MAP_MARGIN
        area_h = int(screen.get_height() * 0.9)
        self.tile_w = self.tile_h = min(area_w // map_width, area_h // map_height)
        self.map_x_offset = sidebar_width + MAP_MARGIN + (area_w - self.tile_w * map_width) // 2
        self.map_y_offset = (screen.get_height() - self.tile_h * map_height) // 2
        self.map_rect = pygame.Rect(self.map_x_offset, self.map_y_offset,
                                    self.tile_w * map_width, self.tile_h * map_height)

        self.hovered = None    # tile under the mouse, set in update()
        self.frame_dt = 0.0    # seconds since the last frame, set in update()
        self.fps = 0.0         # game.py puts the FPS here so we can show it

        self.background = load_image("background.jpg", screen.get_size(), alpha=False)

        icon_h = self.tile_h * ICON_HEIGHT_TILES
        self.obj_images = {
            "PERSON": load_icon("missing_person.png", icon_h),
            "ANIMAL": load_icon("animal.png", icon_h),
            "ROCK": load_icon("rock.png", icon_h * 0.8),
        }
        self.question_op = load_icon("question.png", icon_h)
        self.question_tp = load_icon("question.png", icon_h)
        self.question_tp.set_alpha(160)   # partially transparent
        self.icon_shadow = pygame.Surface((self.tile_w, self.tile_h // 2), pygame.SRCALPHA)
        pygame.draw.ellipse(self.icon_shadow, (0, 0, 0, SHADOW_ALPHA), self.icon_shadow.get_rect())

        raw_drone = pygame.image.load(os.path.join(IMAGE_DIR, "drone.png"))
        drone_w = self.tile_w * DRONE_WIDTH_TILES
        drone_h = drone_w * raw_drone.get_height() / raw_drone.get_width()   # keep proportions
        self.drone = load_image("drone.png", (drone_w, drone_h))
        self.rotated_drones = {}   # angle -> (rotated drone image, its shadow), filled as needed
        self.drone_radius = drone_w / 2 + 1
        size = int(self.drone_radius * 2) + 2
        self.drone_halo = pygame.Surface((size, size), pygame.SRCALPHA)
        pygame.draw.circle(self.drone_halo, (0, 0, 0, DRONE_HALO_ALPHA), (size / 2, size / 2), self.drone_radius)

        # View cone shades from transparent to full FOV_COLOR (32 levels, so fades look smooth).
        self.fov_shades = []
        for level in range(FOV_SHADE_LEVELS):
            shade = pygame.Surface((self.tile_w, self.tile_h), pygame.SRCALPHA)
            shade.fill((*FOV_COLOR[:3], round(FOV_COLOR[3] * level / (FOV_SHADE_LEVELS - 1))))
            self.fov_shades.append(shade)
        self.cone_alpha = {}   # tile -> current cone shade (0 to 1), eased over time
        self.tile_fills = {}   # color -> see-through tile-sized surface

        self.sidebar = load_image("sidebar.png", (200, 750))
        self.button_dimensions = (150, self.screen.get_height() // 10)
        self.button_vgap = 25

        self.debug = load_image("debug.png", (self.button_dimensions))
        self.pause = load_image("pause.png", (self.button_dimensions))
        self.resume = load_image("resume.png", (self.button_dimensions))
        self.reset = load_image("reset.png", (self.button_dimensions))

        self.debug_button_hb = pygame.Rect(50, 150, self.button_dimensions[0], self.button_dimensions[1])
        self.pause_button_hb = pygame.Rect(50, 150 + self.button_dimensions[1] + self.button_vgap, self.button_dimensions[0], self.button_dimensions[1])
        self.reset_button_hb = pygame.Rect(50, 150 + (self.button_dimensions[1] + self.button_vgap) * 2, self.button_dimensions[0], self.button_dimensions[1])

        self.font = pygame.font.SysFont(None, FONT_SIZE)

        # PBI-10: the map is painted once and saved here. Painted again only when it changes.
        self._satellite = None        # satellite picture of the current map
        self._satellite_key = None
        self._backdrop = None         # whole screen: background, map, and any tint layer
        self._backdrop_key = None

    # --- Views ---

    def toggle_view(self, name: str):
        """Switch a layer on or off. Elevation and probability colors replace each other."""
        self.views[name] = not self.views[name]
        if self.views[name] and name in EXCLUSIVE_VIEWS:
            self.views[EXCLUSIVE_VIEWS[name]] = False

    def toggle_debug(self):
        self.show_hidden_objects = not self.show_hidden_objects

    # --- Coordinates ---

    def screen_to_tile(self, screen_pos: tuple):
        """Return the (x, y) tile under a screen position, or None if off the map."""
        if not self.map_rect.collidepoint(screen_pos):
            return None
        return (int((screen_pos[0] - self.map_x_offset) // self.tile_w),
                int((screen_pos[1] - self.map_y_offset) // self.tile_h))

    def tile_rect(self, pos: tuple) -> pygame.Rect:
        x, y = pos
        return pygame.Rect(self.map_x_offset + x * self.tile_w, self.map_y_offset + y * self.tile_h,
                           self.tile_w, self.tile_h)

    def tile_center(self, pos: tuple) -> tuple:
        """Screen position of the middle of a tile. pos may be fractional (between tiles)."""
        x, y = pos
        return (self.map_x_offset + (x + 0.5) * self.tile_w, self.map_y_offset + (y + 0.5) * self.tile_h)

    # --- Animation ---

    def update(self, dt: float, mouse_pos: tuple):
        self.frame_dt = dt
        self.hovered = self.screen_to_tile(mouse_pos)

    # --- Drawing ---

    def draw(self, sim, selecting, select_end, lkp=False):
        self.screen.blit(self._get_backdrop(sim.terrain), (0, 0))

        if sim.mission:
            if self.views["searched"]:
                self._fill_tiles(sim.mission.searched, VISITED_COLOR, outline=False)
            if self.views["targets"]:
                self._fill_tiles(sim.targets, QUEUED_TARGET_COLOR)
                if sim.current_target is not None:
                    self._fill_tiles([sim.current_target], TARGET_COLOR)
            self._draw_smooth_fov(sim, sim.terrain)
            if self.views["route"]:
                self._draw_route(sim)
            self._draw_objects(sim.mission)
            self._draw_drone(sim)

        self._draw_select(selecting, select_end)
        if self.hovered is not None:
            pygame.draw.rect(self.screen, HOVER_COLOR, self.tile_rect(self.hovered), 1)

        self._draw_sidebar()
        self._draw_buttons(sim.paused)

        # Values are for mission status, location, % map searched, and speed.
        if not lkp:
            self._draw_status(*sim.status())
        else:
            self._draw_status('Click Last Known Position', None, None, None)

    # --- Map picture (cached) ---

    def _get_backdrop(self, terrain) -> pygame.Surface:
        """Background, satellite map, and tint layer, combined once and reused every frame."""
        satellite_key = (id(terrain), terrain.version, id(terrain.terrain))
        if satellite_key != self._satellite_key:
            rgb = satellite.bake(terrain.terrain, terrain.elevation, terrain.moisture,
                                 self.tile_w, self.tile_h, seed=terrain.texture_seed)
            self._satellite = pygame.surfarray.make_surface(rgb.swapaxes(0, 1)).convert()
            self._satellite_key = satellite_key

        tint = None
        if self.views["elevation"]:
            tint = "elevation"
        elif self.views["probability"] and self.probability_map is not None:
            tint = "probability"
        key = (satellite_key, tint, id(self.probability_map))
        if key != self._backdrop_key:
            backdrop = self.background.copy()
            backdrop.blit(self._satellite, self.map_rect.topleft)
            if tint == "elevation":
                low, high = config.MIN_ELEVATION, config.MAX_ELEVATION
                backdrop.blit(self._tint_layer(terrain.elevation, lambda e: (e - low) / (high - low)),
                              self.map_rect.topleft)
            elif tint == "probability":
                p_max = self.p_max or 1.0
                backdrop.blit(self._tint_layer(self.probability_map, lambda p: p / p_max),
                              self.map_rect.topleft)
            pygame.draw.rect(backdrop, MAP_FRAME_COLOR, self.map_rect.inflate(4, 4), 2)
            self._backdrop = backdrop
            self._backdrop_key = key
        return self._backdrop

    def _tint_layer(self, values, to_unit) -> pygame.Surface:
        """
        See-through color layer over the map: each tile's value (0-1 after to_unit)
        becomes a gradient color, smoothly blended between tiles.
        """
        colors = np.array([[gradient_color(to_unit(v)) for v in row] for row in values], dtype=np.uint8)
        small = pygame.surfarray.make_surface(colors.swapaxes(0, 1))
        layer = pygame.transform.smoothscale(small, self.map_rect.size)
        layer.set_alpha(TINT_ALPHA)
        return layer

    # --- Overlays ---

    def _tile_fill(self, color: tuple) -> pygame.Surface:
        if color not in self.tile_fills:
            fill = pygame.Surface((self.tile_w, self.tile_h), pygame.SRCALPHA)
            fill.fill((*color[:3], FILL_ALPHA))
            self.tile_fills[color] = fill
        return self.tile_fills[color]

    def _fill_tiles(self, cells, color: tuple, outline: bool = True):
        """Shade tiles with a see-through color, optionally with a solid edge."""
        fill = self._tile_fill(color)
        for cell in cells:
            rect = self.tile_rect(cell)
            self.screen.blit(fill, rect)
            if outline:
                pygame.draw.rect(self.screen, color, rect, 1)

    def _draw_select(self, selecting, select_end):
        """The box the operator is dragging: see-through fill and a solid edge around it."""
        if selecting is None:
            return
        (sx, sy), (ex, ey) = selecting, select_end
        sx, ex = sorted((sx, ex))
        sy, ey = sorted((sy, ey))
        self._fill_tiles([(x, y) for x in range(sx, ex + 1) for y in range(sy, ey + 1)],
                         SELECT_COLOR, outline=False)
        box = self.tile_rect((sx, sy)).union(self.tile_rect((ex, ey)))
        pygame.draw.rect(self.screen, OUTLINE_COLOR, box.inflate(2, 2), 1)
        pygame.draw.rect(self.screen, SELECT_COLOR, box, 2)

    def _draw_smooth_fov(self, sim, terrain):
        """
        Shade the view cone from the drone's drawn position and angle, so it glides and
        turns with the drone. Each tile's shade eases toward its target (quick to light up,
        slow to fade, leaving a soft trail), and the beam dims toward its far end.
        Drawing only: scanning still uses the exact tiles in mission.last_fov.
        """
        pos = sim.drone_draw_pos()
        targets = {}
        for (x, y), weight in cone_weights(pos, sim.drone.angle,
                                           (terrain.width, terrain.height)).items():
            distance = math.hypot(x - pos[0], y - pos[1])
            targets[(x, y)] = min(weight, 1.0) * beam_brightness(distance)

        top_level = len(self.fov_shades) - 1
        for cell in set(targets) | set(self.cone_alpha):
            alpha = fade_toward(self.cone_alpha.get(cell, 0.0), targets.get(cell, 0.0), self.frame_dt)
            if alpha < 0.01:
                self.cone_alpha.pop(cell, None)
                continue
            self.cone_alpha[cell] = alpha
            self.screen.blit(self.fov_shades[round(alpha * top_level)], self.tile_rect(cell))

    def _draw_route(self, sim):
        """The drone's planned A* route: from the drone, through each tile, to the goal."""
        route = sim.drone.route
        if route is None or not route.path:
            return
        points = [self.tile_center(sim.drone_draw_pos())]
        points += [self.tile_center(cell) for cell in route.path[1:]]
        goal = self.tile_center(route.goal)

        for color, width in ((ROUTE_CASING, ROUTE_WIDTH + 2), (ROUTE_COLOR, ROUTE_WIDTH)):
            if len(points) > 1:
                pygame.draw.lines(self.screen, color, False, points, width)
            for point in points[1:]:                    # round the joints
                pygame.draw.circle(self.screen, color, point, width / 2)
        radius = self.tile_w * 0.45
        pygame.draw.circle(self.screen, ROUTE_CASING, goal, radius + 1, ROUTE_WIDTH + 2)
        pygame.draw.circle(self.screen, ROUTE_COLOR, goal, radius, ROUTE_WIDTH)

    def _draw_objects(self, mission):
        """
        Draw objects by what the drone knows about them:
          not seen yet  -> faint "?" (only with the Debug button on)
          seen, unclear -> solid "?"
          identified    -> its own picture
        Each stands on a small shadow so it reads on any ground.
        """
        for pos, obj_type in mission.objects.items():
            known = mission.known.get(pos)
            if known is None:
                if not self.show_hidden_objects:
                    continue
                image = self.question_tp
            elif known == "UNKNOWN":
                image = self.question_op
            else:
                image = self.obj_images[obj_type]

            cx, cy = self.tile_center(pos)
            self.screen.blit(self.icon_shadow, (cx - self.icon_shadow.get_width() / 2,
                                                cy - self.icon_shadow.get_height() / 2 + self.tile_h * 0.3))
            # Standing on the tile: the bottom of the picture sits near the tile's bottom edge.
            self.screen.blit(image, (cx - image.get_width() / 2,
                                     cy + self.tile_h * 0.4 - image.get_height()))

    def _draw_drone(self, sim):
        """Draw the drone between two tiles, turned to face its heading, with a shadow below."""
        center = self.tile_center(sim.drone_draw_pos())
        image, shadow = self._rotated_drone(sim.drone.angle)
        self.screen.blit(shadow, (center[0] - shadow.get_width() / 2 + SHADOW_OFFSET[0],
                                  center[1] - shadow.get_height() / 2 + SHADOW_OFFSET[1]))
        halo = self.drone_halo
        self.screen.blit(halo, (center[0] - halo.get_width() / 2, center[1] - halo.get_height() / 2))
        pygame.draw.circle(self.screen, HEADING_COLOR, center, self.drone_radius, 2)
        self.screen.blit(image, (center[0] - image.get_width() / 2, center[1] - image.get_height() / 2))
        self._draw_heading_marker(center, sim.drone.angle)

    def _rotated_drone(self, angle: float) -> tuple:
        """
        The drone image turned to face angle (degrees, counterclockwise from east),
        and a dark see-through copy of it for its shadow. Rotations are rounded to
        ROTATION_STEP and cached, so each angle is only rotated once.
        """
        key = int(round(angle / ROTATION_STEP)) * ROTATION_STEP % 360
        if key not in self.rotated_drones:
            image = pygame.transform.rotate(self.drone, key - DRONE_IMAGE_FACING)
            shadow = image.copy()
            shadow.fill((0, 0, 0), special_flags=pygame.BLEND_RGB_MULT)
            shadow.fill((255, 255, 255, SHADOW_ALPHA), special_flags=pygame.BLEND_RGBA_MULT)
            self.rotated_drones[key] = (image, shadow)
        return self.rotated_drones[key]

    def _draw_heading_marker(self, center: tuple, angle: float):
        """
        Small triangle on the drone's ring, pointing the way it faces.
        The drone image looks almost the same from every side, so the marker
        makes the direction clear.
        """
        a = math.radians(angle)
        dx, dy = math.cos(a), -math.sin(a)          # screen y grows downward
        # Distance from the drone's center to its front edge: half the image's
        # width if it faces east/west as drawn, half its height if north/south.
        if DRONE_IMAGE_FACING % 180 == 0:
            front = self.drone.get_width() / 2
        else:
            front = self.drone.get_height() / 2
        rx = ry = max(front + 2, self.drone_radius + 2)   # just outside the drone's ring
        tip = (center[0] + dx * (rx + 3), center[1] + dy * (ry + 3))
        base = (center[0] + dx * (rx - 2), center[1] + dy * (ry - 2))
        half = max(2.0, self.tile_w * 0.18)
        side = (-dy * half, dx * half)              # perpendicular to the direction
        points = [tip,
                  (base[0] + side[0], base[1] + side[1]),
                  (base[0] - side[0], base[1] - side[1])]
        pygame.draw.polygon(self.screen, HEADING_COLOR, points)
        pygame.draw.polygon(self.screen, OUTLINE_COLOR, points, 1)

    # --- Sidebar ---

    def _draw_status(self, curr_state: str, curr_location: str, percent_map_searched: str, speed: str):
        self.screen.blit(self.font.render(curr_state, True, TEXT_COLOR), (40, 40))
        self.screen.blit(self.font.render(curr_location, True, TEXT_COLOR), (40, 60))
        self.screen.blit(self.font.render(percent_map_searched, True, TEXT_COLOR), (40, 80))
        self.screen.blit(self.font.render(speed, True, TEXT_COLOR), (40, 100))
        self.screen.blit(self.font.render(f"FPS: {self.fps:.0f}", True, TEXT_COLOR), (40, 120))

    def _draw_buttons(self, paused: bool):
        self.screen.blit(self.debug, (50, 150))
        self.screen.blit(self.resume if paused else self.pause, (50, 150 + self.button_dimensions[1] + self.button_vgap))
        self.screen.blit(self.reset, (50, 150 + (self.button_dimensions[1] + self.button_vgap) * 2))

    def _draw_sidebar(self):
        self.screen.blit(self.sidebar, (25, 25))
