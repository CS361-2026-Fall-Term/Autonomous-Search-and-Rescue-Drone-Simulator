"""
Motion math for smooth drone movement. No pygame here, so it can be tested headless.

Positions are (x, y) in tiles and can be fractional between two tiles.
"""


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
