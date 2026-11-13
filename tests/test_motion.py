from motion import (lerp, lerp_point, HEADING_ANGLES, angle_difference, turn_toward,
                    ease_in, ease_out, ease_in_out, eased_progress)


# --- Blending between tiles ---

def test_lerp_endpoints_and_middle():
    assert lerp(2, 6, 0) == 2
    assert lerp(2, 6, 1) == 6
    assert lerp(2, 6, 0.5) == 4


def test_lerp_point_moves_diagonally():
    assert lerp_point((1, 1), (2, 2), 0.5) == (1.5, 1.5)


# --- Turning ---

def test_heading_angles_point_the_right_way():
    assert HEADING_ANGLES["E"] == 0
    assert HEADING_ANGLES["N"] == 90
    assert HEADING_ANGLES["NE"] == 45
    assert HEADING_ANGLES["S"] == 270


def test_angle_difference_takes_the_short_way():
    assert angle_difference(0, 90) == 90        # E to N: turn left 90
    assert angle_difference(90, 0) == -90       # N to E: turn right 90
    assert angle_difference(350, 10) == 20      # across 0, not the long way round
    assert angle_difference(10, 350) == -20


def test_turn_toward_east_to_north_passes_northeast():
    angle = turn_toward(0, 90, 45)
    assert angle == 45                          # NE on the way to N
    assert turn_toward(angle, 90, 45) == 90


def test_turn_toward_wraps_across_zero():
    assert turn_toward(350, 10, 15) == 5


def test_turn_toward_stops_at_target():
    assert turn_toward(80, 90, 45) == 90        # no overshoot


# --- Speeding up and slowing down ---

def test_easing_starts_at_0_and_ends_at_1():
    for ease in (ease_in, ease_out, ease_in_out):
        assert ease(0) == 0
        assert ease(1) == 1


def test_easing_never_overshoots_or_goes_backward():
    for ease in (ease_in, ease_out, ease_in_out):
        values = [ease(i / 100) for i in range(101)]
        assert all(0 <= v <= 1 for v in values)
        assert values == sorted(values)


def test_ease_in_starts_slow_and_ease_out_ends_slow():
    assert ease_in(0.25) < 0.25          # behind a constant-speed drone early on
    assert ease_out(0.75) > 0.75         # ahead late on, because it is braking
    assert ease_in(0.01) < 0.001         # nearly at rest at the very start


def test_eased_progress_picks_the_right_curve():
    assert eased_progress(0.5, False, False) == 0.5
    assert eased_progress(0.5, True, False) == ease_in(0.5)
    assert eased_progress(0.5, False, True) == ease_out(0.5)
    assert eased_progress(0.5, True, True) == ease_in_out(0.5)
    assert eased_progress(1.5, True, True) == 1     # clamped
