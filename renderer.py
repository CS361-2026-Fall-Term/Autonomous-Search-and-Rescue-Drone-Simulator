"""
Pygame drawing for the simulation. Reads simulation state; never changes it.

Tiles are drawn in an angled view: each row is half a tile image tall, so
rows overlap and the tile images look like raised blocks.
"""

import os

import pygame

from target_identifier import TREE, MOUNTAIN, BIG_MOUNTAIN, BIG_MOUNTAIN_PART

IMAGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")

OBJECT_COLORS = {
    "PERSON": (220, 50, 50),
    "ANIMAL": (240, 150, 40),
    "ROCK":   (140, 140, 140),
}
UNKNOWN_COLOR = (250, 220, 60)
FOUND_COLOR = (255, 255, 255)
TEXT_COLOR = (255, 255, 255)
FOV_COLOR = (80, 160, 255, 70)
SHOW_HIDDEN_OBJECTS = True   # draw not-yet-seen objects faintly (for debugging/demo)


def load_image(name: str, size: tuple, alpha: bool = True) -> pygame.Surface:
    image = pygame.image.load(os.path.join(IMAGE_DIR, name))
    image = image.convert_alpha() if alpha else image.convert()
    return pygame.transform.scale(image, size)


class Renderer:
    def __init__(self, screen: pygame.Surface, map_width: int, map_height: int):
        self.screen = screen
        self.map_width = map_width
        self.map_height = map_height

        self.tile_w = screen.get_width() // map_width
        self.tile_h = int(screen.get_height() / ((map_height + 1) * 0.5))
        self.row_h = self.tile_h / 2

        # Hovered tiles rise up, then sink back when the mouse leaves.
        self.hover_max = self.tile_w / 5      # pixels
        self.hover_speed = self.tile_w * 0.4  # pixels per second
        self.lift = [[0.0] * map_width for _ in range(map_height)]

        tile_size = (self.tile_w, self.tile_h)
        self.background = load_image("background.jpg", screen.get_size(), alpha=False)
        self.base = load_image("base_tile_p.png", tile_size)
        self.tree = load_image("tree_tile_p.png", tile_size)
        self.mountain = load_image("mountain_tile_p.png", tile_size)
        self.big_mountain = load_image("mountain_tile_p.png", (self.tile_w * 2, self.tile_h * 2))
        self.drone = load_image("drone.png", (self.tile_w / 1.5, self.tile_h / 1.5))

        self.font = pygame.font.SysFont(None, 24)
        self.fov_tile = pygame.Surface((self.tile_w, int(self.row_h)), pygame.SRCALPHA)
        self.fov_tile.fill(FOV_COLOR)

    # --- Coordinates ---

    def screen_to_tile(self, screen_pos: tuple):
        """Return the (x, y) tile under a screen position, or None if off the map."""
        x = int(screen_pos[0] // self.tile_w)
        y = int(screen_pos[1] // self.row_h)
        if 0 <= x < self.map_width and 0 <= y < self.map_height:
            return (x, y)
        return None

    def tile_center(self, pos: tuple) -> tuple:
        """Screen position for the middle of a tile."""
        x, y = pos
        return (int((x + 0.5) * self.tile_w), int((y + 0.5) * self.row_h))

    # --- Animation ---

    def update(self, dt: float, mouse_pos: tuple):
        """Advance the hover animation by dt seconds."""
        hovered = self.screen_to_tile(mouse_pos)
        step = self.hover_speed * dt
        for y, row in enumerate(self.lift):
            for x, lift in enumerate(row):
                if (x, y) == hovered:
                    row[x] = min(lift + step, self.hover_max)
                else:
                    row[x] = max(lift - step, 0.0)

    # --- Drawing ---

    def draw(self, sim):
        self.screen.blit(self.background, (0, 0))
        self._draw_terrain(sim.terrain)
        self._draw_fov(sim.mission.last_fov)
        self._draw_objects(sim.mission)
        self._draw_drone(sim.drone)
        self._draw_status(sim.status())

    def _draw_terrain(self, terrain):
        for y in range(terrain.height):
            for x in range(terrain.width):
                code = terrain.terrain[y][x]
                left = x * self.tile_w
                top = y * self.row_h - terrain.elevation[y][x] - self.lift[y][x]

                if code == TREE:
                    self.screen.blit(self.tree, (left, top))
                elif code == MOUNTAIN:
                    self.screen.blit(self.mountain, (left, top))
                elif code == BIG_MOUNTAIN:
                    self.screen.blit(self.big_mountain, (left, top - self.tile_h / 4))
                elif code == BIG_MOUNTAIN_PART:
                    pass   # covered by the BIG_MOUNTAIN image
                else:
                    self.screen.blit(self.base, (left, top))

    def _draw_fov(self, cells):
        """Shade the tiles in the drone's current view cone."""
        for (x, y) in cells:
            self.screen.blit(self.fov_tile, (x * self.tile_w, y * self.row_h))

    def _draw_objects(self, mission):
        """
        Draw objects by what the drone knows about them:
          not seen yet  -> faint outline (only if SHOW_HIDDEN_OBJECTS)
          seen, unclear -> yellow
          identified    -> its own color
        """
        for pos, obj_type in mission.objects.items():
            center = self.tile_center(pos)
            known = mission.known.get(pos)

            if known is None:
                if SHOW_HIDDEN_OBJECTS:
                    pygame.draw.circle(self.screen, OBJECT_COLORS[obj_type], center, 5, 1)
            elif known == "UNKNOWN":
                pygame.draw.circle(self.screen, UNKNOWN_COLOR, center, 7)
            else:
                pygame.draw.circle(self.screen, OBJECT_COLORS[known], center, 7)

        if mission.found is not None:
            pygame.draw.circle(self.screen, FOUND_COLOR, self.tile_center(mission.found), 12, 2)

    def _draw_drone(self, drone):
        x, y = drone.pos
        self.screen.blit(self.drone, ((x + 0.25) * self.tile_w, y * self.row_h))

    def _draw_status(self, text: str):
        label = self.font.render(text, True, TEXT_COLOR)
        self.screen.blit(label, (10, 10))
