"""
Procedural satellite-style picture of the terrain.

numpy only (no pygame), so it can be tested headless. renderer.py turns the
result into a pygame surface once per map and reuses it every frame.

Colors follow the gameplay tiles exactly (a TREE tile always looks like forest,
a MOUNTAIN tile like rock), then blend smoothly into their neighbors.
Elevation adds hillshading and contour lines; moisture shifts greens and sands.
"""

import numpy as np

import config
from target_identifier import (WATER, SAND, TREE, MOUNTAIN, MOUNTAIN_TOP,
                               BIG_MOUNTAIN, BIG_MOUNTAIN_PART)
from world import WATER_LEVEL

# Land cover layers, in this order. Any tile code not listed counts as grass.
WATER_C, SAND_C, GRASS_C, FOREST_C, ROCK_C, SNOW_C = range(6)
TILE_COVER = {WATER: WATER_C, SAND: SAND_C, TREE: FOREST_C, MOUNTAIN: ROCK_C,
              BIG_MOUNTAIN: ROCK_C, BIG_MOUNTAIN_PART: ROCK_C, MOUNTAIN_TOP: SNOW_C}

# Colors (RGB, 0-1)
DEEP_WATER = (0.04, 0.13, 0.27)
SHALLOW_WATER = (0.16, 0.38, 0.47)
DRY_SAND = (0.80, 0.72, 0.54)
WET_SAND = (0.62, 0.57, 0.43)
DRY_GRASS = (0.60, 0.60, 0.36)
LUSH_GRASS = (0.29, 0.46, 0.21)
ALPINE_GRASS = (0.52, 0.52, 0.38)
DRY_FOREST = (0.16, 0.29, 0.13)
WET_FOREST = (0.07, 0.21, 0.10)
LOW_ROCK = (0.44, 0.41, 0.37)
HIGH_ROCK = (0.62, 0.60, 0.56)
SNOW = (0.93, 0.94, 0.97)
CONTOUR_COLOR = (0.28, 0.18, 0.08)

# Borders between land cover
EDGE_SHARPNESS = 2.5    # above 1 narrows the blend between neighbors (still smooth)
EDGE_WARP = 0.4         # tiles: noise bends borders so they look natural, not blocky

# Texture: (feature size in pixels, strength)
TERRAIN_TEXTURE = 0.10  # broad light/dark patches on land
GRAIN_TEXTURE = 0.06    # fine detail on land
CANOPY_TEXTURE = 0.25   # tree crowns in forests
WATER_TEXTURE = 0.03

# Hillshading
HEIGHT_BLUR = 0.6       # tiles: smooths the tile heights so slopes and contours are round
LIGHT_ALTITUDE = 45     # degrees above the horizon; the sun is in the north-west (top-left)
HEIGHT_EXAGGERATION = 1.8
HILLSHADE_STRENGTH = 0.7
DARKEST_SHADE = 0.55    # shadowed slopes keep at least this much of their color

# Contour lines (in elevation units, same as config.MIN/MAX_ELEVATION)
CONTOUR_INTERVAL = 10
INDEX_EVERY = 5         # every 5th line is an index line: thicker and darker
CONTOUR_WIDTH = 1.0     # pixels
INDEX_WIDTH = 1.8
CONTOUR_ALPHA = 0.45
INDEX_ALPHA = 0.75
FLAT_SLOPE = 0.02       # height change per pixel below which ground counts as flat (no line)


def pixel_coords(tiles: int, tile_px: int) -> np.ndarray:
    """Tile coordinate of each pixel's center (0.0 = center of the first tile)."""
    return (np.arange(tiles * tile_px) + 0.5) / tile_px - 0.5


def interpolation_matrix(coords: np.ndarray, size: int, smooth: bool = False) -> np.ndarray:
    """
    Matrix that linearly interpolates a length-`size` axis at fractional positions
    `coords`: (matrix @ values)[i] is values sampled at coords[i].
    smooth=True eases between samples, which hides the grid in noise.
    """
    coords = np.clip(coords, 0, size - 1)
    i0 = np.floor(coords).astype(int)
    i1 = np.minimum(i0 + 1, size - 1)
    f = coords - i0
    if smooth:
        f = f * f * (3 - 2 * f)
    matrix = np.zeros((len(coords), size), dtype=np.float32)   # 32-bit is plenty for 8-bit color
    rows = np.arange(len(coords))
    np.add.at(matrix, (rows, i0), 1 - f)
    np.add.at(matrix, (rows, i1), f)
    return matrix


def upsample(grid: np.ndarray, row_coords: np.ndarray, col_coords: np.ndarray,
             smooth: bool = False) -> np.ndarray:
    """
    Bilinear sample of grid[..., row, col] at every (row_coords[i], col_coords[j]).
    Done as two small matrix products, which is much faster than per-pixel lookups.
    """
    rows = interpolation_matrix(row_coords, grid.shape[-2], smooth)
    cols = interpolation_matrix(col_coords, grid.shape[-1], smooth)
    return rows @ grid @ cols.T


def value_noise(shape: tuple, cell: float, rng) -> np.ndarray:
    """Smooth random noise in [-1, 1] with features about `cell` pixels wide."""
    rows, cols = shape
    grid = rng.uniform(-1, 1, (int(rows / cell) + 2, int(cols / cell) + 2)).astype(np.float32)
    return upsample(grid, np.arange(rows) / cell, np.arange(cols) / cell, smooth=True)


def fractal_noise(shape: tuple, cells: tuple, rng) -> np.ndarray:
    """Several layers of value noise, each half the size and strength of the last."""
    total = np.zeros(shape, dtype=np.float32)
    weight = 0.0
    for i, cell in enumerate(cells):
        amplitude = 0.5 ** i
        total += amplitude * value_noise(shape, cell, rng)
        weight += amplitude
    return total / weight


def box_blur(a: np.ndarray, radius: int, passes: int = 2) -> np.ndarray:
    """Blur a 2D array with a (2*radius+1)-wide box, `passes` times (close to a Gaussian)."""
    if radius < 1:
        return a
    for _ in range(passes):
        for axis in (0, 1):
            pad = [(radius, radius) if ax == axis else (0, 0) for ax in range(2)]
            padded = np.pad(a, pad, mode="edge")
            sums = np.cumsum(padded, axis=axis)
            sums = np.insert(sums, 0, 0, axis=axis)
            n = a.shape[axis]
            width = 2 * radius + 1
            a = (np.take(sums, np.arange(width, width + n), axis=axis)
                 - np.take(sums, np.arange(n), axis=axis)) / width
    return a


def mix(a: tuple, b: tuple, t: np.ndarray) -> np.ndarray:
    """Per-pixel blend from color a (t=0) to color b (t=1). Returns [rows, cols, 3]."""
    a, b = np.array(a, dtype=np.float32), np.array(b, dtype=np.float32)
    return a + (b - a) * np.clip(t, 0, 1)[..., None]


def cover_weights(codes: np.ndarray, row_coords: np.ndarray, col_coords: np.ndarray,
                  tile_px: float, rng) -> np.ndarray:
    """
    How much each land cover shows at each pixel, as [6, rows, cols] summing to 1.
    Each tile is 100% its own cover at its center and blends into its neighbors
    toward its edges, along borders bent by noise.
    """
    cover = np.vectorize(lambda c: TILE_COVER.get(c, GRASS_C))(codes)
    weights = np.stack([upsample((cover == layer).astype(np.float32), row_coords, col_coords)
                        for layer in range(6)])

    # Bend the borders: each pixel takes its weights from a nearby, noise-shifted pixel.
    shape = weights.shape[1:]
    cells = (tile_px * 1.5, tile_px * 0.75, tile_px * 0.4)
    shift = EDGE_WARP * tile_px
    from_row = np.arange(shape[0])[:, None] + shift * fractal_noise(shape, cells, rng)
    from_col = np.arange(shape[1])[None, :] + shift * fractal_noise(shape, cells, rng)
    from_row = np.clip(np.rint(from_row), 0, shape[0] - 1).astype(int)
    from_col = np.clip(np.rint(from_col), 0, shape[1] - 1).astype(int)
    weights = weights[:, from_row, from_col] ** EDGE_SHARPNESS
    return weights / np.maximum(weights.sum(axis=0), 1e-9)


def cover_colors(e: np.ndarray, m: np.ndarray) -> list:
    """Color of each land cover at every pixel, from elevation e and moisture m (both 0-1)."""
    grass = mix(DRY_GRASS, LUSH_GRASS, m)
    alpine = np.clip((e - 0.45) / 0.25, 0, 1)[..., None]
    grass = grass + (np.array(ALPINE_GRASS, dtype=np.float32) - grass) * alpine
    return [
        mix(DEEP_WATER, SHALLOW_WATER, (e / WATER_LEVEL) ** 2),
        mix(DRY_SAND, WET_SAND, m),
        grass,
        mix(DRY_FOREST, WET_FOREST, m),
        mix(LOW_ROCK, HIGH_ROCK, (e - 0.6) / 0.4),
        np.broadcast_to(np.array(SNOW, dtype=np.float32), e.shape + (3,)),
    ]


def hillshade(height: np.ndarray) -> np.ndarray:
    """
    Brightness multiplier per pixel: 1 on flat ground, brighter on slopes facing
    the north-west sun, darker on slopes facing away.
    """
    dy, dx = np.gradient(height * HEIGHT_EXAGGERATION)
    alt = np.radians(LIGHT_ALTITUDE)
    light = np.array([-np.cos(alt) / np.sqrt(2), -np.cos(alt) / np.sqrt(2), np.sin(alt)])
    facing = (-dx * light[0] - dy * light[1] + light[2]) / np.sqrt(dx * dx + dy * dy + 1)
    return np.clip(1 + HILLSHADE_STRENGTH * (facing / light[2] - 1), DARKEST_SHADE, 1.4)


def contour_alpha(height: np.ndarray) -> np.ndarray:
    """
    Opacity of contour lines at each pixel. Lines follow every CONTOUR_INTERVAL of
    height and keep an even pixel width on gentle and steep slopes alike.
    Flat ground gets no line, even if it sits exactly on a contour level.
    """
    dy, dx = np.gradient(height)
    slope = np.hypot(dx, dy)                              # height change per pixel
    fade_on_flat = np.clip(slope / FLAT_SLOPE, 0, 1)
    slope = np.maximum(slope, 1e-6)
    level = np.round(height / CONTOUR_INTERVAL)
    pixels_away = np.abs(height - level * CONTOUR_INTERVAL) / slope
    index = (level % INDEX_EVERY) == 0
    width = np.where(index, INDEX_WIDTH, CONTOUR_WIDTH)
    alpha = np.where(index, INDEX_ALPHA, CONTOUR_ALPHA)
    return np.clip(width / 2 + 0.5 - pixels_away, 0, 1) * alpha * fade_on_flat


def bake(codes, elevation, moisture, tile_w: int, tile_h: int, seed: int = 0) -> np.ndarray:
    """
    Paint the whole map as a satellite image.

    Args:
        codes, elevation, moisture: Rows of tile values, indexed [y][x].
        tile_w, tile_h: Size of one tile in pixels.
        seed: Seed for the texture noise, so a map always looks the same.

    Returns:
        RGB image as a uint8 array [rows, cols, 3], tile_h * height by tile_w * width pixels.
    """
    codes = np.asarray(codes)
    rows, cols = codes.shape
    rng = np.random.default_rng(seed)
    row_coords, col_coords = pixel_coords(rows, tile_h), pixel_coords(cols, tile_w)
    shape = (len(row_coords), len(col_coords))

    low, high = config.MIN_ELEVATION, config.MAX_ELEVATION
    blur = int(HEIGHT_BLUR * tile_w)
    height = box_blur(upsample(np.asarray(elevation, dtype=np.float32), row_coords, col_coords), blur)
    e = (height - low) / (high - low)
    m = upsample(np.asarray(moisture, dtype=np.float32), row_coords, col_coords)

    weights = cover_weights(codes, row_coords, col_coords, tile_w, rng)

    # Color, then texture noise.
    texture = {
        "land": 1 + TERRAIN_TEXTURE * fractal_noise(shape, (48, 24, 12), rng)
                  + GRAIN_TEXTURE * fractal_noise(shape, (6, 3), rng),
        "canopy": CANOPY_TEXTURE * (value_noise(shape, 3, rng)
                                    + 0.5 * rng.standard_normal(shape, dtype=np.float32)),
    }
    image = np.zeros(shape + (3,), dtype=np.float32)
    for layer, color in enumerate(cover_colors(e, m)):
        if not weights[layer].any():   # e.g. no peaks on this map: no snow
            continue
        if layer == WATER_C:
            shade = 1 + WATER_TEXTURE * value_noise(shape, 32, rng)
        elif layer == FOREST_C:
            shade = texture["land"] + texture["canopy"]
        else:
            shade = texture["land"]
        image += (weights[layer] * shade)[..., None] * color

    # Hillshading. Water is drawn flat, the way a lake looks from above.
    water_surface = low + WATER_LEVEL * (high - low)
    shaded_height = height * (1 - weights[WATER_C]) + water_surface * weights[WATER_C]
    image *= hillshade(shaded_height)[..., None]

    # Contour lines on land.
    alpha = (contour_alpha(height) * (1 - weights[WATER_C]))[..., None]
    image = image * (1 - alpha) + np.array(CONTOUR_COLOR, dtype=np.float32) * alpha

    return (np.clip(image, 0, 1) * 255).astype(np.uint8)
