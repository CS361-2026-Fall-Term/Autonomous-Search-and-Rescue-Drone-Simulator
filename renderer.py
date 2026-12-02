"""
Pygame drawing for the simulation. Reads simulation state; never changes it.

The map is a flat, top-down satellite-style picture (see satellite.py). It is
painted once per map and window size, and cached on one surface, so each
frame only blits that surface and draws the moving parts on top: view cone,
route, objects, drone. The window can be resized or maximized at any time;
resize() lays everything out again for the new size.
"""

import os
import math
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pygame

import config
import satellite
from motion import cone_field, fade_field
from resources import resource_path
from sidebar import Sidebar, MIN_HEIGHT, aa_circle, make_font

IMAGE_DIR = resource_path("images")

# Overlay colors: Google's blue, red, yellow, and white, which read on any terrain.
GOOGLE_BLUE = (26, 115, 232)
GOOGLE_RED = (234, 67, 53)
GOOGLE_YELLOW = (251, 188, 4)
WHITE = (255, 255, 255)
FOV_COLOR = (66, 133, 244, 100)       # view cone, like the beam on Google Maps' location dot
SELECT_COLOR = GOOGLE_BLUE            # area being dragged
TARGET_COLOR = GOOGLE_RED             # current operator target
QUEUED_TARGET_COLOR = GOOGLE_YELLOW   # queued operator targets
VISITED_COLOR = WHITE                 # tiles the camera has covered
HOVER_COLOR = WHITE                   # tile under the mouse
FILL_ALPHA = 80                       # see-through fill of target, selection, and visited tiles
ROUTE_COLOR = GOOGLE_BLUE             # planned route, like a Google Maps route
ROUTE_CASING = WHITE                  # light edge so the route also reads on dark forest
PIN_DOT = (165, 14, 14)               # dark center of the destination pin
SHADOW_OFFSET = (3, 4)                # pixels at cruise height and a 15 px tile; the sun is in the
                                      # north-west, so shadows fall south-east
SHADOW_ALPHA = 110
TINT_ALPHA = 150                      # opacity of the elevation / probability color layers
RESIZE_SETTLE = 0.3                   # seconds a new window size must last before the map is repainted
SURROUND_SHRINK = 8                   # the map is shrunk this many times, blurred, then enlarged
SURROUND_BLUR = 6                     # blur radius on the shrunken picture, in its pixels
SURROUND_DIM = 225                    # brightness of the blurred surround (255 = as bright as the map)

DRONE_IMAGE_FACING = 90         # direction the drone image faces as drawn (90 = north): its wide side is the front
DRONE_WIDTH_TILES = 1.1         # drone image width, in tiles; height keeps the image's own proportions
ICON_HEIGHT_TILES = 1.75        # height of the person, animal, rock, and "?" icons, in tiles
ROTATION_STEP = 5               # rotated drone images are cached every 5 degrees
CONE_DETAIL = 6                 # points per tile the smooth cone is drawn at
SEARCHED_DETAIL = 4             # pixels per tile the searched-area mask is drawn at before smoothing
SEARCHED_SOFTNESS = 2           # blur radius in those pixels: rounds off the tile steps at the edge

# Layers the operator can switch on and off (keys in game.py).
VIEWS = ("elevation", "contours", "targets", "searched", "probability", "route")
VIEWS_ON_AT_START = {}
EXCLUSIVE_VIEWS = {"elevation": "probability", "probability": "elevation"}   # both tint the map


def load_image(name: str, size: tuple, alpha: bool = True) -> pygame.Surface:
    image = pygame.image.load(os.path.join(IMAGE_DIR, name))
    image = image.convert_alpha() if alpha else image.convert()
    return pygame.transform.smoothscale(image, (max(1, round(size[0])), max(1, round(size[1]))))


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


def paint_map(codes, elevation, moisture, tile: int, seed: int) -> tuple:
    """The slow part of drawing a map (numpy only, safe to run on another thread)."""
    rgb = satellite.bake(codes, elevation, moisture, tile, tile, seed=seed)
    contours = satellite.contour_layer(codes, elevation, tile, tile)
    return rgb, contours


class Renderer:
    def __init__(self, screen: pygame.Surface, map_width: int, map_height: int, sidebar_width: int,
                 ui_scale: float = 1.0, background_bake: bool = False):
        """
        Args:
            sidebar_width: Panel width in points; multiplied by ui_scale.
            ui_scale: Screen DPI scale (1.25 at 125% display scaling), so text and
                controls are drawn sharp and at the same physical size.
            background_bake: Paint new maps on a worker thread so the window never
                freezes; a placeholder shows until the picture is ready.
        """
        self.map_width = map_width
        self.map_height = map_height
        self.sidebar_points = sidebar_width
        self.ui_scale = ui_scale
        self.probability_map = None   # set by game.py once the last known position is picked
        self.p_max = None
        self.show_hidden_objects = False  # Debug button: show objects the drone hasn't found yet (off at start)
        self.views = {name: name in VIEWS_ON_AT_START for name in VIEWS}

        self.hovered = None    # tile under the mouse, set in update()
        self.frame_dt = 0.0    # seconds since the last frame, set in update()
        self.fps = 0.0         # game.py puts the FPS here so we can show it
        self.mouse_pos = (0, 0)
        self.cone_shade = None   # cone brightness over the map, CONE_DETAIL points per tile, eased over time

        # PBI-10: the map is painted once and saved here. Painted again only when it changes.
        self._satellite = None        # satellite picture of the current map
        self._contours = None         # contour lines of the current map, see-through
        self._satellite_key = None
        self._backdrop = None         # whole window: panel, map, and any tint or contour layer
        self._backdrop_key = None
        self._painter = ThreadPoolExecutor(max_workers=1) if background_bake else None
        self._pending = None          # (satellite key, future) while a map is being painted

        raw_drone = pygame.image.load(os.path.join(IMAGE_DIR, "drone.png"))
        self._drone_aspect = raw_drone.get_height() / raw_drone.get_width()
        self.resize(screen)

    def close(self):
        """Stop the painting thread (call when the game quits)."""
        if self._painter is not None:
            self._painter.shutdown(wait=False, cancel_futures=True)

    # --- Layout ---

    def resize(self, screen: pygame.Surface):
        """Lay everything out for the window's current size."""
        self.screen = screen
        width, height = screen.get_size()
        panel_w = min(round(self.sidebar_points * self.ui_scale), width // 2)

        # Square tiles, as big as fit right of the panel; the map is centered there.
        area = pygame.Rect(panel_w, 0, width - panel_w, height)
        self.map_area = area          # the map sits centered here; any space left over is its surround
        self.tile_w = self.tile_h = max(4, min(area.width // self.map_width, area.height // self.map_height))
        self.map_rect = pygame.Rect(0, 0, self.tile_w * self.map_width, self.tile_h * self.map_height)
        self.map_rect.center = area.center
        self.map_x_offset, self.map_y_offset = self.map_rect.topleft

        # On a short window the panel shrinks to fit rather than running off the bottom.
        self.panel = Sidebar(panel_w, height, min(self.ui_scale, height / MIN_HEIGHT))
        self.debug_button_hb = self.panel.debug_rect     # button hit boxes, used by game.py
        self.pause_button_hb = self.panel.pause_rect
        self.reset_button_hb = self.panel.reset_rect
        self.loading_font = make_font(round(14 * self.ui_scale))

        icon_h = self.tile_h * ICON_HEIGHT_TILES
        person = load_icon("missing_person.png", icon_h)
        self.obj_images = {
            "PERSON": person, "CLIMBER": person, "HIKER": person,
            "SWIMMER": person, "TOURIST": person,
            "ANIMAL": load_icon("animal.png", icon_h),
            "ROCK": load_icon("rock.png", icon_h * 0.8),
        }
        self.question_op = load_icon("question.png", icon_h)
        self.question_tp = load_icon("question.png", icon_h)
        self.question_tp.set_alpha(160)   # partially transparent
        self.icon_shadow = pygame.Surface((self.tile_w, max(1, self.tile_h // 2)), pygame.SRCALPHA)
        pygame.draw.ellipse(self.icon_shadow, (0, 0, 0, SHADOW_ALPHA), self.icon_shadow.get_rect())

        drone_w = self.tile_w * DRONE_WIDTH_TILES
        self.drone = load_image("drone.png", (drone_w, drone_w * self._drone_aspect))
        self.rotated_drones = {}   # angle -> (rotated drone image, its shadow), filled as needed
        self.drone_radius = drone_w / 2   # the heading marker sits just outside this

        self.tile_fills = {}   # color -> see-through tile-sized surface
        self._searched_cache = (None, None)   # (key, picture) for the smooth searched-area shade

        self.line_w = max(1, round(self.ui_scale))
        self.route_w = max(3, round(self.tile_w * 0.25))
        self._backdrop_key = None
        self._resized_at = time.perf_counter()

    # --- Views ---

    def toggle_view(self, name: str):
        """Switch a layer on or off. Elevation and probability colors replace each other."""
        self.views[name] = not self.views[name]
        if self.views[name] and name in EXCLUSIVE_VIEWS:
            self.views[EXCLUSIVE_VIEWS[name]] = False

    def toggle_debug(self):
        self.show_hidden_objects = not self.show_hidden_objects

    def view_at(self, screen_pos: tuple):
        """Name of the map layer whose row in the panel is under screen_pos, or None."""
        return self.panel.view_at(screen_pos)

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
        self.mouse_pos = mouse_pos
        self.hovered = self.screen_to_tile(mouse_pos)

    # --- Drawing ---

    def draw(self, sim, selecting, select_end, lkp=False):
        self.screen.blit(self._get_backdrop(sim.terrain), (0, 0))

        if sim.mission:
            if self.views["searched"]:
                self._draw_searched(sim.mission.searched)
            if self.views["targets"]:
                self._fill_tiles(sim.targets, QUEUED_TARGET_COLOR)
                if sim.current_target is not None:
                    self._fill_tiles([sim.current_target], TARGET_COLOR)
            self._draw_smooth_fov(sim, sim.terrain)
            if self.views["route"]:
                self._draw_route(sim)
            if sim.mission_summary is not None:
                self._draw_traveled_path(sim.mission_summary["traveled_path"])
            self._draw_objects(sim.mission)
            self._draw_drone(sim)

        self._draw_select(selecting, select_end)
        if self.hovered is not None:
            pygame.draw.rect(self.screen, HOVER_COLOR, self.tile_rect(self.hovered), 1)

        self.panel.draw(self.screen, None if lkp else sim.status(), self.fps, sim.paused,
                        self.show_hidden_objects, self.views, self.mouse_pos, waiting_for_lkp=lkp,
                        mission_summary=sim.mission_summary,
                        person=None if lkp else sim.person_label(),
                        elapsed_hours=None if lkp else sim.hours_since_seen,
                        setup_person_type=sim.person_type if lkp else None,
                        elapsed_minutes=sim.elapsed_minutes if lkp else None)

    # --- Map picture (cached) ---

    def _get_backdrop(self, terrain) -> pygame.Surface:
        """Panel, satellite map, and tint and contour layers, combined once and reused every frame."""
        satellite_key = (id(terrain), terrain.version, id(terrain.terrain), self.tile_w)
        if satellite_key != self._satellite_key:
            same_map = self._satellite_key is not None and self._satellite_key[:3] == satellite_key[:3]
            settling = same_map and time.perf_counter() - self._resized_at < RESIZE_SETTLE
            if settling or not self._paint_satellite(terrain, satellite_key):
                return self._placeholder_backdrop(stretch_old=same_map)

        tint = None
        if self.views["elevation"]:
            tint = "elevation"
        elif self.views["probability"] and self.probability_map is not None:
            tint = "probability"
        key = (satellite_key, tint, id(self.probability_map), self.views["contours"], self.screen.get_size())
        if key != self._backdrop_key:
            backdrop = pygame.Surface(self.screen.get_size()).convert()
            self.panel.draw_static(backdrop)
            self._draw_surround(backdrop)
            backdrop.blit(self._satellite, self.map_rect.topleft)
            if tint == "elevation":
                low, high = config.MIN_ELEVATION, config.MAX_ELEVATION
                backdrop.blit(self._tint_layer(terrain.elevation, lambda e: (e - low) / (high - low)),
                              self.map_rect.topleft)
            elif tint == "probability":
                p_max = self.p_max or 1.0
                backdrop.blit(self._tint_layer(self.probability_map, lambda p: p / p_max),
                              self.map_rect.topleft)
            if self.views["contours"]:
                backdrop.blit(self._contours, self.map_rect.topleft)
            self.panel.draw_shadow(backdrop)
            self._backdrop = backdrop
            self._backdrop_key = key
        return self._backdrop

    def _paint_satellite(self, terrain, key) -> bool:
        """
        Make the satellite picture for key. Returns False if it is still being
        painted on the worker thread (try again next frame).
        """
        if self._painter is None:
            result = paint_map(terrain.terrain, terrain.elevation, terrain.moisture,
                               self.tile_w, terrain.texture_seed)
        else:
            if self._pending is None or self._pending[0] != key:
                snapshot = (np.array(terrain.terrain), np.array(terrain.elevation),
                            np.array(terrain.moisture), self.tile_w, terrain.texture_seed)
                self._pending = (key, self._painter.submit(paint_map, *snapshot))
            if not self._pending[1].done():
                return False
            result = self._pending[1].result()
            self._pending = None

        rgb, alpha = result
        self._satellite = pygame.surfarray.make_surface(rgb.swapaxes(0, 1)).convert()
        self._contours = pygame.Surface(self._satellite.get_size(), pygame.SRCALPHA)
        self._contours.fill(satellite.CONTOUR_COLOR)
        pygame.surfarray.pixels_alpha(self._contours)[:] = alpha.swapaxes(0, 1)
        self._satellite_key = key
        self._backdrop_key = None
        return True

    def _placeholder_backdrop(self, stretch_old: bool) -> pygame.Surface:
        """
        Shown while the map is being painted: the old picture stretched to the
        new size (after a resize), or "Loading map" (for a new map).
        """
        backdrop = pygame.Surface(self.screen.get_size()).convert()
        self.panel.draw_static(backdrop)
        if stretch_old and self._satellite is not None:
            self._draw_surround(backdrop)
            backdrop.blit(pygame.transform.scale(self._satellite, self.map_rect.size), self.map_rect.topleft)
        else:
            label = self.loading_font.render("Loading map…", True, (189, 193, 198))
            backdrop.blit(label, label.get_rect(center=self.map_rect.center))
        self.panel.draw_shadow(backdrop)
        self._backdrop_key = None
        return backdrop

    def _draw_surround(self, backdrop: pygame.Surface):
        """
        When the window isn't the map's shape (fullscreen, maximized, or resized), fill
        the space around the map with a blurred, dimmed copy of the map instead of
        leaving empty bars. Blurring a shrunken copy and enlarging it is fast and soft.
        Painted into the backdrop, so it costs nothing per frame.
        """
        area = self.map_area
        if self.map_rect.contains(area):
            return
        small = (max(2, self.map_rect.width // SURROUND_SHRINK), max(2, self.map_rect.height // SURROUND_SHRINK))
        blurred = pygame.transform.smoothscale(self._satellite, small)
        if hasattr(pygame.transform, "gaussian_blur"):          # pygame-ce; plain pygame skips this step
            blurred = pygame.transform.gaussian_blur(blurred, SURROUND_BLUR)
        # Enlarge until it covers the whole area, keeping the map's proportions.
        grow = max(area.width / self.map_rect.width, area.height / self.map_rect.height)
        cover = pygame.Rect(0, 0, math.ceil(self.map_rect.width * grow), math.ceil(self.map_rect.height * grow))
        cover.center = area.center
        blurred = pygame.transform.smoothscale(blurred, cover.size)
        blurred.fill((SURROUND_DIM,) * 3, special_flags=pygame.BLEND_RGB_MULT)
        backdrop.set_clip(area)
        backdrop.blit(blurred, cover.topleft)
        pygame.draw.rect(backdrop, (0, 0, 0), self.map_rect.inflate(2, 2), 1)   # thin edge around the map
        backdrop.set_clip(None)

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

    def _draw_searched(self, cells):
        """
        Shade the tiles the camera has covered as one smooth area with soft, rounded
        edges instead of tile squares. The picture only changes when a tile is added
        (or the window is resized), so it is cached between frames.
        """
        if not cells:
            return
        key = (len(cells), self.map_rect.size)
        cached_key, picture = self._searched_cache
        if cached_key != key:
            d = SEARCHED_DETAIL
            mask = np.zeros((self.map_width, self.map_height), dtype=np.uint8)   # [x, y], like surfarray
            xs, ys = zip(*cells)
            mask[list(xs), list(ys)] = FILL_ALPHA
            small = pygame.Surface((self.map_width * d, self.map_height * d), pygame.SRCALPHA)
            small.fill((*VISITED_COLOR, 0))
            alpha = pygame.surfarray.pixels_alpha(small)
            alpha[:] = np.repeat(np.repeat(mask, d, axis=0), d, axis=1)
            del alpha                                    # unlock the surface
            if hasattr(pygame.transform, "gaussian_blur"):   # pygame-ce
                small = pygame.transform.gaussian_blur(small, SEARCHED_SOFTNESS)
            else:                                        # plain pygame: shrink and enlarge to soften
                small = pygame.transform.smoothscale(small, (self.map_width * 2, self.map_height * 2))
            picture = pygame.transform.smoothscale(small, self.map_rect.size)
            self._searched_cache = (key, picture)
        self.screen.blit(picture, self.map_rect.topleft)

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
        pygame.draw.rect(self.screen, WHITE, box.inflate(2 * self.line_w, 2 * self.line_w), self.line_w)
        pygame.draw.rect(self.screen, SELECT_COLOR, box, 2 * self.line_w)

    def _draw_smooth_fov(self, sim, terrain):
        """
        Shade the view cone from the drone's drawn position and angle, so it glides and
        turns with the drone. The cone is a smooth shape with clean edges (not tile
        squares), worked out at CONE_DETAIL points per tile. Each point eases toward its
        target (quick to light up, slow to fade, leaving a soft trail), and the beam dims
        toward its far end. Drawing only: scanning still uses mission.last_fov.
        """
        d = CONE_DETAIL
        shape = (terrain.height * d, terrain.width * d)
        if self.cone_shade is None or self.cone_shade.shape != shape:
            self.cone_shade = np.zeros(shape)

        pos = sim.drone_draw_pos()
        reach = 7                                       # cone depth plus a margin, in tiles
        left, top = max(0, int(pos[0]) - reach), max(0, int(pos[1]) - reach)
        right = min(terrain.width, int(pos[0]) + reach + 2)
        bottom = min(terrain.height, int(pos[1]) + reach + 2)
        target = np.zeros(shape)
        target[top * d:bottom * d, left * d:right * d] = cone_field(
            pos, sim.drone.angle, left, top, right - left, bottom - top, d)

        shade = fade_field(self.cone_shade, target, self.frame_dt)
        shade[shade < 0.004] = 0.0
        self.cone_shade = shade

        rows = np.flatnonzero(shade.any(axis=1))
        cols = np.flatnonzero(shade.any(axis=0))
        if not len(rows):
            return
        # Whole tiles around the lit area, so the picture lines up with the map.
        t0, t1 = rows[0] // d, rows[-1] // d + 1
        l0, l1 = cols[0] // d, cols[-1] // d + 1
        block = shade[t0 * d:t1 * d, l0 * d:l1 * d]
        picture = pygame.Surface((block.shape[1], block.shape[0]), pygame.SRCALPHA)
        picture.fill((*FOV_COLOR[:3], 0))
        alpha = pygame.surfarray.pixels_alpha(picture)
        alpha[:] = np.round(block.T * FOV_COLOR[3]).astype(np.uint8)
        del alpha                                       # unlock the surface
        corner = self.tile_rect((l0, t0)).topleft
        size = (round((l1 - l0) * self.tile_w), round((t1 - t0) * self.tile_h))
        self.screen.blit(pygame.transform.smoothscale(picture, size), corner)

    def _draw_route(self, sim):
        """The drone's planned A* route, Google Maps style: blue with a light edge, ending in a pin."""
        route = sim.drone.route
        if route is None or not route.path:
            return
        points = [self.tile_center(sim.drone_draw_pos())]
        points += [self.tile_center(cell) for cell in route.path[1:]]

        # Round off only the ends and the turns; straight runs need no joints.
        turns = [points[0], points[-1]]
        for a, b, c in zip(points, points[1:], points[2:]):
            if (b[0] - a[0]) * (c[1] - b[1]) != (b[1] - a[1]) * (c[0] - b[0]):
                turns.append(b)
        casing = self.route_w + 2 * self.line_w
        for color, width in ((ROUTE_CASING, casing), (ROUTE_COLOR, self.route_w)):
            if len(points) > 1:
                pygame.draw.lines(self.screen, color, False, points, width)
            for point in turns:
                pygame.draw.circle(self.screen, color, point, (width - 1) / 2)
        self._draw_pin(self.tile_center(route.goal))

    def _draw_traveled_path(self, traveled_path):
        """Draw the complete frozen mission route with the viewmode-six route style."""
        if len(traveled_path) < 2:
            return
        points = [self.tile_center(cell) for cell in traveled_path]
        turns = [points[0], points[-1]]
        for a, b, c in zip(points, points[1:], points[2:]):
            if (b[0] - a[0]) * (c[1] - b[1]) != (b[1] - a[1]) * (c[0] - b[0]):
                turns.append(b)
        casing = self.route_w + 2 * self.line_w
        for color, width in ((ROUTE_CASING, casing), (ROUTE_COLOR, self.route_w)):
            pygame.draw.lines(self.screen, color, False, points, width)
            for point in turns:
                pygame.draw.circle(self.screen, color, point, (width - 1) / 2)

    def _draw_pin(self, point: tuple):
        """Red map pin whose tip sits on point."""
        x, y = point
        r = max(4.0, self.tile_w * 0.45)
        head = (x, y - 2.2 * r)
        shadow = pygame.Rect(0, 0, round(r * 1.4), round(r * 0.6))
        shadow.center = (round(x), round(y))
        pygame.draw.ellipse(self.screen, (0, 0, 0), shadow)
        pygame.draw.polygon(self.screen, GOOGLE_RED, [(x - r * 0.8, head[1] + r * 0.55),
                                                      (x + r * 0.8, head[1] + r * 0.55), (x, y)])
        aa_circle(self.screen, GOOGLE_RED, head, r)
        aa_circle(self.screen, PIN_DOT, head, r * 0.38)

    def _draw_objects(self, mission):
        """
        Draw objects by what the drone knows about them:
          not seen yet  -> faint "?" (only with "Show hidden" on)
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
        """
        Draw the drone turned to face its heading, with a heading marker. Its shadow
        falls farther away the higher the drone is above the ground.
        """
        center = self.tile_center(sim.drone_draw_pos())
        image, shadow = self._rotated_drone(sim.drone.angle)
        height = sim.drone.height_above_ground / config.CRUISE_HEIGHT
        reach = max(0.5, min(height, 3.0)) * self.tile_w / satellite.REFERENCE_TILE_PX
        self.screen.blit(shadow, (center[0] - shadow.get_width() / 2 + SHADOW_OFFSET[0] * reach,
                                  center[1] - shadow.get_height() / 2 + SHADOW_OFFSET[1] * reach))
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
        Small triangle just outside the drone, pointing the way it faces.
        The drone image looks almost the same from every side, so the marker
        makes the direction clear.
        """
        a = math.radians(angle)
        dx, dy = math.cos(a), -math.sin(a)          # screen y grows downward
        r = self.drone_radius + 2
        size = max(3.0, self.tile_w * 0.25)
        tip = (center[0] + dx * (r + size), center[1] + dy * (r + size))
        base = (center[0] + dx * r, center[1] + dy * r)
        side = (-dy * size * 0.75, dx * size * 0.75)    # perpendicular to the direction
        points = [tip, (base[0] + side[0], base[1] + side[1]), (base[0] - side[0], base[1] - side[1])]
        pygame.draw.polygon(self.screen, GOOGLE_BLUE, points)
        pygame.draw.polygon(self.screen, WHITE, points, self.line_w)
