"""
Procedural satellite-style picture of the terrain, in the spirit of Google Earth.

numpy only (no pygame), so it can be tested headless. renderer.py turns the
results into pygame surfaces once per map and reuses them every frame.

Colors follow the gameplay tiles exactly (a TREE tile is always forest,
a MOUNTAIN tile is always rock) and blend naturally into their neighbors:
forests are made of individual sunlit tree crowns, meadows are mottled with
shrubs, rock is eroded into gullies, and valleys sit in soft shadow.
"""

import numpy as np

import config
from target_identifier import (WATER, SAND, TREE, MOUNTAIN, MOUNTAIN_TOP,
                               BIG_MOUNTAIN, BIG_MOUNTAIN_PART)
from world import WATER_LEVEL

# Sizes below are in pixels at this tile size; other tile sizes scale them,
# so a bigger window gets a more detailed map rather than a stretched one.
REFERENCE_TILE_PX = 15

# Land cover layers, in this order. Any tile code not listed counts as grass.
WATER_C, SAND_C, GRASS_C, FOREST_C, ROCK_C, SNOW_C = range(6)
TILE_COVER = {WATER: WATER_C, SAND: SAND_C, TREE: FOREST_C, MOUNTAIN: ROCK_C,
              BIG_MOUNTAIN: ROCK_C, BIG_MOUNTAIN_PART: ROCK_C, MOUNTAIN_TOP: SNOW_C}

# Colors (RGB, 0-1), muted like real aerial photos.
DEEP_WATER = (0.05, 0.12, 0.17)
SHALLOW_WATER = (0.15, 0.30, 0.31)
DRY_SAND = (0.74, 0.67, 0.53)
WET_SAND = (0.50, 0.46, 0.37)
DRY_GRASS = (0.52, 0.51, 0.33)
LUSH_GRASS = (0.27, 0.37, 0.17)
GRASS_TAN = (0.58, 0.52, 0.38)        # dry, sunburnt patches in meadows
ALPINE_GRASS = (0.47, 0.46, 0.36)
FOREST_FLOOR = (0.12, 0.15, 0.09)     # seen in gaps between tree crowns
DRY_CANOPY = (0.22, 0.29, 0.15)
WET_CANOPY = (0.11, 0.20, 0.11)
LIGHT_CANOPY = (0.30, 0.36, 0.18)     # brighter, leafier stands mixed in
LOW_ROCK = (0.42, 0.39, 0.35)
HIGH_ROCK = (0.58, 0.56, 0.53)
SNOW = (0.86, 0.88, 0.91)
HAZE = (0.70, 0.75, 0.80)
CONTOUR_COLOR = (250, 250, 240)       # 0-255: drawn by the renderer as its own layer

# Borders between land cover
EDGE_SHARPNESS = 2.5    # above 1 narrows the blend between neighbors (still smooth)
EDGE_WARP = 0.4         # tiles: noise bends borders so they look natural, not blocky

# Trees: one possible crown per CROWN_SPACING x CROWN_SPACING pixel cell
CROWN_SPACING = 3.2     # pixels between neighboring tree crowns
CROWN_SIZE = (0.55, 0.95)   # crown radius range, as a share of CROWN_SPACING
CROWN_RELIEF = 1.4      # how strongly each crown is lit on one side and shaded on the other
FOREST_DENSITY = 0.92   # chance of a crown in each cell deep inside a forest
MEADOW_TREES = 0.05     # chance of a lone tree in each cell on the wettest meadows
TREE_SHADOW = 0.55      # ground brightness in a tree's shadow

# Ground detail
MOTTLE = 0.14           # broad light and dark patches on land
GRAIN = 0.05            # fine detail on land
RIDGE_STRENGTH = 0.25   # erosion gullies on rock: darker in the gullies
ROCK_RELIEF = 6.0       # erosion gullies on rock: lit on one side, shaded on the other
SNOW_LINE = 0.85        # share of the elevation range above which snow patches start on rock

# Light and shade
HEIGHT_BLUR = 0.6       # tiles: smooths the tile heights so slopes and contours are round
LIGHT_ALTITUDE = 40     # degrees above the horizon; the sun is in the north-west (top-left)
HEIGHT_EXAGGERATION = 1.5
HILLSHADE_STRENGTH = 0.55
DARKEST_SHADE = 0.6     # shadowed slopes keep at least this much of their color
OCCLUSION = 0.15        # valleys darker and ridges lighter, by this much at most
OCCLUSION_SPREAD = 2    # tiles: how wide an area counts as a valley's surroundings
DESATURATE = 0.12       # pull colors this far toward grey, like a real photo
HAZE_AMOUNT = 0.05      # thin atmospheric haze

# Contour lines (in elevation units, same as config.MIN/MAX_ELEVATION)
CONTOUR_INTERVAL = 10
INDEX_EVERY = 5         # every 5th line is an index line: thicker and stronger
CONTOUR_WIDTH = 1.0     # pixels
INDEX_WIDTH = 1.6
CONTOUR_ALPHA = 0.30
INDEX_ALPHA = 0.55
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


def mix(a, b, t: np.ndarray) -> np.ndarray:
    """Per-pixel blend from color a (t=0) to color b (t=1). Returns [rows, cols, 3]."""
    a = np.asarray(a, dtype=np.float32)
    b = np.asarray(b, dtype=np.float32)
    return a + (b - a) * np.clip(t, 0, 1)[..., None]


def smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / (edge1 - edge0), 0, 1)
    return t * t * (3 - 2 * t)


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


def terrain_height(elevation, tile_w: int, tile_h: int) -> np.ndarray:
    """Tile heights smoothed into a per-pixel height field (same units as elevation)."""
    elevation = np.asarray(elevation, dtype=np.float32)
    rows, cols = elevation.shape
    height = upsample(elevation, pixel_coords(rows, tile_h), pixel_coords(cols, tile_w))
    return box_blur(height, int(HEIGHT_BLUR * tile_w))


def lit_from_north_west(dx: np.ndarray, dy: np.ndarray) -> np.ndarray:
    """
    How much a surface with these slopes faces the sun, relative to flat ground
    (1 = flat, more = facing the north-west sun, less = facing away).
    """
    alt = np.radians(LIGHT_ALTITUDE)
    sun = np.array([-np.cos(alt) / np.sqrt(2), -np.cos(alt) / np.sqrt(2), np.sin(alt)])
    facing = (-dx * sun[0] - dy * sun[1] + sun[2]) / np.sqrt(dx * dx + dy * dy + 1)
    return facing / sun[2]


def hillshade(height: np.ndarray, px_scale: float = 1.0) -> np.ndarray:
    """
    Brightness multiplier per pixel: 1 on flat ground, brighter on slopes facing
    the north-west sun, darker on slopes facing away. px_scale is the tile size
    relative to REFERENCE_TILE_PX, so slopes look the same at any size.
    """
    dy, dx = np.gradient(height * HEIGHT_EXAGGERATION * px_scale)
    return np.clip(1 + HILLSHADE_STRENGTH * (lit_from_north_west(dx, dy) - 1), DARKEST_SHADE, 1.4)


def occlusion(height: np.ndarray, spread_px: int) -> np.ndarray:
    """Brightness multiplier: below 1 in hollows and valleys, above 1 on ridges."""
    span = config.MAX_ELEVATION - config.MIN_ELEVATION
    relative = (height - box_blur(height, spread_px)) / (span * 0.1)
    return 1 + OCCLUSION * np.tanh(relative)


def contour_alpha(height: np.ndarray, px_scale: float = 1.0) -> np.ndarray:
    """
    Opacity of contour lines at each pixel. Lines follow every CONTOUR_INTERVAL of
    height and keep an even pixel width on gentle and steep slopes alike.
    Flat ground gets no line, even if it sits exactly on a contour level.
    """
    dy, dx = np.gradient(height)
    slope = np.hypot(dx, dy)                              # height change per pixel
    fade_on_flat = np.clip(slope * px_scale / FLAT_SLOPE, 0, 1)
    slope = np.maximum(slope, 1e-6)
    level = np.round(height / CONTOUR_INTERVAL)
    pixels_away = np.abs(height - level * CONTOUR_INTERVAL) / slope
    index = (level % INDEX_EVERY) == 0
    width = np.where(index, INDEX_WIDTH, CONTOUR_WIDTH)
    alpha = np.where(index, INDEX_ALPHA, CONTOUR_ALPHA)
    return np.clip(width / 2 + 0.5 - pixels_away, 0, 1) * alpha * fade_on_flat


def contour_layer(codes, elevation, tile_w: int, tile_h: int) -> np.ndarray:
    """Contour line opacity (uint8, 0-255) for every pixel of the map, none over water."""
    codes = np.asarray(codes)
    water = upsample((codes == WATER).astype(np.float32),
                     pixel_coords(codes.shape[0], tile_h), pixel_coords(codes.shape[1], tile_w))
    height = terrain_height(elevation, tile_w, tile_h)
    alpha = contour_alpha(height, tile_w / REFERENCE_TILE_PX) * (1 - np.clip(water * 2, 0, 1))
    return (alpha * 255).astype(np.uint8)


def crown_heights(density: np.ndarray, rng, px_scale: float = 1.0) -> np.ndarray:
    """
    Round tree crowns as a height field (0 = ground, up to 1 at a crown's top).
    The map is split into small cells; each cell may hold one crown at a random
    spot with a random size, with a chance set by `density` (0-1) there.
    """
    rows, cols = density.shape
    s = CROWN_SPACING * px_scale
    cell_rows, cell_cols = int(rows / s) + 2, int(cols / s) + 2
    spot_y = (np.arange(cell_rows)[:, None] + rng.random((cell_rows, cell_cols))) * s
    spot_x = (np.arange(cell_cols)[None, :] + rng.random((cell_rows, cell_cols))) * s
    radius = rng.uniform(*CROWN_SIZE, (cell_rows, cell_cols)) * s
    at_spot = density[np.clip(spot_y.astype(int), 0, rows - 1), np.clip(spot_x.astype(int), 0, cols - 1)]
    present = rng.random((cell_rows, cell_cols)) < at_spot
    # Per cell: spot y, spot x, and 1 / radius^2 (huge where there is no crown, so it adds nothing).
    crowns = np.stack([spot_y, spot_x, np.where(present, 1 / radius ** 2, 1e9)]).astype(np.float32)

    py = np.arange(rows, dtype=np.float32)[:, None] + 0.5
    px = np.arange(cols, dtype=np.float32)[None, :] + 0.5
    cy = (py[:, 0] // s).astype(int)
    cx = (px[0] // s).astype(int)
    height = np.zeros((rows, cols), dtype=np.float32)
    for dy in (-1, 0, 1):                       # a crown can reach into neighboring cells
        by_row = np.take(crowns, np.clip(cy + dy, 0, cell_rows - 1), axis=1)
        for dx in (-1, 0, 1):
            sy, sx, inv_r2 = np.take(by_row, np.clip(cx + dx, 0, cell_cols - 1), axis=2)
            dome = 1 - ((py - sy) ** 2 + (px - sx) ** 2) * inv_r2
            np.maximum(height, dome, out=height)
    return np.sqrt(height)


def trees(forest: np.ndarray, meadow: np.ndarray, moisture: np.ndarray,
          patches: np.ndarray, rng, px_scale: float = 1.0) -> tuple:
    """
    Individual tree crowns. Returns (coverage 0-1 per pixel, crown colors, shadow 0-1 per pixel).
    Crowns are dense inside forests, thin out at their edges, and stand alone
    here and there on wet meadows. Each crown is lit on its north-west side,
    shaded on the other, and casts a short shadow to the south-east.
    """
    density = FOREST_DENSITY * smoothstep(0.05, 0.6, forest) + MEADOW_TREES * meadow * moisture
    height = crown_heights(density, rng, px_scale)
    coverage = smoothstep(0.0, 0.25, height)

    dy, dx = np.gradient(height * CROWN_RELIEF * px_scale)
    shade = np.clip(lit_from_north_west(dx, dy), 0.55, 1.35)
    color = mix(DRY_CANOPY, WET_CANOPY, moisture)
    color = color + (np.asarray(LIGHT_CANOPY, dtype=np.float32) - color) * np.clip(patches, 0, 1)[..., None] * 0.6
    color = color * shade[..., None]

    shadow = np.zeros_like(coverage)
    down, right = max(1, round(2 * px_scale)), max(1, round(px_scale))   # cast toward the south-east
    shadow[down:, right:] = coverage[:-down, :-right]
    return coverage, color, shadow


def bake(codes, elevation, moisture, tile_w: int, tile_h: int, seed: int = 0) -> np.ndarray:
    """
    Paint the whole map as a satellite image (without contour lines; see contour_layer).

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
    height = terrain_height(elevation, tile_w, tile_h)
    e = (height - low) / (high - low)
    m = upsample(np.asarray(moisture, dtype=np.float32), row_coords, col_coords)
    weights = cover_weights(codes, row_coords, col_coords, tile_w, rng)

    k = tile_w / REFERENCE_TILE_PX
    cells = lambda *sizes: tuple(size * k for size in sizes)
    patches = fractal_noise(shape, cells(64, 32, 16), rng)    # broad variation in color
    detail = fractal_noise(shape, cells(6, 3, 1.5), rng)      # fine grain
    ridges = 1 - np.abs(fractal_noise(shape, cells(16, 8, 4, 2), rng))
    hue = fractal_noise(shape, cells(12, 6), rng)             # meadow color shifts
    near_water = box_blur(weights[WATER_C], tile_w // 2)

    # Ground color of each cover.
    water = mix(DEEP_WATER, SHALLOW_WATER, np.maximum((e / WATER_LEVEL) ** 2, 1 - weights[WATER_C]) + 0.15 * patches)
    sand = mix(DRY_SAND, WET_SAND, np.maximum(m * 0.6, near_water * 1.5))
    grass = mix(DRY_GRASS, LUSH_GRASS, m + 0.25 * patches + 0.15 * hue)
    grass = grass + (np.asarray(GRASS_TAN, dtype=np.float32) - grass) * np.clip(-patches * 1.5, 0, 0.6)[..., None]
    grass = grass + (np.asarray(ALPINE_GRASS, dtype=np.float32) - grass) * smoothstep(0.45, 0.7, e)[..., None]
    rock = mix(LOW_ROCK, HIGH_ROCK, (e - 0.6) / 0.4) * (1 - RIDGE_STRENGTH / 2 + RIDGE_STRENGTH * ridges)[..., None]
    snow_patches = smoothstep(0, 0.12, e - SNOW_LINE + 0.05 * detail - 0.06 * ridges)
    rock = rock + (np.asarray(SNOW, dtype=np.float32) - rock) * snow_patches[..., None]
    floor = np.broadcast_to(np.asarray(FOREST_FLOOR, dtype=np.float32), shape + (3,))
    # Snowfields: rock shows through along the ridges and gullies.
    snow = mix(HIGH_ROCK, SNOW, smoothstep(0.15, 0.55, detail * 0.5 + 0.9 - 0.6 * (1 - ridges)))

    image = np.zeros(shape + (3,), dtype=np.float32)
    for layer, color in enumerate((water, sand, grass, floor, rock, snow)):
        if weights[layer].any():   # e.g. no peaks on this map: no snow
            image += weights[layer][..., None] * color

    # Fine texture on land; water stays smooth.
    land = 1 - weights[WATER_C]
    image *= (1 + land * (MOTTLE * patches + GRAIN * detail))[..., None]

    # Eroded relief on rock and snow: each gully lit on one side, shaded on the other.
    gy, gx = np.gradient(ridges * ROCK_RELIEF * k)
    rock_light = np.clip(lit_from_north_west(gx, gy), 0.5, 1.4)
    snow_light = np.minimum(rock_light, 1.05)   # snow is already bright: shade it, don't blow it out
    image *= (1 + weights[ROCK_C] * (rock_light - 1) + weights[SNOW_C] * (snow_light - 1))[..., None]

    # Tree crowns and their shadows.
    coverage, canopy, shadow = trees(weights[FOREST_C], weights[GRASS_C], m, patches, rng, k)
    image *= (1 - (1 - TREE_SHADOW) * shadow * (1 - coverage))[..., None]
    image = image * (1 - coverage[..., None]) + canopy * coverage[..., None]

    # Sunlight and shade. Water is drawn flat, the way a lake looks from above.
    water_surface = low + WATER_LEVEL * (high - low)
    flat_water = height * land + water_surface * weights[WATER_C]
    light = hillshade(flat_water, k) * occlusion(flat_water, OCCLUSION_SPREAD * tile_w)
    light = np.where(weights[SNOW_C] > 0, np.minimum(light, 1 + (light - 1) * 0.4), light)   # no glowing snow
    image *= light[..., None]

    # A little desaturation and haze, like a photo taken from high up.
    grey = image.mean(axis=2, keepdims=True)
    image = image + (grey - image) * DESATURATE
    image = image + (np.asarray(HAZE, dtype=np.float32) - image) * HAZE_AMOUNT

    return (np.clip(image, 0, 1) * 255).astype(np.uint8)
