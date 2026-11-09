"""
Pygame front end for the search-and-rescue simulation.

Controls:
    Left click  send the drone to a tile
    Space       generate a new map and start a new mission
    Esc         quit

Run with:  python game.py
"""

import os

import pygame

from config import (SCREEN_WIDTH, SCREEN_HEIGHT, SIDEBAR_WIDTH, FPS, WINDOW_TITLE,
                    MAP_WIDTH, MAP_HEIGHT, MAX_FRAME_DT)
from renderer import Renderer, IMAGE_DIR
from simulation import Simulation


class Game:
    """Owns the window and main loop: input -> simulation update -> render."""

    def __init__(self, seed=None):
        pygame.init()
        pygame.display.set_caption(WINDOW_TITLE)
        pygame.display.set_icon(pygame.image.load(os.path.join(IMAGE_DIR, "icon.png")))
        self.screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))
        self.clock = pygame.time.Clock()
        self.running = True
        self.paused = False

        self.sim = Simulation(MAP_WIDTH, MAP_HEIGHT, seed=seed)
        self.renderer = Renderer(self.screen, MAP_WIDTH, MAP_HEIGHT, SIDEBAR_WIDTH)

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.running = False
                elif event.key == pygame.K_SPACE:
                    self.sim.regenerate()
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.renderer.debug_button_hb.collidepoint(event.pos):
                    self.renderer.toggle_debug()
                elif self.renderer.pause_button_hb.collidepoint(event.pos):
                    self.paused = not self.paused # should stop drone search and switch button sprite, clicking again should resume and swap sprite again
                elif self.renderer.reset_button_hb.collidepoint(event.pos):
                    self.sim.reset_drone_pos() # not working (teleports back to path 1 tick later)
                else:
                    tile = self.renderer.screen_to_tile(event.pos)
                    if tile is not None:
                        self.sim.send_drone(tile)

    def run(self):
        while self.running:
            # dt is seconds since the last frame, so movement doesn't depend on frame rate.
            dt = min(self.clock.tick(FPS) / 1000, MAX_FRAME_DT)

            self.handle_events()
            if not self.paused:
                self.sim.update(dt)
            self.renderer.update(dt, pygame.mouse.get_pos())
            self.renderer.draw(self.sim)
            pygame.display.flip()
        pygame.quit()


if __name__ == "__main__":
    Game().run()
