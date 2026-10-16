import pytest
from target_identifier import classify, get_fov_cells

def test_classify_thresholds():
    assert classify("PERSON", 75) == "PERSON"
    assert classify("PERSON", 74) == "UNKNOWN"
    assert classify("PERSON", 25) == "UNKNOWN"
    assert classify("PERSON", 24) is None


from target_identifier import get_fov_cells


def test_south_cone_shape():
    cells = get_fov_cells((2, 0), "S", (5, 5), depth=3, half_width=2)

    assert set(cells) == {
        (2, 1),
        (1, 2), (2, 2), (3, 2),
        (0, 3), (1, 3), (2, 3), (3, 3), (4, 3),
    }


def test_north_cone_shape():
    cells = get_fov_cells((2, 4), "N", (5, 5), depth=2, half_width=2)

    assert set(cells) == {
        (2, 3),
        (1, 2), (2, 2), (3, 2),
    }


def test_east_cone_shape():
    cells = get_fov_cells((0, 2), "E", (5, 5), depth=2, half_width=2)

    assert set(cells) == {
        (1, 2),
        (2, 1), (2, 2), (2, 3),
    }


def test_west_cone_shape():
    cells = get_fov_cells((4, 2), "W", (5, 5), depth=2, half_width=2)

    assert set(cells) == {
        (3, 2),
        (2, 1), (2, 2), (2, 3),
    }


def test_cone_fully_off_grid_is_empty():
    cells = get_fov_cells((0, 0), "N", (5, 5), depth=3, half_width=2)

    assert set(cells) == set()


def test_cone_clipped_at_side_edge():
    cells = get_fov_cells((0, 0), "S", (5, 5), depth=2, half_width=2)

    assert set(cells) == {
        (0, 1),
        (0, 2), (1, 2),
    }


def test_invalid_heading():
    import pytest

    with pytest.raises(ValueError):
        get_fov_cells((2, 2), "NE", (5, 5))
