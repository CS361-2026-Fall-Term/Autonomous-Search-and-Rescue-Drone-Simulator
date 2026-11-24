"""
Operator panel on the left of the window, in the style of the Google Maps
side panel: white, plain type, round action buttons, and switches.

Drawn entirely in code (no images). Sizes are in points and multiplied by
`scale` (the screen's DPI scale), so the panel stays sharp and the same
physical size on high-DPI screens. Static parts are painted once onto the
cached backdrop; only the parts that change are drawn each frame.
"""

import pygame
import pygame.gfxdraw
from mission import PERSON_LABELS

from config import LOW_BATTERY

# Google Maps colors
SURFACE = (255, 255, 255)
TEXT = (32, 33, 36)
SECONDARY = (95, 99, 104)
DIVIDER = (218, 220, 224)
HOVER = (241, 243, 244)
BLUE = (26, 115, 232)
BLUE_HOVER = (23, 94, 196)
BLUE_TONAL = (232, 240, 254)
BLUE_TONAL_HOVER = (210, 227, 252)
TRACK_ON = (138, 180, 248)
TRACK_OFF = (189, 193, 198)
BATTERY_OUTLINE = (154, 160, 166)   # battery outline; only the fill changes color
GREEN = (30, 142, 62)          # battery: plenty of charge
AMBER = (249, 171, 0)          # battery: low
RED = (217, 48, 37)            # battery: nearly empty
WINDOW_BG = (38, 40, 43)       # around the map when it doesn't fill the window
SHADOW_PX = 8                  # soft shadow the panel casts over the map
MIN_HEIGHT = 728               # points: the panel's controls need this much height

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


def mix(a: tuple, b: tuple, t: float) -> tuple:
    """Blend color a toward color b (t = 0: a, t = 1: b)."""
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def luminance(color: tuple) -> float:
    """Perceived brightness of a color, 0 (black) to 1 (white)."""
    r, g, b = (c / 255 for c in color[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def battery_color(percent: float) -> tuple:
    """Green when well charged, fading to amber at LOW_BATTERY and to red near empty."""
    low, empty = LOW_BATTERY, LOW_BATTERY * 0.4
    if percent >= 2 * low:
        return GREEN
    if percent >= low:
        return mix(AMBER, GREEN, (percent - low) / low)
    if percent >= empty:
        return mix(RED, AMBER, (percent - empty) / (low - empty))
    return RED


def format_hours(hours: float) -> str:
    """Hours with decimals, e.g. 0.012 h after 43 seconds, 1.50 h after an hour and a half."""
    return f"{hours:.3f} h" if hours < 1 else f"{hours:.2f} h"


def make_font(size: int, medium: bool = False) -> pygame.font.Font:
    """Roboto if installed (Google's typeface), else Segoe UI, else Arial."""
    names = ["robotomedium", "segoeuisemibold"] if medium else ["roboto", "segoeui"]
    for name in names:
        if pygame.font.match_font(name):
            return pygame.font.SysFont(name, size)
    return pygame.font.SysFont("arial", size, bold=medium)


def aa_circle(surface, color, center, radius):
    """Filled circle with smooth (anti-aliased) edges."""
    x, y, r = round(center[0]), round(center[1]), round(radius)
    pygame.gfxdraw.aacircle(surface, x, y, r, color)
    pygame.gfxdraw.filled_circle(surface, x, y, r, color)


class Sidebar:
    def __init__(self, width: int, height: int, scale: float = 1.0):
        self.rect = pygame.Rect(0, 0, width, height)
        self.s = s = scale
        px = lambda points: round(points * s)
        self.px = px

        self.title_font = make_font(px(22))
        self.subtitle_font = make_font(px(14))
        self.headline_font = make_font(px(18), medium=True)
        self.body_font = make_font(px(14))
        self.section_font = make_font(px(14), medium=True)
        self.label_font = make_font(px(12), medium=True)
        self.small_font = make_font(px(12))
        self._text_cache = {}

        pad = px(24)
        self.pad = pad
        inner = width - 2 * pad

        self.headline_y = px(80)
        self.headline_line_h = px(21)             # the headline gets two lines, so long ones wrap
        self.detail_rows = [px(128) + i * px(30) for i in range(7)]   # person, position, searched, speed, altitude, time, battery
        self.divider_ys = [px(70), px(350)]

        # Round action buttons in a row, labels underneath (like Directions / Save / Share).
        top, column = px(362), inner // 3
        self.button_radius = px(20)
        self.pause_rect, self.reset_rect, self.debug_rect = (
            pygame.Rect(pad + i * column, top, column, px(68)) for i in range(3))
        self.divider_ys.append(px(446))

        self.layers_title_y = px(460)
        row_h = px(28)
        self.layer_rects = {name: pygame.Rect(0, px(486) + i * row_h, width, row_h)
                            for i, (name, _, _) in enumerate(LAYERS)}
        layers_bottom = px(486) + len(LAYERS) * row_h
        self.divider_ys.append(layers_bottom + px(10))

        self.line_h = line_h = px(18)
        self.shortcuts_top = height - pad - (len(SHORTCUTS) + 1) * line_h
        self.show_shortcuts = self.shortcuts_top > layers_bottom + px(12)
        self.fps_pos = (width - pad, height - pad)

        # Pre-mission setup controls. They are only active on the LKP screen.
        setup_top = px(238)
        self.person_selector_rect = pygame.Rect(pad, setup_top, inner, px(38))
        self.setup_person_rect = self.person_selector_rect
        self.person_dropdown_open = False
        self.person_option_rects = {}
        self.dropdown_rect = self.person_selector_rect
        self.time_input_rect = pygame.Rect(pad, setup_top + px(54), inner, px(38))
        self.setup_time_rect = self.time_input_rect
        self.setup_person_types = ["CLIMBER", "HIKER", "SWIMMER", "TOURIST"]
        self.selected_person_type = "TOURIST"
        self.elapsed_minutes = 60
        self.elapsed_digits = "060"
        self.editing_elapsed_time = False
        self.elapsed_entry_started = False
        self.elapsed_text = "1:00"

    def setup_person_at(self, pos: tuple) -> bool:
        return self.person_selector_rect.collidepoint(pos)

    def setup_time_at(self, pos: tuple) -> bool:
        return self.time_input_rect.collidepoint(pos)

    def handle_setup_click(self, pos: tuple) -> bool:
        """Handle a pre-LKP control click. Return True when the click was consumed."""
        if self.person_dropdown_open:
            for person_type, rect in self.person_option_rects.items():
                if rect.collidepoint(pos):
                    self.selected_person_type = person_type
                    self.person_dropdown_open = False
                    self.editing_elapsed_time = False
                    return True
        if self.setup_person_at(pos):
            self.person_dropdown_open = not self.person_dropdown_open
            self.editing_elapsed_time = False
            return True
        if self.setup_time_at(pos):
            self.editing_elapsed_time = True
            self.elapsed_entry_started = False
            self.elapsed_digits = f"{self.elapsed_minutes:04d}"
            return True
        if self.person_dropdown_open:
            self.person_dropdown_open = False
            return True
        self.editing_elapsed_time = False
        return False

    def handle_setup_key(self, event) -> bool:
        """Edit the elapsed HH:MM value using the keyboard. Return True when consumed."""
        if not self.editing_elapsed_time:
            return False
        if event.key == pygame.K_BACKSPACE:
            digits = getattr(self, "elapsed_digits", "")
            digits = digits[:-1] if digits else ""
            self.elapsed_digits = digits
            self.elapsed_entry_started = bool(digits)
            self.elapsed_minutes = self._parse_elapsed_digits(digits)
            self.elapsed_text = self._format_elapsed_minutes(self.elapsed_minutes)
            return True
        if event.unicode.isdigit():
            if not self.elapsed_entry_started:
                digits = event.unicode
                self.elapsed_entry_started = True
            else:
                digits = getattr(self, "elapsed_digits", "") + event.unicode
            digits = digits[-4:]
            self.elapsed_digits = digits
            self.elapsed_minutes = self._parse_elapsed_digits(digits)
            self.elapsed_text = self._format_elapsed_minutes(self.elapsed_minutes)
            return True
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.editing_elapsed_time = False
            return True
        return False

    def _parse_elapsed_digits(self, digits: str) -> int:
        """Interpret typed digits as HH:MM, while typing 90 minutes as 1:30."""
        if not digits:
            return 0
        digits = digits.lstrip("0") or "0"
        if len(digits) <= 2:
            minutes = int(digits)
            if minutes > 59:
                return min(9999, minutes)
            return minutes
        hours = int(digits[:-2])
        minutes = int(digits[-2:])
        if minutes >= 60:
            return min(9999, hours * 60 + minutes)
        return min(9999, hours * 60 + minutes)

    @staticmethod
    def _format_elapsed_minutes(minutes: int) -> str:
        hours, remainder = divmod(max(0, minutes), 60)
        return f"{hours}:{remainder:02d}"

    # --- Clicks ---

    def view_at(self, pos: tuple):
        """Name of the map layer row under pos, or None."""
        for name, rect in self.layer_rects.items():
            if rect.collidepoint(pos):
                return name
        return None

    # --- Drawing helpers ---

    def text(self, text: str, font: pygame.font.Font, color: tuple) -> pygame.Surface:
        """Rendered text, cached because the same strings are drawn every frame."""
        key = (text, id(font), color)
        if key not in self._text_cache:
            if len(self._text_cache) > 500:
                self._text_cache.clear()
            self._text_cache[key] = font.render(text, True, color)
        return self._text_cache[key]

    def _wrap(self, text: str, font: pygame.font.Font, width: int, max_lines: int = 2) -> list:
        """Break text into lines that fit in width pixels, at most max_lines (the last one shortened)."""
        lines, line = [], ""
        for word in text.split():
            candidate = f"{line} {word}" if line else word
            if line and font.size(candidate)[0] > width:
                lines.append(line)
                line = word
            else:
                line = candidate
        if line:
            lines.append(line)
        if len(lines) > max_lines:
            lines = lines[:max_lines - 1] + [" ".join(lines[max_lines - 1:])]
        return [self._fit(l, font, width) for l in lines]

    def _fit(self, text: str, font: pygame.font.Font, width: int) -> str:
        """Shorten text with an ellipsis so it fits in width pixels."""
        if font.size(text)[0] <= width:
            return text
        while text and font.size(text + "…")[0] > width:
            text = text[:-1]
        return text + "…"

    # --- Static parts (painted once into the backdrop) ---

    def draw_shadow(self, surface: pygame.Surface):
        """Soft shadow the panel casts to its right (drawn after the map, so it falls on it)."""
        shadow = pygame.Surface((self.px(SHADOW_PX), self.rect.height), pygame.SRCALPHA)
        for i in range(shadow.get_width()):
            alpha = round(70 * (1 - i / shadow.get_width()) ** 2)
            pygame.draw.line(shadow, (0, 0, 0, alpha), (i, 0), (i, self.rect.height))
        surface.blit(shadow, (self.rect.right, 0))

    def draw_static(self, surface: pygame.Surface):
        px, pad = self.px, self.pad
        surface.fill(WINDOW_BG)
        pygame.draw.rect(surface, SURFACE, self.rect)

        surface.blit(self.text("Bear Grylls Bot", self.title_font, TEXT), (pad, px(16)))
        surface.blit(self.text("Search and rescue drone", self.subtitle_font, SECONDARY), (pad, px(44)))
        for y in self.divider_ys:
            pygame.draw.line(surface, DIVIDER, (0, y), (self.rect.right - 1, y))

        surface.blit(self.text("Map layers", self.section_font, TEXT), (pad, self.layers_title_y))
        for name, key, label in LAYERS:
            rect = self.layer_rects[name]
            cap = pygame.Rect(pad, rect.centery - px(10), px(20), px(20))
            pygame.draw.rect(surface, DIVIDER, cap, 1, border_radius=px(4))
            key_text = self.text(key, self.label_font, SECONDARY)
            surface.blit(key_text, key_text.get_rect(center=cap.center))
            label_text = self.text(label, self.body_font, TEXT)
            surface.blit(label_text, label_text.get_rect(midleft=(cap.right + px(14), rect.centery)))

        if self.show_shortcuts:
            surface.blit(self.text("Keyboard shortcuts", self.label_font, SECONDARY),
                         (pad, self.shortcuts_top))
            for i, (keys, action) in enumerate(SHORTCUTS):
                y = self.shortcuts_top + (i + 1) * self.line_h
                surface.blit(self.text(keys, self.small_font, TEXT), (pad, y))
                surface.blit(self.text(action, self.small_font, SECONDARY), (pad + px(88), y))

    # --- Changing parts (drawn every frame) ---

    def draw(self, surface: pygame.Surface, status, fps: float, paused: bool,
             show_hidden: bool, views: dict, mouse_pos: tuple, waiting_for_lkp: bool,person: str = None, elapsed_hours=None,
             mission_summary: dict = None, setup_person_type: str = None, elapsed_minutes: int = None):
        if setup_person_type is not None:
            self.selected_person_type = setup_person_type
        if elapsed_minutes is not None:
            self.elapsed_minutes = elapsed_minutes
            if not self.editing_elapsed_time:
                hours, minutes = divmod(elapsed_minutes, 60)
                self.elapsed_text = f"{hours}:{minutes:02d}"

        self._action(surface, self.pause_rect, "Resume" if paused else "Pause",
                     "play" if paused else "pause", mouse_pos, primary=True)
        self._action(surface, self.reset_rect, "Reset", "reset", mouse_pos)
        self._action(surface, self.debug_rect, "Hide hidden" if show_hidden else "Show hidden",
                     "eye" if show_hidden else "eye_off", mouse_pos)


        if mission_summary is not None:
            self._draw_mission_summary(surface, mission_summary)
        else:
            self._draw_status(surface, status, waiting_for_lkp,person, elapsed_hours)

        
        for name, rect in self.layer_rects.items():
            if rect.collidepoint(mouse_pos):
                hover = pygame.Surface(rect.size, pygame.SRCALPHA)
                hover.fill((*SECONDARY, 22))
                surface.blit(hover, rect)
            self._switch(surface, (rect.right - self.pad - self.px(17), rect.centery), views.get(name, False))

        fps_text = self.text(f"{fps:.0f} FPS", self.small_font, SECONDARY)
        surface.blit(fps_text, fps_text.get_rect(bottomright=self.fps_pos))

    def _draw_mission_summary(self, surface, summary: dict):
        """Replace the live status area with a frozen mission summary."""
        px, pad = self.px, self.pad
        inner = self.rect.width - 2 * pad
        surface.blit(self.text("MISSION FINISHED", self.headline_font, TEXT),
                     (pad, self.headline_y))

        elapsed = summary["time_elapsed"]
        total_seconds = max(0, round(elapsed))
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        elapsed_text = f"{hours:d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:d}:{seconds:02d}"
        stats = [
            ("Battery Consumed", f"{summary['battery_consumed']:.1f}%"),
            ("Time Elapsed", elapsed_text),
            ("Tiles Checked", str(summary["tiles_checked"])),
            ("Tiles Scanned", f"{summary['percent_tiles_scanned']:.1f}%"),
        ]
        for i, (label, value) in enumerate(stats):
            y = self.detail_rows[i] + px(4)
            surface.blit(self.text(label, self.small_font, SECONDARY),
                         (pad, y))
            surface.blit(self.text(value, self.body_font, TEXT),
                         (pad + px(120), y - px(1)))

        success = summary["result"] == "MISSION SUCCESS"
        card = pygame.Rect(pad, px(266), inner, px(26))
        pygame.draw.rect(surface, (232, 245, 233) if success else (252, 232, 230),
                         card, border_radius=px(6))
        result_font = make_font(px(14), medium=True)
        result_color = GREEN if success else RED
        result_text = self.text(summary["result"], result_font, result_color)
        surface.blit(result_text, result_text.get_rect(center=card.center))

    def _draw_status(self, surface, status, waiting_for_lkp, person=None, elapsed_hours=None):
        px, pad = self.px, self.pad
        inner = self.rect.width - 2 * pad
        if waiting_for_lkp:
            # Wrapped to the panel's width, so nothing runs onto the map.
            title = self._wrap("Set the last known position", self.headline_font, inner)
            for i, line in enumerate(title):
                surface.blit(self.text(line, self.headline_font, BLUE),
                             (pad, self.headline_y + i * self.headline_line_h))
            top = self.headline_y + len(title) * self.headline_line_h + px(10)
            hint = self._wrap("Click the map where the person was last seen to start searching.",
                              self.body_font, inner, max_lines=4)
            for i, line in enumerate(hint):
                surface.blit(self.text(line, self.body_font, SECONDARY), (pad, top + i * px(22)))
            pygame.draw.rect(surface, HOVER, self.person_selector_rect, border_radius=px(6))
            pygame.draw.rect(surface, DIVIDER, self.person_selector_rect, width=1, border_radius=px(6))
            surface.blit(self.text("Person type", self.small_font, SECONDARY),
                         (pad + px(10), self.person_selector_rect.top + px(3)))
            label = PERSON_LABELS.get(self.selected_person_type, "Person")
            surface.blit(self.text(label, self.body_font, TEXT),
                         (pad + px(10), self.person_selector_rect.top + px(18)))
            chevron = "v" if not self.person_dropdown_open else "^"
            chevron_text = self.text(chevron, self.body_font, SECONDARY)
            surface.blit(chevron_text, chevron_text.get_rect(
                midright=(self.person_selector_rect.right - px(12),
                          self.person_selector_rect.centery)))

            time_border = BLUE if self.editing_elapsed_time else DIVIDER
            pygame.draw.rect(surface, HOVER, self.time_input_rect, border_radius=px(6))
            pygame.draw.rect(surface, time_border, self.time_input_rect, width=max(1, px(1)), border_radius=px(6))
            surface.blit(self.text("Time elapsed", self.small_font, SECONDARY),
                            (pad + px(10), self.time_input_rect.top + px(3)))
            time_text = self.elapsed_text if self.elapsed_text else "0:00"
            surface.blit(self.text(time_text, self.body_font, TEXT),
                            (pad + px(10), self.time_input_rect.top + px(18)))

            self.person_option_rects = {}
            if self.person_dropdown_open:
                row_height = px(34)
                for i, person_type in enumerate(self.setup_person_types):
                    rect = pygame.Rect(self.person_selector_rect.left,
                                       self.person_selector_rect.bottom + i * row_height,
                                       self.person_selector_rect.width,
                                       row_height)
                    self.person_option_rects[person_type] = rect
                    fill = BLUE_TONAL if person_type == self.selected_person_type else SURFACE
                    pygame.draw.rect(surface, fill, rect)
                    pygame.draw.line(surface, DIVIDER, rect.bottomleft, rect.bottomright)
                    option_label = PERSON_LABELS.get(person_type, "Person")
                    surface.blit(self.text(option_label, self.body_font, TEXT),
                                 (rect.left + px(10), rect.top + px(8)))

            
            return

        headline, *details = status
        for i, line in enumerate(self._wrap(headline, self.headline_font, inner)):
            surface.blit(self.text(line, self.headline_font, TEXT),
                         (pad, self.headline_y + i * self.headline_line_h))
        values = [detail.split(": ", 1)[-1] for detail in details]   # position, searched, speed, altitude, battery
        rows = [("person", "Target", person or "Unknown")]
        rows += zip(("pin", "search", "speed", "altitude"),
                    ("Position", "Searched", "Speed", "Altitude"), values)
        if elapsed_hours is not None:
            rows.append(("clock", "Time elapsed", format_hours(elapsed_hours)))
        for y, (icon, label, value) in zip(self.detail_rows, rows):
            center_y = y + px(12)
            self._icon(surface, icon, (pad + px(10), center_y), SECONDARY)
            # The value gets the room the label leaves, so the two never run into each other
            # (fonts differ between computers). A value too long for that is shortened with "…".
            label_text = self.text(label, self.small_font, SECONDARY)
            room = inner - px(36) - label_text.get_width() - px(8)
            value_text = self.text(self._fit(value, self.body_font, room), self.body_font, TEXT)
            surface.blit(value_text, value_text.get_rect(midleft=(pad + px(36), center_y)))
            surface.blit(label_text, label_text.get_rect(midright=(self.rect.width - pad, center_y)))

        # Progress bar under "Searched", like Google's linear progress indicator.
        try:
            fraction = float(values[1].rstrip("%")) / 100
        except ValueError:
            fraction = 0.0
        bar = pygame.Rect(pad + px(36), self.detail_rows[2] + px(26), inner - px(36), px(4))
        pygame.draw.rect(surface, BLUE_TONAL_HOVER, bar, border_radius=px(2))
        done = bar.copy()
        done.width = max(0, round(bar.width * min(fraction, 1.0)))
        if done.width:
            pygame.draw.rect(surface, BLUE, done, border_radius=px(2))

        if len(values) > 4:
            self._draw_battery(surface, values[4], self.detail_rows[len(rows)])

    def _draw_battery(self, surface, value, y):
        """
        Small battery whose fill shrinks with the charge and fades from green through
        amber to red; the outline stays grey. The charge and time remaining sit beside
        it, e.g. "93%" over "3 min remaining", with a "Battery" label on the right.
        """
        px, pad = self.px, self.pad
        percent_text, _, note = value.partition("%")
        try:
            percent = max(0.0, min(100.0, float(percent_text)))
        except ValueError:
            percent = 100.0
        note = note.lstrip(" ·")

        center_y = y + px(16)
        body = pygame.Rect(0, 0, px(44), px(22))
        body.midleft = (pad, center_y)
        tip = pygame.Rect(body.right + px(1), center_y - px(4), px(3), px(8))
        pygame.draw.rect(surface, BATTERY_OUTLINE, body, width=max(1, px(2)), border_radius=px(6))
        pygame.draw.rect(surface, BATTERY_OUTLINE, tip, border_radius=px(1))
        fill = body.inflate(-px(8), -px(8))
        fill.width = round(fill.width * percent / 100)
        if fill.width:
            pygame.draw.rect(surface, battery_color(percent), fill, border_radius=px(3))

        left = body.right + px(16)
        head = self.text(f"{percent_text}%", self.section_font, TEXT)
        head_rect = head.get_rect(bottomleft=(left, center_y + px(2)))
        surface.blit(head, head_rect)
        label = self.text("Battery", self.small_font, SECONDARY)
        surface.blit(label, label.get_rect(midright=(self.rect.width - pad, head_rect.centery)))
        if note:
            room = self.rect.width - pad - left
            detail = self.text(self._fit(note, self.small_font, room), self.small_font, SECONDARY)
            surface.blit(detail, detail.get_rect(topleft=(left, center_y + px(3))))

    def _action(self, surface, rect, label, icon, mouse_pos, primary=False):
        """Round button with its label underneath."""
        hover = rect.collidepoint(mouse_pos)
        center = (rect.centerx, rect.top + self.button_radius)
        if primary:
            fill, fg = (BLUE_HOVER if hover else BLUE), SURFACE
        else:
            fill, fg = (BLUE_TONAL_HOVER if hover else BLUE_TONAL), BLUE
        aa_circle(surface, fill, center, self.button_radius)
        self._icon(surface, icon, center, fg)
        label_text = self.text(label, self.label_font, BLUE)
        surface.blit(label_text, label_text.get_rect(midtop=(rect.centerx, rect.top + 2 * self.button_radius + self.px(6))))

    def _switch(self, surface, center, on: bool):
        """Material-style switch: blue thumb on a light blue track when on, grey when off."""
        px = self.px
        track = pygame.Rect(0, 0, px(34), px(14))
        track.center = center
        pygame.draw.rect(surface, TRACK_ON if on else TRACK_OFF, track, border_radius=track.height // 2)
        thumb = (track.right - px(7), track.centery) if on else (track.left + px(7), track.centery)
        aa_circle(surface, (0, 0, 0, 40), (thumb[0], thumb[1] + 1), px(10))   # soft shadow
        aa_circle(surface, BLUE if on else SURFACE, thumb, px(10))
        if not on:
            pygame.gfxdraw.aacircle(surface, round(thumb[0]), round(thumb[1]), px(10), DIVIDER)

    def _icon(self, surface, icon, center, color):
        """Small line icons in the Material style, scaled with the panel."""
        cx, cy = center
        u = self.s          # 1 point
        w = max(2, round(2 * u))
        if icon == "pause":
            for x in (cx - 5 * u, cx + 2 * u):
                pygame.draw.rect(surface, color, (round(x), round(cy - 7 * u), round(3.5 * u), round(14 * u)))
        elif icon == "play":
            pygame.draw.polygon(surface, color, [(cx - 4 * u, cy - 7 * u), (cx - 4 * u, cy + 7 * u), (cx + 7 * u, cy)])
        elif icon == "reset":
            box = pygame.Rect(0, 0, round(15 * u), round(15 * u))
            box.center = (round(cx), round(cy))
            pygame.draw.arc(surface, color, box, 0.7, 5.8, w)
            pygame.draw.polygon(surface, color, [(cx + 2 * u, cy - 10 * u), (cx + 9 * u, cy - 5 * u), (cx + 2 * u, cy - 2 * u)])
        elif icon in ("eye", "eye_off"):
            pygame.draw.ellipse(surface, color, (round(cx - 9 * u), round(cy - 5.5 * u), round(18 * u), round(11 * u)), w)
            aa_circle(surface, color, (cx, cy), 3 * u)
            if icon == "eye_off":
                pygame.draw.line(surface, color, (cx - 8 * u, cy + 7 * u), (cx + 8 * u, cy - 7 * u), w)
        elif icon == "pin":
            aa_circle(surface, color, (cx, cy - 3 * u), 6 * u)
            pygame.draw.polygon(surface, color, [(cx - 5 * u, cy - 0 * u), (cx + 5 * u, cy), (cx, cy + 8 * u)])
            aa_circle(surface, SURFACE, (cx, cy - 3 * u), 2.2 * u)
        elif icon == "search":
            pygame.draw.circle(surface, color, (round(cx - 2 * u), round(cy - 2 * u)), round(6 * u), w)
            pygame.draw.line(surface, color, (cx + 2 * u, cy + 2 * u), (cx + 7 * u, cy + 7 * u), w + 1)
        elif icon == "altitude":   # mountain with an arrow above it
            pygame.draw.polygon(surface, color, [(cx - 9 * u, cy + 7 * u), (cx - 2 * u, cy - 2 * u),
                                                 (cx + 2 * u, cy + 2 * u), (cx + 4 * u, cy),
                                                 (cx + 9 * u, cy + 7 * u)])
            pygame.draw.line(surface, color, (cx + 4 * u, cy - 4 * u), (cx + 4 * u, cy - 10 * u), w)
            pygame.draw.polygon(surface, color, [(cx + 1 * u, cy - 7 * u), (cx + 7 * u, cy - 7 * u),
                                                 (cx + 4 * u, cy - 11 * u)])
        elif icon == "person":       # head and shoulders
            aa_circle(surface, color, (cx, cy - 4 * u), 3.5 * u)
            pygame.draw.ellipse(surface, color, (round(cx - 7 * u), round(cy + 1 * u), round(14 * u), round(12 * u)))
            pygame.draw.rect(surface, SURFACE, (round(cx - 8 * u), round(cy + 8 * u), round(16 * u), round(6 * u)))
        elif icon == "clock":
            pygame.draw.circle(surface, color, (round(cx), round(cy)), round(8 * u), w)
            pygame.draw.line(surface, color, (cx, cy), (cx, cy - 5 * u), w)
            pygame.draw.line(surface, color, (cx, cy), (cx + 4 * u, cy), w)
        elif icon == "speed":
            box = pygame.Rect(0, 0, round(16 * u), round(16 * u))
            box.center = (round(cx), round(cy + 2 * u))
            pygame.draw.arc(surface, color, box, 0, 3.1416, w)
            pygame.draw.line(surface, color, (cx, cy + 2 * u), (cx + 5 * u, cy - 3 * u), w)