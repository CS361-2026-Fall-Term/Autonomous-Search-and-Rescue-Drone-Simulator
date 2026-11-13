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
