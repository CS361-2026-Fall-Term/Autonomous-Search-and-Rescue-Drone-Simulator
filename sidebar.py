"""
Operator panel on the left of the window, drawn entirely in code (no images).

Shows mission status, the Pause / Reset / Debug buttons, the map layers with
their keys (clickable), and the main shortcuts. Static parts are painted once
onto the cached backdrop; only the parts that change are drawn each frame.
"""

import pygame

# Colors: dark panel, like a map app's side panel.
WINDOW_BG = (16, 18, 21)
PANEL_BG = (24, 27, 32)
PANEL_EDGE = (48, 53, 61)
CARD_BG = (33, 37, 44)
BUTTON_BG = (45, 50, 59)
BUTTON_HOVER = (60, 67, 78)
TEXT = (232, 235, 239)
MUTED = (138, 146, 158)
ACCENT = (255, 120, 20)        # same orange as the drone's ring
ACCENT_TEXT = (30, 20, 10)
SWITCH_OFF = (70, 76, 87)

PAD = 20                       # space between the panel edge and its contents
ROW_H = 26                     # height of one map-layer row
BUTTON_H = 40
RADIUS = 8                     # corner rounding

LAYERS = [                     # (view name, key, label), in key order
    ("elevation", "1", "Elevation colors"),
    ("contours", "2", "Contour lines"),
    ("targets", "3", "Target backlog"),
    ("searched", "4", "Searched area"),
    ("probability", "5", "Probability"),
    ("route", "6", "Planned route"),
]
SHORTCUTS = [
    ("Left click", "Send drone"),
    ("Right drag", "Search box"),
    ("Space", "New map"),
    ("P", "Clear targets"),
    ("Esc", "Quit"),
]


def font(size: int, bold: bool = False) -> pygame.font.Font:
    return pygame.font.SysFont("segoeui,helveticaneue,arial", size, bold=bold)


class Sidebar:
    def __init__(self, width: int, height: int):
        self.rect = pygame.Rect(0, 0, width, height)
        self.title_font = font(19, bold=True)
        self.heading_font = font(15, bold=True)
        self.body_font = font(14)
        self.small_font = font(12)
        self.label_font = font(11, bold=True)
        self._text_cache = {}

        inner = width - 2 * PAD
        self.status_rect = pygame.Rect(PAD, 76, inner, 132)
        top = self.status_rect.bottom + 38
        self.pause_rect = pygame.Rect(PAD, top, inner, BUTTON_H)
        self.reset_rect = pygame.Rect(PAD, top + BUTTON_H + 10, inner, BUTTON_H)
        self.debug_rect = pygame.Rect(PAD, top + 2 * (BUTTON_H + 10), inner, BUTTON_H)
        top = self.debug_rect.bottom + 38
        self.layer_rects = {name: pygame.Rect(PAD - 6, top + i * ROW_H, inner + 12, ROW_H)
                            for i, (name, _, _) in enumerate(LAYERS)}
        self.controls_label_y = self.pause_rect.top - 20
        self.layers_label_y = top - 20
        self.shortcuts_top = height - PAD - len(SHORTCUTS) * 18

    # --- Clicks ---

    def view_at(self, pos: tuple):
        """Name of the map layer row under pos, or None."""
        for name, rect in self.layer_rects.items():
            if rect.collidepoint(pos):
                return name
        return None

    # --- Drawing ---

    def text(self, text: str, font_: pygame.font.Font, color: tuple) -> pygame.Surface:
        """Rendered text, cached because the same strings are drawn every frame."""
        key = (text, id(font_), color)
        if key not in self._text_cache:
            if len(self._text_cache) > 500:
                self._text_cache.clear()
            self._text_cache[key] = font_.render(text, True, color)
        return self._text_cache[key]

    def draw_static(self, surface: pygame.Surface):
        """Parts that never change: panel, title, section labels, shortcuts."""
        surface.fill(WINDOW_BG)
        pygame.draw.rect(surface, PANEL_BG, self.rect)
        pygame.draw.line(surface, PANEL_EDGE, self.rect.topright, self.rect.bottomright)

        pygame.draw.rect(surface, ACCENT, (PAD, 24, 4, 38), border_radius=2)
        surface.blit(self.text("BEAR GRYLLS BOT", self.title_font, TEXT), (PAD + 14, 22))
        surface.blit(self.text("Search & rescue drone", self.small_font, MUTED), (PAD + 14, 46))

        surface.blit(self.text("CONTROLS", self.label_font, MUTED), (PAD, self.controls_label_y))
        surface.blit(self.text("MAP LAYERS", self.label_font, MUTED), (PAD, self.layers_label_y))
        for name, key, label in LAYERS:
            rect = self.layer_rects[name]
            badge = pygame.Rect(rect.left + 6, rect.centery - 9, 18, 18)
            pygame.draw.rect(surface, BUTTON_BG, badge, border_radius=4)
            key_text = self.text(key, self.label_font, TEXT)
            surface.blit(key_text, key_text.get_rect(center=badge.center))
            label_text = self.text(label, self.body_font, TEXT)
            surface.blit(label_text, label_text.get_rect(midleft=(badge.right + 10, rect.centery)))

        for i, (keys, action) in enumerate(SHORTCUTS):
            y = self.shortcuts_top + i * 18
            surface.blit(self.text(keys, self.small_font, TEXT), (PAD, y))
            surface.blit(self.text(action, self.small_font, MUTED), (PAD + 82, y))

    def draw(self, surface: pygame.Surface, status: tuple, fps: float, paused: bool,
             show_hidden: bool, views: dict, mouse_pos: tuple, waiting_for_lkp: bool):
        """Parts that change: status card, buttons, and layer switches."""
        self._draw_status(surface, status, fps, waiting_for_lkp)

        self._button(surface, self.pause_rect, "Resume" if paused else "Pause",
                     "play" if paused else "pause", mouse_pos, highlighted=paused)
        self._button(surface, self.reset_rect, "Reset drone", "reset", mouse_pos)
        self._button(surface, self.debug_rect, "Hidden objects", "eye", mouse_pos,
                     switch=show_hidden)

        for name, rect in self.layer_rects.items():
            if rect.collidepoint(mouse_pos):
                hover = pygame.Surface(rect.size, pygame.SRCALPHA)
                hover.fill((*BUTTON_HOVER, 110))
                surface.blit(hover, rect)
            self._switch(surface, (rect.right - 36, rect.centery), views.get(name, False))

    def _draw_status(self, surface, status, fps, waiting_for_lkp):
        card = self.status_rect
        pygame.draw.rect(surface, CARD_BG, card, border_radius=RADIUS)
        x, y = card.left + 14, card.top + 12

        if waiting_for_lkp:
            surface.blit(self.text("Last known position?", self.heading_font, ACCENT), (x, y))
            surface.blit(self.text("Click the map where the person", self.small_font, MUTED), (x, y + 38))
            surface.blit(self.text("was last seen to start the search.", self.small_font, MUTED), (x, y + 55))
            fps_text = self.text(f"FPS  {fps:.0f}", self.small_font, MUTED)
            surface.blit(fps_text, fps_text.get_rect(bottomright=(card.right - 14, card.bottom - 10)))
            return
        else:
            headline, position, searched, speed = status
            surface.blit(self.text(self._fit(headline, card.width - 28), self.heading_font, TEXT), (x, y))
            rows = [("Position", position.split(": ", 1)[-1]),
                    ("Searched", searched.split(": ", 1)[-1]),
                    ("Speed", speed.split(": ", 1)[-1])]
        rows.append(("FPS", f"{fps:.0f}"))

        y = card.top + 50
        for label, value in rows:
            surface.blit(self.text(label, self.body_font, MUTED), (x, y))
            value_text = self.text(value, self.body_font, TEXT)
            surface.blit(value_text, value_text.get_rect(topright=(card.right - 14, y)))
            y += 19

    def _fit(self, text: str, width: int) -> str:
        """Shorten text with an ellipsis so it fits in width pixels."""
        if self.heading_font.size(text)[0] <= width:
            return text
        while text and self.heading_font.size(text + "...")[0] > width:
            text = text[:-1]
        return text + "..."

    def _button(self, surface, rect, label, icon, mouse_pos, highlighted=False, switch=None):
        hover = rect.collidepoint(mouse_pos)
        if highlighted:
            bg, fg = ACCENT, ACCENT_TEXT
        else:
            bg, fg = (BUTTON_HOVER if hover else BUTTON_BG), TEXT
        pygame.draw.rect(surface, bg, rect, border_radius=RADIUS)
        self._icon(surface, icon, (rect.left + 22, rect.centery), fg)
        label_text = self.text(label, self.body_font, fg)
        surface.blit(label_text, label_text.get_rect(midleft=(rect.left + 42, rect.centery)))
        if switch is not None:
            self._switch(surface, (rect.right - 30, rect.centery), switch)

    def _switch(self, surface, center, on: bool):
        """Small on/off switch."""
        track = pygame.Rect(0, 0, 30, 16)
        track.center = center
        pygame.draw.rect(surface, ACCENT if on else SWITCH_OFF, track, border_radius=8)
        knob_x = track.right - 8 if on else track.left + 8
        pygame.draw.circle(surface, TEXT, (knob_x, track.centery), 6)

    def _icon(self, surface, icon, center, color):
        cx, cy = center
        if icon == "pause":
            pygame.draw.rect(surface, color, (cx - 6, cy - 7, 4, 14), border_radius=1)
            pygame.draw.rect(surface, color, (cx + 2, cy - 7, 4, 14), border_radius=1)
        elif icon == "play":
            pygame.draw.polygon(surface, color, [(cx - 5, cy - 7), (cx - 5, cy + 7), (cx + 7, cy)])
        elif icon == "reset":
            box = pygame.Rect(cx - 7, cy - 7, 14, 14)
            pygame.draw.arc(surface, color, box, 0.6, 5.6, 2)
            pygame.draw.polygon(surface, color, [(cx + 3, cy - 9), (cx + 9, cy - 4), (cx + 2, cy - 2)])
        elif icon == "eye":
            pygame.draw.ellipse(surface, color, (cx - 9, cy - 5, 18, 10), 2)
            pygame.draw.circle(surface, color, (cx, cy), 3)
