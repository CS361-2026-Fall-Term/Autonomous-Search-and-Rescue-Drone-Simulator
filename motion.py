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
