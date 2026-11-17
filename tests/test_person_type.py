"""Tests for the four kinds of missing person and where they spawn."""

from collections import Counter

from mission import Mission
from target_identifier import (EMPTY, TREE, WATER, SAND, MOUNTAIN, BLOCKING_TILES,
                               PERSON_TYPE_WEIGHTS, place_objects, is_person,
                               find_person, person_weight)


def mixed_grid():
    """Left third water, then sand, grass, trees, and a mountain wall on the right."""
    row = [WATER] * 4 + [SAND] * 2 + [EMPTY] * 4 + [TREE] * 4 + [MOUNTAIN] * 2
    return [list(row) for _ in range(10)]


def spawn_counts(kind, runs=300):
    grid = mixed_grid()
    tiles = Counter()
    for seed in range(runs):
        objects = place_objects(grid, {kind: 1}, seed=seed)
        (pos, placed), = objects.items()
        assert placed == kind
        tiles[grid[pos[1]][pos[0]]] += 1
    return tiles


def test_person_placeholder_becomes_a_kind():
    grid = mixed_grid()
    kinds = {t for seed in range(50)
             for t in place_objects(grid, {"PERSON": 1}, seed=seed).values()}
    assert kinds <= set(PERSON_TYPE_WEIGHTS)
    assert len(kinds) > 1


def test_swimmers_favor_water():
    tiles = spawn_counts("SWIMMER")
    assert tiles[WATER] > tiles[TREE] + tiles[EMPTY]


def test_hikers_favor_trees_over_water():
    tiles = spawn_counts("HIKER")
    assert tiles[TREE] > tiles[WATER]


def test_climbers_stay_next_to_mountains_and_off_them():
    grid = mixed_grid()
    near = 0
    for seed in range(200):
        (pos, _), = place_objects(grid, {"CLIMBER": 1}, seed=seed).items()
        assert grid[pos[1]][pos[0]] not in BLOCKING_TILES
        near += pos[0] == 13   # the column touching the mountain wall
    assert near > 60


def test_probability_map_is_used():
    grid = mixed_grid()
    probability = [[0.0] * 16 for _ in range(10)]
    probability[5][7] = 1.0   # only one tile possible
    for seed in range(20):
        objects = place_objects(grid, {"NORMAL": 1}, seed=seed, probability=probability)
        assert list(objects) == [(7, 5)]


def test_zero_weight_everywhere_falls_back_to_any_tile():
    grid = mixed_grid()
    probability = [[0.0] * 16 for _ in range(10)]
    objects = place_objects(grid, {"HIKER": 1}, seed=1, probability=probability)
    assert list(objects.values()) == ["HIKER"]


def test_every_kind_counts_as_found():
    for kind in PERSON_TYPE_WEIGHTS:
        assert is_person(kind)
        assert find_person([((2, 2), kind, 100)]) == (2, 2)
    assert not is_person("ANIMAL")


def test_mission_reports_the_kind():
    grid = [[EMPTY] * 5 for _ in range(5)]
    mission = Mission(grid, {(2, 3): "SWIMMER"})
    action = mission.look((2, 2))
    assert action == ("found", (2, 3))
    assert mission.known[(2, 3)] == "SWIMMER"
    assert mission.status()[0].startswith("Swimmer found")


def test_unknown_kind_has_neutral_weight():
    assert person_weight(mixed_grid(), (0, 0), "ANIMAL") == 1.0
