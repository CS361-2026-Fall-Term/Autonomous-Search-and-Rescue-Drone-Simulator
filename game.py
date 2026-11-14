"""
Pygame front end for the search-and-rescue simulation.

Controls:
    Left click          send the drone to a tile
    Right click + drag  queue every tile in an area
    P                   clear queued targets
    1 / 2 / 3 / 4       toggle view layers
    Space               generate a new map and start a new mission
    Esc                 quit

Run with:  python game.py
"""

import os
import time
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
        self.probability_map = None
        self.selecting = None
        self.select_end = None
        self.renderer = Renderer(self.screen, MAP_WIDTH, MAP_HEIGHT, SIDEBAR_WIDTH)
        self.sim = Simulation(MAP_WIDTH, MAP_HEIGHT, seed=seed)
        self.frame_times = []   # seconds per frame, for the FPS report on exit (PBI-10)        

    def handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.running = False
                elif event.key == pygame.K_SPACE:
                    self.renderer.probabilty_map = None
                    self.renderer.p_max = None
                    self.sim.regenerate()
                    self.get_lkp()
                elif event.key == pygame.K_1:
                    self.renderer.view_modes[0] = not self.renderer.view_modes[0]
                    if self.renderer.view_modes[0]:
                        self.renderer.view_modes[4] = False
                elif event.key == pygame.K_2:
                    self.renderer.view_modes[1] = not self.renderer.view_modes[1]
                elif event.key == pygame.K_3:
                    self.renderer.view_modes[2] = not self.renderer.view_modes[2]
                elif event.key == pygame.K_4:
                    self.renderer.view_modes[3] = not self.renderer.view_modes[3]
                elif event.key == pygame.K_5:
                    self.renderer.view_modes[4] = not self.renderer.view_modes[4]
                    if self.renderer.view_modes[4]:
                        self.renderer.view_modes[0] = False
                elif event.key == pygame.K_p:
                    self.sim.clear_targets()
                    
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:
                    if self.renderer.debug_button_hb.collidepoint(event.pos):
                        self.renderer.toggle_debug()
                    elif self.renderer.pause_button_hb.collidepoint(event.pos):
                        self.paused = not self.paused # should stop drone search and switch button sprite, clicking again should resume and swap sprite again
                        self.sim.paused = self.paused   # so the sidebar shows speed 0 while paused
                    elif self.renderer.reset_button_hb.collidepoint(event.pos):
                        self.sim.reset_drone_pos() 
                    else:
                        tile = self.renderer.screen_to_tile(event.pos)
                        if tile is not None:
                            t0 = time.perf_counter()
                            self.sim.push_target([tile])
                            print(f"[perf] click {tile}: path planned in "
                                  f"{(time.perf_counter() - t0) * 1000:.1f} ms")
                elif event.button == 3:
                    tile = self.renderer.screen_to_tile(event.pos)
                    if tile is not None:
                        self.selecting = tile
                        self.select_end = tile
       
            elif event.type == pygame.MOUSEMOTION:
                if self.selecting is not None:
                    tile = self.renderer.screen_to_tile(event.pos)
                    if tile is not None:
                        self.select_end = self.renderer.screen_to_tile(event.pos)
                      
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 3:
                if self.selecting is not None:
                    (sx,sy) = self.selecting
                    (ex,ey) = self.select_end
                    if sy > ey:
                        sy,ey = ey,sy
                    if sx > ex:
                        sx,ex = ex,sx
                    self.sim.push_target([(x,y) for x in range(sx,ex+1) for y in range(sy,ey+1)])  
                    self.selecting = None
                    self.select_end = None


    def get_lkp(self):
        still_checking = True
        while still_checking:
            dt = min(self.clock.tick(FPS) / 1000, MAX_FRAME_DT)
            
            self.renderer.update(dt, pygame.mouse.get_pos())
            self.renderer.draw(self.sim,self.selecting, self.select_end,True)
            for event in pygame.event.get():
                if event.type == pygame.MOUSEBUTTONDOWN:
                    if event.button == 1:
                        tile = self.renderer.screen_to_tile(event.pos)
                        if tile is not None:
                            self.sim.post_lkp_setup(tile)
                            self.renderer.probabilty_map = self.sim.probability_map
                            self.renderer.p_max = max([max(row) for row in self.sim.probability_map])
                            # self.sim.push_target([tile])
                            still_checking = False
                elif event.type == pygame.QUIT or (event.type == pygame.KEYDOWN
                                            and event.key == pygame.K_ESCAPE):
                    self.running = False
                    return
            pygame.display.flip()
            
        

        
            

    def main(self):
        self.get_lkp()
        while self.running:
            # dt is seconds since the last frame, so movement doesn't depend on frame rate.
            dt = min(self.clock.tick(FPS) / 1000, MAX_FRAME_DT)

            self.handle_events()
            frame_start = time.perf_counter()
            if not self.paused:
                self.sim.update(dt)
            self.renderer.update(dt, pygame.mouse.get_pos())
            self.renderer.fps = self.clock.get_fps()
            self.renderer.draw(self.sim,self.selecting, self.select_end)
            pygame.display.flip()
            self.frame_times.append(time.perf_counter() - frame_start)
        self.report_fps()
        pygame.quit()
        
    def report_fps(self):
        """Print FPS stats when the game closes, to paste into PBI-10 (#55)."""
        work = sorted(self.frame_times[60:])   # skip the first second while things warm up
        if not work:
            return
        budget = 1 / FPS
        slow = sum(1 for t in work if t > budget)
        print(f"[perf] {len(work)} frames measured")
        print(f"[perf] work per frame: avg {sum(work) / len(work) * 1000:.1f} ms, "
              f"worst {work[-1] * 1000:.1f} ms (budget {budget * 1000:.1f} ms)")
        print(f"[perf] uncapped FPS estimate: {len(work) / sum(work):.0f}")
        print(f"[perf] frames over budget: {slow} ({slow / len(work):.1%})")    


if __name__ == "__main__":
    Game().main()

