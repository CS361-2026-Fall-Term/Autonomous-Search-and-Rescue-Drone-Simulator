from motion import lerp, lerp_point


# --- Blending between tiles ---

def test_lerp_endpoints_and_middle():
    assert lerp(2, 6, 0) == 2
    assert lerp(2, 6, 1) == 6
    assert lerp(2, 6, 0.5) == 4


def test_lerp_point_moves_diagonally():
    assert lerp_point((1, 1), (2, 2), 0.5) == (1.5, 1.5)
