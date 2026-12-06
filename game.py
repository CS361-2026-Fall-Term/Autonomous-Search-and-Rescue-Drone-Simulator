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
    X                   abort the current mission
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
from renderer import Renderer, IMAGE_DIR, WHEEL_ZOOM_STEP, BUTTON_ZOOM_STEP
from resources import resource_path
from sidebar import MIN_HEIGHT
from simulation import Simulation, OUTCOME_ABORTED
from weather import next_weather

# Number keys that switch map layers on and off (see Renderer.views).
DRAG_THRESHOLD = 6      # pixels the mouse must move with the button down before a click becomes a drag
MAP_SIZE_SETTLE = 0.5   # seconds after the last map-size change before the new map is made
ZOOM_IN_KEYS = (pygame.K_EQUALS, pygame.K_PLUS, pygame.K_KP_PLUS)
ZOOM_OUT_KEYS = (pygame.K_MINUS, pygame.K_KP_MINUS)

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
        self.sim.requested_size = (MAP_WIDTH, MAP_HEIGHT)   # map size picked on the setup screen
        self.sim.requested_landscape = dict(self.renderer.panel.landscape)   # forest, fields, trails
        self._size_changed_at = None
        self._press = None        # where the left button went down on the map (a click or a drag)
        self._panning = False
        self._last_drag = None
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
            result = self.handle_map_mouse(event)
            if result == "handled":
                continue
            if isinstance(result, tuple):         # a left click on the map: send the drone there
                tile = self.renderer.screen_to_tile(result[1])
                if tile is not None:
                    t0 = time.perf_counter()
                    self.sim.push_target([tile])
                    print(f"[perf] click {tile}: path planned in "
                          f"{(time.perf_counter() - t0) * 1000:.1f} ms")
                continue
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    self.running = False
                elif (event.key == pygame.K_x and self.sim.mission is not None
                      and self.sim.mission_summary is None):
                    self.sim.end_mission(OUTCOME_ABORTED, "Mission aborted.")
                elif event.key == pygame.K_SPACE:
                    self.renderer.probability_map = None
                    self.renderer.p_max = None
                    self.sim.regenerate()
                    self.get_lkp()
                elif event.key in VIEW_KEYS:
                    self.renderer.toggle_view(VIEW_KEYS[event.key])
                elif event.key == pygame.K_p:
                    self.sim.clear_targets()
                elif event.key == pygame.K_g:
                    self.renderer.toggle_coords()
                elif event.key == pygame.K_w:
                    self.sim.set_weather(next_weather(self.sim.weather))
                elif event.key in ZOOM_IN_KEYS or event.key in ZOOM_OUT_KEYS:
                    self.zoom_key(event.key)
                    
            elif event.type == pygame.MOUSEBUTTONDOWN:
                if event.button == 1:
                    if self.renderer.debug_button_hb.collidepoint(event.pos):
                        self.renderer.toggle_debug()
                    elif self.renderer.pause_button_hb.collidepoint(event.pos):
                        self.paused = not self.paused # should stop drone search and switch button sprite, clicking again should resume and swap sprite again
                        self.sim.paused = self.paused   # so the sidebar shows speed 0 while paused
                    elif (self.renderer.reset_button_hb.collidepoint(event.pos)
                          and self.sim.mission_summary is None):
                        self.renderer.probability_map = None
                        self.renderer.p_max = None
                        self.sim.regenerate()
                        self.get_lkp()
                    elif self.renderer.view_at(event.pos):
                        self.renderer.toggle_view(self.renderer.view_at(event.pos))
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


    def handle_map_mouse(self, event):
        """
        Zooming and moving the map, Google Maps style: the wheel or the +/- buttons zoom,
        dragging with the left button moves the map. Returns "handled", ("click", pos) for
        a left click on the map that wasn't a drag (the caller decides what it does),
        or None if the event wasn't for the map.
        """
        r = self.renderer
        if event.type == pygame.MOUSEWHEEL:
            pos = pygame.mouse.get_pos()
            if r.map_area.collidepoint(pos) and event.y:
                r.zoom_by(WHEEL_ZOOM_STEP ** event.y, pos)
                return "handled"
            return None
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            button = r.zoom_button_at(event.pos)
            if button is not None:
                r.zoom_by(BUTTON_ZOOM_STEP ** button)
                return "handled"
            if r.coords_button_at(event.pos):
                r.toggle_coords()
                return "handled"
            if r.view_rect.collidepoint(event.pos):
                self._press, self._panning, self._last_drag = event.pos, False, event.pos
                return "handled"
            return None
        if event.type == pygame.MOUSEMOTION and self._press is not None:
            if not self._panning:
                moved = abs(event.pos[0] - self._press[0]) + abs(event.pos[1] - self._press[1])
                self._panning = moved > DRAG_THRESHOLD
            if self._panning:
                r.pan_by(event.pos[0] - self._last_drag[0], event.pos[1] - self._last_drag[1])
                self._last_drag = event.pos
            return "handled"
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1 and self._press is not None:
            press, dragged = self._press, self._panning
            self._press, self._panning = None, False
            return "handled" if dragged else ("click", press)
        return None

    def zoom_key(self, key):
        """+ / - keys zoom toward the middle of the view."""
        self.renderer.zoom_by(BUTTON_ZOOM_STEP if key in ZOOM_IN_KEYS else 1 / BUTTON_ZOOM_STEP)

    def apply_map_size(self, force: bool = False):
        """
        Make a new map once the size or landscape chosen on the setup screen has stayed the
        same for MAP_SIZE_SETTLE seconds (so clicking through sizes doesn't make a map for each one).
        """
        if self._size_changed_at is None:
            return
        if not force and time.perf_counter() - self._size_changed_at < MAP_SIZE_SETTLE:
            return
        self._size_changed_at = None
        width, height = self.sim.requested_size
        landscape = dict(self.sim.requested_landscape)
        if ((width, height) == (self.sim.terrain.width, self.sim.terrain.height)
                and landscape == self.sim.landscape):
            return
        self.show_message(f"Making a {width} × {height} map…")
        person_type, elapsed = self.sim.person_type, self.sim.elapsed_minutes
        self.sim = Simulation(width, height, landscape=landscape)
        self.sim.requested_size = (width, height)
        self.sim.requested_landscape = landscape
        self.sim.weather = self.renderer.panel.weather
        self.sim.person_type, self.sim.elapsed_minutes = person_type, elapsed
        self.sim.setup_elapsed_hours = elapsed / 60.0
        self.renderer.probability_map = None
        self.renderer.p_max = None
        self.renderer.set_map_size(width, height)

    def show_message(self, text: str):
        """Put a short note over the map and show it now (before something slow, like making a map)."""
        r = self.renderer
        label = r.loading_font.render(text, True, (60, 64, 67))
        box = label.get_rect(center=r.map_area.center).inflate(round(32 * self.ui_scale), round(20 * self.ui_scale))
        pygame.draw.rect(self.screen, (255, 255, 255), box, border_radius=round(8 * self.ui_scale))
        self.screen.blit(label, label.get_rect(center=box.center))
        pygame.display.flip()

    def _sync_setup(self):
        """Copy the setup screen's choices (person type, time since last seen) to the simulation."""
        panel = self.renderer.panel
        self.sim.person_type = panel.selected_person_type
        self.sim.elapsed_minutes = panel.elapsed_minutes
        self.sim.setup_elapsed_hours = panel.elapsed_minutes / 60.0
        if tuple(panel.map_size) != tuple(self.sim.requested_size):
            self.sim.requested_size = tuple(panel.map_size)
            self._size_changed_at = time.perf_counter()
        self.sim.weather = panel.weather
        if panel.landscape != getattr(self.sim, "requested_landscape", None):
            self.sim.requested_landscape = dict(panel.landscape)
            self._size_changed_at = time.perf_counter()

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
                    else:
                        self.handle_map_mouse(event)
                    continue
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if self.renderer.panel.handle_setup_click(event.pos):
                        self._sync_setup()
                        continue
                result = self.handle_map_mouse(event)
                if isinstance(result, tuple):         # a click on the map (not a drag): the last known position
                    if self.renderer._pending is not None:   # map still loading: ignore the click
                        continue
                    if self._size_changed_at is not None:
                        self.apply_map_size(force=True)   # the new size isn't made yet: make it, then click again
                        continue
                    tile = self.renderer.screen_to_tile(result[1])
                    if tile is not None:
                        self.sim.post_lkp_setup(
                            tile,
                            person_type=self.renderer.panel.selected_person_type,
                            elapsed_minutes=self.renderer.panel.elapsed_minutes)
                        self.renderer.probability_map = self.sim.probability_map
                        self.renderer.p_max = max([max(row) for row in self.sim.probability_map])
                        still_checking = False
                elif event.type == pygame.KEYDOWN:
                    if self.renderer.panel.handle_setup_key(event):   # arrows / Enter / Esc in the open menu
                        self._sync_setup()
                    elif event.key in ZOOM_IN_KEYS or event.key in ZOOM_OUT_KEYS:
                        self.zoom_key(event.key)
                    elif event.key == pygame.K_g:
                        self.renderer.toggle_coords()
                    elif event.key == pygame.K_w:
                        self.renderer.panel.weather = next_weather(self.renderer.panel.weather)
                        self._sync_setup()
                    elif event.key == pygame.K_ESCAPE:
                        self.running = False
                        return
            self.apply_map_size()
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

