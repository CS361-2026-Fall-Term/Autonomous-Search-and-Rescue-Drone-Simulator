"""
Pygame front end for the search-and-rescue simulation.

Controls:
    Left click          send the drone to a tile
    Right click + drag  queue every tile in an area
    P                   clear queued targets
    1 / 2               elevation colors / contour lines
    3 / 4               target backlog / searched tiles
    5                   probability colors
    6                   planned A* route
    Space               generate a new map and start a new mission
    Esc                 quit

The window can be resized or maximized.

Run with:  python game.py
"""

import ctypes
import os
import sys
import time
import pygame

from config import (SCREEN_HEIGHT, SIDEBAR_WIDTH, FPS, WINDOW_TITLE,
                    MAP_WIDTH, MAP_HEIGHT, MAX_FRAME_DT)
from renderer import Renderer, IMAGE_DIR
from resources import resource_path
from sidebar import MIN_HEIGHT
from simulation import Simulation

# Number keys that switch map layers on and off (see Renderer.views).
VIEW_KEYS = {
    pygame.K_1: "elevation",
    pygame.K_2: "contours",
    pygame.K_3: "targets",
    pygame.K_4: "searched",
    pygame.K_5: "probability",
    pygame.K_6: "route",
}


MIN_WINDOW = (720, MIN_HEIGHT)   # points; smaller than this, the panel and map get cramped


def use_real_pixels() -> float:
    """
    On Windows with display scaling (e.g. 125%), an app that doesn't say it
    handles high-DPI screens gets drawn small and then stretched, which blurs
    everything. Say we handle it, so the window gets real pixels.
    Returns the screen's scale (1.0 at 100%, 1.25 at 125%, ...) for sizing the UI.
    """
    if sys.platform != "win32":
        return 1.0
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # per-monitor DPI aware
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()     # older Windows
        except (AttributeError, OSError):
            return 1.0
    try:
        return ctypes.windll.user32.GetDpiForSystem() / 96
    except (AttributeError, OSError):
        return 1.0


class Game:
    """Owns the window and main loop: input -> simulation update -> render."""

    def __init__(self, seed=None):
        self.ui_scale = use_real_pixels()   # before pygame opens the window
        pygame.init()
        pygame.display.set_caption(WINDOW_TITLE)
        pygame.display.set_icon(pygame.image.load(resource_path(os.path.join("images", "icon.png"))))
        self.screen = pygame.display.set_mode(self.start_size(), pygame.RESIZABLE)
        self.set_minimum_size()
        self.clock = pygame.time.Clock()
        self.running = True
        self.paused = False
        self.probability_map = None
        self.selecting = None
        self.select_end = None
        self.renderer = Renderer(self.screen, MAP_WIDTH, MAP_HEIGHT, SIDEBAR_WIDTH,
                                 ui_scale=self.ui_scale, background_bake=True)
        self.sim = Simulation(MAP_WIDTH, MAP_HEIGHT, seed=seed)
        self.frame_times = []   # seconds per frame, for the FPS report on exit (PBI-10)

    def start_size(self) -> tuple:
        """
        A window the map fits exactly, with no empty space around it: the panel plus
        whole tiles. SCREEN_HEIGHT tall if the screen allows, never more than 90% of it.
        (On a screen too small for that, the window keeps its minimum height instead.)
        """
        desktop_w, desktop_h = pygame.display.get_desktop_sizes()[0]
        panel = round(SIDEBAR_WIDTH * self.ui_scale)
        tile = int(min(SCREEN_HEIGHT * self.ui_scale / MAP_HEIGHT,
                       0.9 * desktop_h / MAP_HEIGHT,
                       (0.9 * desktop_w - panel) / MAP_WIDTH))
        tile = max(4, tile)
        min_height = min(round(MIN_WINDOW[1] * self.ui_scale), round(0.9 * desktop_h))
        return panel + tile * MAP_WIDTH, max(tile * MAP_HEIGHT, min_height)

    def set_minimum_size(self):
        try:   # pygame 2.5+
            window = pygame.Window.from_display_module()
            window.minimum_size = tuple(round(v * self.ui_scale) for v in MIN_WINDOW)
        except (AttributeError, pygame.error):
            pass

    def handle_window_event(self, event) -> bool:
        """Window resized or maximized: lay the screen out again. Returns True if handled."""
        if event.type != pygame.VIDEORESIZE:
            return False
        self.screen = pygame.display.get_surface()
        self.renderer.resize(self.screen)
        return True

    def handle_events(self):
        for event in pygame.event.get():
            if self.handle_window_event(event):
                continue
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.running = False
                elif event.key == pygame.K_SPACE:
                    self.renderer.probability_map = None
                    self.renderer.p_max = None
                    self.sim.regenerate()
                    self.get_lkp()
                elif event.key in VIEW_KEYS:
                    self.renderer.toggle_view(VIEW_KEYS[event.key])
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
                        self.renderer.probability_map = None
                        self.renderer.p_max = None
                        self.sim.regenerate()
                        self.get_lkp()
                    elif self.renderer.view_at(event.pos):
                        self.renderer.toggle_view(self.renderer.view_at(event.pos))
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
                    self.sim.search_box((sx, sy), (ex, ey))
                    self.selecting = None
                    self.select_end = None


    def _sync_setup(self):
        """Copy the setup screen's choices (person type, time since last seen) to the simulation."""
        panel = self.renderer.panel
        self.sim.person_type = panel.selected_person_type
        self.sim.elapsed_minutes = panel.elapsed_minutes
        self.sim.setup_elapsed_hours = panel.elapsed_minutes / 60.0

    def get_lkp(self):
        still_checking = True
        while still_checking:
            dt = min(self.clock.tick(FPS) / 1000, MAX_FRAME_DT)
            
            self.renderer.update(dt, pygame.mouse.get_pos())
            self.renderer.draw(self.sim,self.selecting, self.select_end,True)
            for event in pygame.event.get():
                if self.handle_window_event(event):
                    continue
                if event.type == pygame.QUIT:
                    self.running = False
                    return
                if event.type == pygame.MOUSEWHEEL:
                    if self.renderer.panel.handle_setup_wheel(pygame.mouse.get_pos(), event.y):
                        self._sync_setup()
                    continue
                if event.type == pygame.MOUSEBUTTONDOWN:
                    if event.button == 1:
                        if self.renderer.panel.handle_setup_click(event.pos):
                            self._sync_setup()
                            continue
                        tile = self.renderer.screen_to_tile(event.pos)
                        if tile is not None:
                            self.sim.post_lkp_setup(
                                tile,
                                person_type=self.renderer.panel.selected_person_type,
                                elapsed_minutes=self.renderer.panel.elapsed_minutes)
                            self.renderer.probability_map = self.sim.probability_map
                            self.renderer.p_max = max([max(row) for row in self.sim.probability_map])
                            # self.sim.push_target([tile])
                            still_checking = False
                elif event.type == pygame.KEYDOWN:
                    if self.renderer.panel.handle_setup_key(event):   # arrows / Enter / Esc in the open menu
                        self._sync_setup()
                    elif event.key == pygame.K_ESCAPE:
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
        self.renderer.close()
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

