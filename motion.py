"""
Motion math for smooth drone movement. No pygame here, so it can be tested headless.

Positions are (x, y) in tiles and can be fractional between two tiles.
"""

import math


def lerp(a: float, b: float, t: float) -> float:
    """Blend from a (t = 0) to b (t = 1)."""
    return a + (b - a) * t


def lerp_point(p: tuple, q: tuple, t: float) -> tuple:
    """Blend from point p (t = 0) to point q (t = 1)."""
    return (lerp(p[0], q[0], t), lerp(p[1], q[1], t))



# --- Speeding up and slowing down ---
# Each function maps step progress t (0 to 1) to how far along the step the
# drone is drawn. They all start at 0, end at 1, and never overshoot.

def ease_in(t: float) -> float:
    """Start at rest and reach cruise speed by the end of the step."""
    return 2 * t * t - t * t * t


def ease_out(t: float) -> float:
    """Start at cruise speed and come to rest at the end of the step."""
    return 1 - ease_in(1 - t)


def ease_in_out(t: float) -> float:
    """Start and end at rest (a one-step flight)."""
    return t * t * (3 - 2 * t)


def eased_progress(t: float, speeding_up: bool, slowing_down: bool) -> float:
    """Ease the progress of one step depending on whether it starts and/or ends at rest."""
    t = max(0.0, min(1.0, t))
    if speeding_up and slowing_down:
        return ease_in_out(t)
    if speeding_up:
        return ease_in(t)
    if slowing_down:
        return ease_out(t)
    return t

# --- Turning ---

# Screen angle of each heading in degrees, counterclockwise from east.
# North is up on the screen, so N = 90 and S = 270.
HEADING_ANGLES = {
    "E": 0, "NE": 45, "N": 90, "NW": 135,
    "W": 180, "SW": 225, "S": 270, "SE": 315,
}


def angle_difference(current: float, target: float) -> float:
    """Signed shortest turn from current to target, in degrees (-180 to 180)."""
    return (target - current + 180) % 360 - 180


def turn_toward(current: float, target: float, max_step: float) -> float:
    """
    Turn from current toward target by at most max_step degrees,
    always the shorter way around. Returns an angle from 0 to 360.
    """
    difference = angle_difference(current, target)
    if abs(difference) <= max_step:
        return target % 360
    step = max_step if difference > 0 else -max_step
    return (current + step) % 360


# --- Smooth view cone (drawing only) ---

from target_identifier import DIRECTIONS

# Headings in order of angle, counterclockwise from east, for blending between neighbors.
ANGLE_ORDER = sorted(HEADING_ANGLES, key=HEADING_ANGLES.get)
CONE_SOFTNESS = 0.5   # tiles over which the cone's edge fades from full to none


def _cone_margin(dx: float, dy: float, heading: str, depth: int, half_width: int) -> float:
    """
    How far inside (positive) or outside (negative) the cone for `heading` a point is,
    measured from the drone. Matches target_identifier.get_fov_cells exactly at
    whole-tile positions: every scanned cell is inside, every other cell outside.
    """
    ux, uy = DIRECTIONS[heading]
    if ux == 0 or uy == 0:
        # Straight cone: rows widen by one tile per step, up to half_width.
        forward = dx * ux + dy * uy
        side = abs(-dx * uy + dy * ux)
        return min(forward - 0.5 - side, half_width + 0.5 - side, depth + 0.5 - forward)
    # Diagonal cone, in units of one diagonal step.
    forward = (dx * ux + dy * uy) / 2
    side = abs(-dx * uy + dy * ux) / 2
    return min(forward - 0.5 - side, half_width / 2 + 0.25 - side, depth + 0.5 - forward - side)


def cone_weights(pos: tuple, angle: float, grid_size: tuple,
                 depth: int = 5, half_width: int = 2) -> dict:
    """
    How much of each tile the drawn view cone covers (0 to 1), for a drone drawn at
    pos (may be between tiles) facing angle (may be between headings).
    Between two of the 8 headings, the two cone shapes are blended.
    """
    width, height = grid_size
    step = (angle % 360) / 45
    first = int(step) % 8
    blend = step - int(step)
    shapes = [(ANGLE_ORDER[first], 1 - blend), (ANGLE_ORDER[(first + 1) % 8], blend)]

    reach = depth + 2
    cx, cy = round(pos[0]), round(pos[1])
    weights = {}
    for y in range(max(0, cy - reach), min(height, cy + reach + 1)):
        for x in range(max(0, cx - reach), min(width, cx + reach + 1)):
            total = 0.0
            for heading, share in shapes:
                if share == 0:
                    continue
                margin = _cone_margin(x - pos[0], y - pos[1], heading, depth, half_width)
                total += share * max(0.0, min(1.0, 0.5 + margin / CONE_SOFTNESS))
            if total > 0.01:
                weights[(x, y)] = total
    return weights



# --- Cone fading (drawing only) ---

CONE_FADE_IN = 0.08    # seconds: tiles entering the cone light up quickly
CONE_FADE_OUT = 0.30   # seconds: tiles leaving the cone fade slowly, leaving a soft trail
BEAM_FAR = 0.6        # brightness at the far end of the cone (1.0 = next to the drone)


def fade_toward(current: float, target: float, dt: float,
                fade_in: float = CONE_FADE_IN, fade_out: float = CONE_FADE_OUT) -> float:
    """
    Ease a shade from current toward target over time, never overshooting.
    Brightening uses fade_in, dimming uses fade_out (roughly the seconds to close
    most of the gap). Frame-rate independent: two half-frames equal one whole frame.
    """
    time_constant = fade_in if target > current else fade_out
    if time_constant <= 0:
        return target
    return target + (current - target) * math.exp(-dt / time_constant)


def beam_brightness(distance: float, depth: int = 5) -> float:
    """Brightness of the cone at a distance from the drone: full nearby, BEAM_FAR at the far end."""
    t = max(0.0, min(1.0, (distance - 1) / depth))
    return 1 - (1 - BEAM_FAR) * t
