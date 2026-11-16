"""
Pygame drawing for the simulation. Reads simulation state; never changes it.

Tiles are drawn in an angled view: each row is half a tile image tall, so
rows overlap and the tile images look like raised blocks.
"""

import os
import math
import pygame
import config
from motion import cone_weights, fade_toward, beam_brightness
from target_identifier import TREE, MOUNTAIN, BIG_MOUNTAIN, BIG_MOUNTAIN_PART,WATER,SAND,EMPTY,MOUNTAIN_TOP

IMAGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")

# OBJECT_COLORS = {
#     "PERSON": (220, 50, 50),
#     "ANIMAL": (240, 150, 40),
#     "ROCK":   (140, 140, 140),
# }
UNKNOWN_COLOR = (250, 220, 60)
FOUND_COLOR = (255, 255, 255)
TEXT_COLOR = (50, 50, 50)
FOV_COLOR = (80, 160, 255, 70) 
FONT_SIZE = 18
SELECT_COLOR = (0, 255, 0, 70)
TARGET_COLOR = (255, 0, 0, 70)
VISITED_COLOR = (255, 255, 255, 70)
QUEUED_TARGET_COLOR = (255, 255, 0, 70)
CONTOUR_COLOR = (40, 40, 40)
HEADING_COLOR = (255, 90, 20)   # marker showing which way the drone faces
DRONE_IMAGE_FACING = 90         # direction the drone image faces as drawn (90 = north): its wide side is the front
DRONE_WIDTH_TILES = 1.6         # drone image width, in tiles; height keeps the image's own proportions
ROTATION_STEP = 5               # rotated drone images are cached every 5 degrees
FOV_SHADE_LEVELS = 32           # shades between transparent and full FOV_COLOR


def load_image(name: str, size: tuple, alpha: bool = True) -> pygame.Surface:
    image = pygame.image.load(os.path.join(IMAGE_DIR, name))
    image = image.convert_alpha() if alpha else image.convert()
    return pygame.transform.scale(image, size)

def load_image_tall(name: str, size: tuple, alpha: bool = True) -> pygame.Surface:
    image = pygame.image.load(os.path.join(IMAGE_DIR, name))
    image = image.convert_alpha() if alpha else image.convert()
    return pygame.transform.scale(image, (size[0],size[1]*3))


class Renderer:
    def __init__(self, screen: pygame.Surface, map_width: int, map_height: int, sidebar_width: int):
        self.screen = screen
        self.map_width = map_width
        self.map_height = map_height
        self.sidebar_width = sidebar_width
        self.probabilty_map = None
        self.p_max = None
        self.map_x_offset = sidebar_width
        self.show_hidden_objects = True # Debugging hidden objects (used to be final)
        
        # view mode toggles:
        #   0:Topographic gradient 
        #   1:Physical elevation
        #   2:Current Target backlog
        #   3:Visted tiles
        self.view_modes=[False,True,False,False,False]

        self.tile_w = (screen.get_width() - sidebar_width) // map_width
        self.tile_h = int((screen.get_height()*0.9) / ((map_height + 1) * 0.5))
        self.row_h = self.tile_h / 2
        self.buffer = screen.get_height()*0.05
        self.terrain = None   # set in draw(), used to map clicks onto raised tiles

        # Hovered tiles rise up, then sink back when the mouse leaves.
        self.hover_max = self.tile_w / 5      # pixels
        self.hover_speed = self.tile_w * 0.4  # pixels per second
        self.lift = [[0.0] * map_width for _ in range(map_height)]

        tile_size = (self.tile_w, self.tile_h)
        self.background = load_image("background.jpg", screen.get_size(), alpha=False)
        self.base = load_image_tall("tall/base_tile.png", tile_size)
        self.tree = load_image_tall("tall/tree_tile.png", tile_size)
        self.mountain = load_image_tall("tall/mountain_tile.png", tile_size)
        self.sand = load_image_tall("tall/sand_tile.png", tile_size)
        self.water = load_image_tall("tall/water_tile.png", tile_size)
        self.mountain_top = load_image_tall("tall/mountain_top_tile.png", tile_size)

        self.animal = load_image("animal.png", (self.tile_w * 2, self.tile_h))
        self.rock = load_image("rock.png", (self.tile_w * 2, self.tile_h))
        self.missing_person = load_image("missing_person.png", tile_size)
        self.question_op = load_image("question.png", tile_size)
        self.question_tp = load_image("question.png", tile_size)
        self.question_tp.set_alpha(160) # partially transparent

        self.obj_images = {
            "PERSON": self.missing_person,
            "ANIMAL": self.animal,
            "ROCK": self.rock
        }

        self.big_mountain = load_image("fancy/mountain_tile.png", (self.tile_w * 2, self.tile_h * 2))
        raw_drone = pygame.image.load(os.path.join(IMAGE_DIR, "drone.png"))
        drone_w = self.tile_w * DRONE_WIDTH_TILES
        drone_h = drone_w * raw_drone.get_height() / raw_drone.get_width()   # keep proportions
        self.drone = load_image("drone.png", (drone_w, drone_h))
        self.rotated_drones = {}   # angle -> rotated drone image, filled as needed
        # View cone shades from transparent to full FOV_COLOR (32 levels, so fades look smooth).
        self.fov_shades = []
        for level in range(FOV_SHADE_LEVELS):
            shade = pygame.Surface((self.tile_w, int(self.row_h)), pygame.SRCALPHA)
            shade.fill((*FOV_COLOR[:3], round(FOV_COLOR[3] * level / (FOV_SHADE_LEVELS - 1))))
            self.fov_shades.append(shade)
        self.cone_alpha = {}   # tile -> current cone shade (0 to 1), eased over time
        self.frame_dt = 0.0    # seconds since the last frame, set in update()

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

        self.empty = pygame.Surface((self.tile_w, int(self.row_h)), pygame.SRCALPHA)

        self.fov_tile = pygame.Surface((self.tile_w, int(self.row_h)), pygame.SRCALPHA)
        self.fov_tile.fill(FOV_COLOR)

        self.select_tile = pygame.Surface((self.tile_w, int(self.row_h)), pygame.SRCALPHA)
        self.select_tile.fill(SELECT_COLOR)

        self._tint_cache = {}   # (id(image), elevation) -> tinted copy of image

        # PBI-10: we draw the map one time and save the picture here
        self._terrain_cache = None
        self._terrain_cache_key = None
        self.lifted_columns = set()   # columns where the mouse is lifting a tile
        self.fps = 0.0                # game.py puts the FPS here so we can show it

    # --- Coordinates ---

    def tile_top(self, pos: tuple, terrain, use_lift: bool = True) -> float:
        """Screen y of a tile's top edge. Every layer uses this so they line up."""
        x, y = pos
        lift = self.lift[y][x] if use_lift else 0
        return y * self.row_h - (terrain.elevation[y][x] if self.view_modes[1] else 0) - lift + self.buffer

    def screen_to_tile(self, screen_pos: tuple):
        """Return the (x, y) tile under a screen position, or None if off the map."""
        if screen_pos[0] < self.map_x_offset:
            return None
        x = int((screen_pos[0] - self.map_x_offset) // self.tile_w)
        if not 0 <= x < self.map_width:
            return None
        if self.terrain is None:
            y = int((screen_pos[1] - self.buffer) // self.row_h)
            return (x, y) if 0 <= y < self.map_height else None
        # Rows lower on screen are drawn on top, so check from the bottom up.
        for y in range(self.map_height - 1, -1, -1):
            top = self.tile_top((x, y), self.terrain)
            if top <= screen_pos[1] < top + self.row_h:
                return (x, y)
        return None

    def tile_center(self, pos: tuple, terrain) -> tuple:
        """Screen position for the middle of a tile's top face."""
        x, _ = pos
        return (int(self.map_x_offset + (x + 0.5) * self.tile_w), int(self.tile_top(pos, terrain) + self.row_h / 2))

    # --- Animation ---

    def update(self, dt: float, mouse_pos: tuple):
        """Advance the hover animation by dt seconds."""
        self.frame_dt = dt
        hovered = self.screen_to_tile(mouse_pos)
        step = self.hover_speed * dt
        self.lifted_columns = set()
        for y, row in enumerate(self.lift):
            for x, lift in enumerate(row):
                if (x, y) == hovered:
                    row[x] = min(lift + step, self.hover_max)
                else:
                    row[x] = max(lift - step, 0.0)
                if row[x] > 0:
                    self.lifted_columns.add(x)

    # --- Drawing ---

    def draw(self, sim,selecting,select_end,lkp=False):
        self.terrain = sim.terrain
        self._draw_terrain_cached(sim.terrain)
        if sim.mission:
            self._draw_objects(sim.mission, sim.terrain)
            self._draw_drone(sim, sim.terrain)
            self._draw_smooth_fov(sim, sim.terrain)
        
        self._draw_sidebar()
        self._draw_buttons(sim.paused)

        # Values are for mission status, location, % map searched, and speed.
        if not lkp:
            self._draw_status(*sim.status())
        else:
            self._draw_status('Click Last Known Position',None, None, None)

        if self.view_modes[2] and sim.targets:
            self._draw_blank_tile(sim.targets,sim.terrain,QUEUED_TARGET_COLOR)
            if sim.current_target is not None:
                self._draw_blank_tile([sim.current_target],sim.terrain, TARGET_COLOR)
        if self.view_modes[3] and sim.mission:
            self._draw_blank_tile(list(sim.mission.searched), self.terrain, VISITED_COLOR)
        self._draw_select(selecting,select_end,sim.terrain)


    def _draw_select(self,selecting,select_end,terrain):
        if selecting is None:
            return
        (sx,sy) = selecting
        (ex,ey) = select_end
        if sy > ey:
            sy,ey = ey,sy
        if sx > ex:
            sx,ex = ex,sx
        self._draw_blank_tile([(x,y) for x in range(sx,ex+1) for y in range(sy,ey+1)],terrain,SELECT_COLOR)
        # for x in range(sx,ex+1):
        #     for y in range(sy,ey+1):
        #         self.screen.blit(self.select_tile, (x * self.tile_w, (self.row_h*0.5)+self.tile_top((x, y), terrain)))
        

    def _get_elevation_color(self, val,sharpness):
        
        # if upper_bound == lower_bound:
        #     return  pygame.Color(0, 255, 0)
            
        # 1. Normalize and clamp between 0.0 and 1.0
        pct = val
        
        # 2. Make it Dramatic: Apply a contrast S-curve (Sigmoid-ish)
        # This accelerates the transition away from the center, creating steeper color contrast
        if pct < 0.5:
            pct = 0.5 * math.pow(pct * 2, sharpness)
        else:
            pct = 1.0 - 0.5 * math.pow((1.0 - pct) * 2, sharpness)
            
        # 3. Map to 4 color segments: Blue -> Cyan -> Green -> Yellow -> Red
        # Multiply by 4 because we have 4 transitions
        scaled_pct = pct * 4.0
        segment = int(scaled_pct)
        f = scaled_pct - segment  # Fractional part within the segment
        
        if segment >= 4:  # Edge case cap at 1.0
            return pygame.Color(255, 0, 0)
            
        if segment == 0:    # Blue to Cyan (0, 0, 255) -> (0, 255, 255)
            r = 0
            g = int(255 * f)
            b = 255
        elif segment == 1:  # Cyan to Green (0, 255, 255) -> (0, 255, 0)
            r = 0
            g = 255
            b = int(255 * (1.0 - f))
        elif segment == 2:  # Green to Yellow (0, 255, 0) -> (255, 255, 0)
            r = int(255 * f)
            g = 255
            b = 0
        else:               # Yellow to Red (255, 255, 0) -> (255, 0, 0)
            r = 255
            g = int(255 * (1.0 - f))
            b = 0

        return pygame.Color(r,g,b)


    def _height_overlay(self, image, elevation, sharpness=1.5):
        # Tinting is slow, so each (image, elevation) pair is only tinted once.
        elevation = max(config.MIN_ELEVATION, min(config.MAX_ELEVATION, elevation))
        norm_elv =  round((elevation - config.MIN_ELEVATION) / (config.MAX_ELEVATION - config.MIN_ELEVATION),3)
        key = (id(image), norm_elv)
        if key not in self._tint_cache:
            self._tint_cache[key] = self._tint_img(image, norm_elv, sharpness)
        return self._tint_cache[key]

    def _probability_overlay(self, image, prob, sharpness=1.5):
            # Tinting is slow, so each (image, elevation) pair is only tinted once.
            prob =  round(prob / self.p_max,3)
            key = (id(image), prob)
            if key not in self._tint_cache:
                self._tint_cache[key] = self._tint_img(image, prob, sharpness)
            return self._tint_cache[key]

    def _tint_img(self, image, elevation, sharpness):
        tinted_image = image.copy()
        # filter_color = pygame.Color(0, 0, 255,intensity)
        # if elevation >= 40:
        #     filter_color = pygame.Color(255,0,0,intensity)
        # elif elevation >= 30:
        #     filter_color = pygame.Color(255,145,0,intensity)
        # elif elevation >= 10:
        #     filter_color = pygame.Color(255,255,0,intensity)
        # elif elevation >= -10:
        #     filter_color = pygame.Color(0,255,0,intensity)
        filter_color = self._get_elevation_color(elevation,sharpness)
    # 2. Create the color tint layer and set its alpha (transparency)
        ratio = 0.3
        filter_color[0] = int(filter_color[0] + (255 - filter_color[0]) * ratio)
        filter_color[1] = int(filter_color[1] + (255 - filter_color[1]) * ratio)
        filter_color[2] = int(filter_color[2] + (255 - filter_color[2]) * ratio)
        
        tinted_image.fill(filter_color, special_flags=pygame.BLEND_RGBA_MULT)
    
        
        return tinted_image

    def _draw_terrain_cached(self, terrain):
        """Draw the map one time and reuse it. Draw it again only when something changes."""
        # The key changes when you press Space for a new map
        # It also changes when you press 1 or 2 to change the look
        key = (id(terrain), id(terrain.terrain), id(terrain.elevation),
               self.view_modes[0], self.view_modes[1],self.view_modes[4])
        if key != self._terrain_cache_key:
            cache = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
            cache.blit(self.background, (0, 0))
            self._draw_terrain(terrain, cache, use_lift=False)
            self._terrain_cache = cache
            self._terrain_cache_key = key

        old_clip = self.screen.get_clip()
        
        self.screen.set_clip(None)
        self.screen.blit(self._terrain_cache, (0, 0))

        # A tile goes up when the mouse is on it
        # The saved picture does not have that so we draw that column again
        # We also draw the column on the left because big mountains are two tiles wide
        for x in self.lifted_columns:
            strip = pygame.Rect(self.map_x_offset + x * self.tile_w, 0, self.tile_w, self.screen.get_height())
            self.screen.set_clip(strip)
            self.screen.blit(self.background, strip.topleft, strip)
            self._draw_terrain(terrain, self.screen, use_lift=True, columns=(x - 1, x))
        self.screen.set_clip(old_clip)

    def _draw_terrain(self, terrain, surface, use_lift=True, columns=None):
        cols = range(terrain.width) if columns is None else [c for c in columns if 0 <= c < terrain.width]
        prob = self.probabilty_map is not None
        codes = {TREE:self.tree,MOUNTAIN:self.mountain,MOUNTAIN_TOP:self.mountain_top,EMPTY:self.base,SAND:self.sand,WATER:self.water}
        for y in range(terrain.height):
            for x in cols:
                code = terrain.terrain[y][x]
                left = self.map_x_offset + x * self.tile_w
                top = self.tile_top((x, y), terrain, use_lift)
                img = codes[code]
                if self.view_modes[0]:
                    img = self._height_overlay(img, terrain.elevation[y][x])
                if self.view_modes[4]:
                    if prob:
                        img = self._probability_overlay(img, self.probabilty_map[y][x])
                surface.blit(img, (left, top))

                # if code == TREE:
                #     surface.blit(self._height_overlaw(self.tree, terrain.elevation[y][x])
                #             if self.view_modes[0] else self.tree, (left, top))
                # elif code == MOUNTAIN:
                #         surface.blit(self._height_overlaw(self.mountain, terrain.elevation[y][x])
                #                         if self.view_modes[0] else self.mountain, (left, top))
                # elif code == BIG_MOUNTAIN:
                #     surface.blit(self.big_mountain, (left, top - self.tile_h / 4))
                # elif code == BIG_MOUNTAIN_PART:
                #     pass   # covered by the BIG_MOUNTAIN image
                # elif code == WATER:
                #     surface.blit(self._height_overlaw(self.water, terrain.elevation[y][x])
                #                     if self.view_modes[0] else self.water, (left, top))
                # elif code == SAND:
                #     surface.blit(self._height_overlaw(self.sand, terrain.elevation[y][x])
                #                     if self.view_modes[0] else self.sand, (left, top))
                # else:
                #     surface.blit(self._height_overlaw(self.base, terrain.elevation[y][x])
                #                     if self.view_modes[0] else self.base, (left, top))
                
                # if terrain.contours[y][x]:
                #     mid = top + self.row_h / 2
                #     pygame.draw.line(surface, CONTOUR_COLOR,
                #                      (left, mid), (left + self.tile_w, mid), 2)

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
            x, y = cell
            shade = self.fov_shades[round(alpha * top_level)]
            self.screen.blit(shade, (self.map_x_offset + x * self.tile_w, (self.row_h*0.5)+self.tile_top(cell, terrain)))

    def _draw_fov(self, cells, terrain):
        """Shade the tiles in the drone's current view cone."""
        if not cells:
            return

        for (x, y) in cells:
            self.screen.blit(self.fov_tile, (self.map_x_offset + x * self.tile_w, self.tile_top((x, y), terrain)))

    def _draw_blank_tile(self, cells, terrain,color):
        """Shade tiles with a see-through color, lined up with the FOV and clicks."""
        if not cells:
            return
        t = self.empty
        t.fill(color)
        for (x, y) in cells:
            self.screen.blit(t, (self.map_x_offset + x * self.tile_w, (self.row_h*0.5)+self.tile_top((x, y), terrain)))

    def _draw_objects(self, mission, terrain):
        """
        Draw objects by what the drone knows about them:
          not seen yet  -> faint outline (only if SHOW_HIDDEN_OBJECTS)
          seen, unclear -> yellow
          identified    -> its own color
        """
        for pos, obj_type in mission.objects.items():
            center = self.tile_center(pos, terrain)
            known = mission.known.get(pos)

            if known is None:
                if self.show_hidden_objects:
                    self.screen.blit(self.question_tp, (center[0] - self.question_tp.get_width() // 2, center[1] - self.question_tp.get_height()))
            elif known == "UNKNOWN":
                self.screen.blit(self.question_op, (center[0] - self.question_op.get_width() // 2, center[1] - self.question_op.get_height()))
            else:
                self.screen.blit(self.obj_images[obj_type], (center[0] - self.obj_images[obj_type].get_width() // 2, center[1] - self.obj_images[obj_type].get_height() // 2))

    def _draw_drone(self, sim, terrain):
        """Draw the drone between two tiles, turned to face its heading."""
        start, end, t = sim.drone_visual()
        x = start[0] + (end[0] - start[0]) * t
        top = self.tile_top(start, terrain) + (self.tile_top(end, terrain) - self.tile_top(start, terrain)) * t
        center = (self.map_x_offset + (x + 0.5) * self.tile_w, top + self.row_h / 2)   # middle of the tile

        image = self._rotated_drone(sim.drone.angle)
        self.screen.blit(image, (center[0] - image.get_width() / 2, center[1] - image.get_height() / 2))
        self._draw_heading_marker(center, sim.drone.angle)

    def _rotated_drone(self, angle: float) -> pygame.Surface:
        """
        The drone image turned to face angle (degrees, counterclockwise from east).
        Rotations are rounded to ROTATION_STEP and cached, so each angle is only
        rotated once instead of every frame.
        """
        key = int(round(angle / ROTATION_STEP)) * ROTATION_STEP % 360
        if key not in self.rotated_drones:
            self.rotated_drones[key] = pygame.transform.rotate(self.drone, key - DRONE_IMAGE_FACING)
        return self.rotated_drones[key]

    def _draw_heading_marker(self, center: tuple, angle: float):
        """
        Small triangle orbiting the drone, pointing the way it faces.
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
        rx = ry = front + 2   # just in front of the drone
        tip = (center[0] + dx * (rx + 3), center[1] + dy * (ry + 3))
        base = (center[0] + dx * (rx - 2), center[1] + dy * (ry - 2))
        half = max(2.0, self.tile_w * 0.18)
        side = (-dy * half, dx * half)              # perpendicular to the direction
        points = [tip,
                  (base[0] + side[0], base[1] + side[1]),
                  (base[0] - side[0], base[1] - side[1])]
        pygame.draw.polygon(self.screen, HEADING_COLOR, points)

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
        # pygame.draw.rect(self.screen, (0, 0, 0), pygame.Rect(25, 25, 200, self.screen.get_height() - self.button_dimensions[1]))
        # pygame.draw.rect(self.screen, (165, 225, 190), pygame.Rect(35, 35, 180, self.screen.get_height() - self.button_dimensions[1] - 20))
        
    def toggle_debug(self):
        self.show_hidden_objects = not (self.show_hidden_objects)