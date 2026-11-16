import os

import numpy as np
import pytest

import satellite
from target_identifier import EMPTY, TREE, MOUNTAIN, MOUNTAIN_TOP, WATER, SAND
from world import TerrainMap

TILE = 8


def bake_tiles(codes, elevation=None, moisture=None, seed=0):
    rows, cols = len(codes), len(codes[0])
    elevation = elevation or [[20] * cols for _ in range(rows)]
    moisture = moisture or [[0.5] * cols for _ in range(rows)]
    return satellite.bake(codes, elevation, moisture, TILE, TILE, seed=seed)


def center_color(image, x, y):
    return image[y * TILE + TILE // 2, x * TILE + TILE // 2].astype(int)


# --- Satellite picture ---

def test_bake_size_and_type():
    image = bake_tiles([[EMPTY] * 5 for _ in range(4)])
    assert image.shape == (4 * TILE, 5 * TILE, 3)
    assert image.dtype == np.uint8


def test_same_seed_same_picture():
    codes = [[EMPTY, TREE, WATER], [SAND, MOUNTAIN, EMPTY]]
    assert np.array_equal(bake_tiles(codes, seed=3), bake_tiles(codes, seed=3))


def test_each_tile_shows_its_own_terrain():
    # One 3x3 block per terrain type, so each block's center is far from other types.
    types = [WATER, SAND, EMPTY, TREE, MOUNTAIN, MOUNTAIN_TOP]
    codes = [[types[x // 3] for x in range(18)] for _ in range(3)]
    # Heights in each type's usual band (a sheer cliff would be covered in contour lines).
    band = {WATER: -30, SAND: -15, EMPTY: 10, TREE: 10, MOUNTAIN: 45, MOUNTAIN_TOP: 65}
    elevation = [[band[types[x // 3]] for x in range(18)] for _ in range(3)]
    image = bake_tiles(codes, elevation)
    water, sand, grass, forest, rock, snow = (center_color(image, 3 * i + 1, 1) for i in range(6))

    assert water[2] > water[0] and water[2] > water[1]        # blue
    assert sand[0] > sand[2] and sand.sum() > grass.sum()    # warm and light
    assert grass[1] > grass[0] and grass[1] > grass[2]       # green
    assert forest[1] > forest[0] and forest.sum() < grass.sum()   # darker green
    assert abs(rock[0] - rock[2]) < 40                       # grey
    assert snow.min() > 200                                  # near white


def test_hillshade_lights_slopes_facing_the_north_west_sun():
    ramp = np.tile(np.arange(20, dtype=float), (20, 1))      # rises toward the east, so faces west
    assert satellite.hillshade(ramp)[10, 10] > 1             # facing the sun
    assert satellite.hillshade(-ramp)[10, 10] < 1            # facing away from it
    assert satellite.hillshade(np.zeros((5, 5)))[2, 2] == pytest.approx(1)


def test_contours_follow_elevation_levels():
    height = np.tile(np.linspace(0, 9, 10), (3, 1)) + 5      # crosses the 10 level at column 5
    alpha = satellite.contour_alpha(height)
    assert alpha[1, 5] > 0.3                                 # on the line
    assert alpha[1, 0] == 0                                  # far from any line


def test_flat_ground_on_a_contour_level_has_no_line():
    assert satellite.contour_alpha(np.full((5, 5), 20.0)).max() == 0


def test_index_contour_lines_are_stronger():
    on_index = satellite.contour_alpha(np.tile(np.linspace(-5, 5, 11), (3, 1)))[1, 5]   # level 0
    on_plain = satellite.contour_alpha(np.tile(np.linspace(5, 15, 11), (3, 1)))[1, 5]   # level 10
    assert on_index > on_plain


def test_bake_full_map_is_fast_enough():
    import time
    terrain = TerrainMap(50, 40, seed=1)
    start = time.perf_counter()
    satellite.bake(terrain.terrain, terrain.elevation, terrain.moisture, 16, 16)
    assert time.perf_counter() - start < 2.0   # done once per map, never per frame


# --- Terrain data used by the picture ---

def test_moisture_is_between_zero_and_one():
    terrain = TerrainMap(20, 16, seed=2)
    values = [v for row in terrain.moisture for v in row]
    assert len(terrain.moisture) == 16 and len(terrain.moisture[0]) == 20
    assert 0 <= min(values) and max(values) <= 1


def test_version_changes_only_when_terrain_changes():
    terrain = TerrainMap(10, 8, seed=0)
    terrain.terrain[0][0] = TREE
    version = terrain.version
    terrain.clear((0, 0))
    assert terrain.version == version + 1
    terrain.clear((0, 0))                    # already empty: nothing to redraw
    assert terrain.version == version + 1
    terrain.randomize()
    assert terrain.version == version + 2


# --- Renderer (headless) ---

@pytest.fixture
def renderer():
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    import pygame
    from renderer import Renderer
    pygame.init()
    screen = pygame.display.set_mode((1050, 800))
    yield Renderer(screen, 50, 40, 250)
    pygame.quit()


def test_clicks_map_to_the_tile_drawn_there(renderer):
    for tile in [(0, 0), (49, 39), (17, 23)]:
        assert renderer.screen_to_tile(renderer.tile_center(tile)) == tile
    assert renderer.screen_to_tile((10, 10)) is None          # sidebar


def test_map_picture_is_made_once_per_map(renderer):
    terrain = TerrainMap(50, 40, seed=0)
    first = renderer._get_backdrop(terrain)
    assert renderer._get_backdrop(terrain) is first          # reused, not painted again
    terrain.randomize()
    assert renderer._get_backdrop(terrain) is not first      # new map, new picture
