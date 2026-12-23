"""Natural-looking pictures of the map, painted from the grid. Drawing only: nothing here feeds back into the simulation.

    painted_ground(grid)   the land cover as natural colours (used where there is no satellite photo)
    flat_map(grid, photo)  the ground of the realistic 2D map: the photo, or the painted ground with hill shading and trees
    paint_frame(...)       one moment of the fire on that map: burnt ground, glowing cells, smoke, colour layer
Edges between cells are roughened by less than half a cell, so every cell's centre still shows that cell's own state.
"""
import base64
import io
from functools import lru_cache

import numpy as np
from PIL import Image, ImageFilter
from scipy.ndimage import gaussian_filter, map_coordinates, shift, zoom

from .geo import H, W
from .grid import GRASS, NONE, PLANT, SCRUB, SHOLA
from .render import heat_bin, hillshade, ramp
from .sim import BREAK, BURNED, BURNING, SUPPRESSED

PX = 12                                       # picture pixels per cell in the 2D map (768 x 768)
# (dry tone, fresh tone) of each land cover, close to how the Nilgiris look in the satellite photo
TONES = {GRASS: ((130, 121, 76), (98, 106, 58)), SHOLA: ((54, 70, 40), (68, 86, 46)), PLANT: ((52, 68, 42), (72, 88, 50)),
         SCRUB: ((112, 106, 66), (84, 94, 54)), NONE: ((126, 119, 106), (106, 101, 90))}
WATER, ROAD = (34, 58, 66), (134, 116, 92)


@lru_cache(maxsize=16)
def noise(n, size, seed):
    """n x n picture of soft random patches about `size` pixels wide, 0-1. Same seed, same picture."""
    m = max(4, int(np.ceil(n / size)) + 3)
    a = np.random.default_rng(seed).random((m, m)).astype(np.float32)
    z = np.asarray(Image.fromarray(a).resize((n, n), Image.BICUBIC, box=(1, 1, 1 + n / size, 1 + n / size)))
    return np.clip((z - z.mean()) / (4 * z.std()) + .5, 0, 1)


@lru_cache(maxsize=4)
def rough_cells(n):
    """For every pixel of an n x n picture: the cell it belongs to (row * 64 + col), with natural instead of straight edges."""
    px = n / H
    at = (np.arange(n) + .5) / px - .5
    r, c = np.meshgrid(at, at, indexing="ij")
    dr, dc = (.45 * (noise(n, px * .8, s) - .5) + .27 * (noise(n, px * .25, s + 1) - .5) for s in (3, 5))    # at most +-0.36 cell
    return (np.clip(np.rint(r + dr), 0, H - 1) * W + np.clip(np.rint(c + dc), 0, W - 1)).astype(np.intp)


def painted_ground(grid, n=1024):
    """n x n x 3 colours (0-255) from land cover, fuel density and moisture; no sunlight or shadow in it."""
    at = rough_cells(n)
    per_pixel = lambda a: np.take(np.asarray(a, np.float32), at)              # noqa: E731
    broad, fine = noise(n, n / 40, 11), .6 * noise(n, 5, 12) + .4 * noise(n, 2.2, 13)
    fresh = np.clip(.55 * broad + .45 * np.clip((per_pixel(grid.moisture) - 8) / 30, 0, 1), 0, 1)[..., None]
    dry, green = (np.array([TONES[k][i] for k in sorted(TONES)], np.float32)[np.take(grid.veg, at)] for i in (0, 1))    # by land-cover code
    rgb = dry * (1 - fresh) + green * fresh
    rgb *= np.where(per_pixel(np.isin(grid.veg, (SHOLA, PLANT))) > 0, 1.12 - .30 * per_pixel(grid.density), 1)[..., None]   # denser forest is darker
    rgb = blur(rgb, n / 900) * (.80 + .40 * fine)[..., None]
    for where, colour, strength in ((grid.road, ROAD, .7), (grid.water, WATER, 1)):
        m = blur(per_pixel(where), n / 500)[..., None] * strength
        rgb = rgb * (1 - m) + np.array(colour, np.float32) * m
    return np.clip(rgb, 0, 255)


def hills_around(grid, n):
    """n x n heights of the 3 x 3 boxes around the map: our own hills mirrored outward. INVENTED, only for the horizon."""
    at = np.linspace(-H - .5, 2 * H - .5, n)
    return map_coordinates(np.asarray(grid.elevation, float), np.meshgrid(at, at, indexing="ij"), order=3, mode="reflect")


def jpeg(rgb, quality=86):
    buf = io.BytesIO()
    Image.fromarray(np.clip(rgb, 0, 255).astype(np.uint8)).save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def jpeg_url(picture):
    """A picture (or JPEG bytes) as text that a web page shows directly: no file, no download."""
    raw = picture if isinstance(picture, bytes) else jpeg(picture)
    return "data:image/jpeg;base64," + base64.b64encode(raw).decode("ascii")


def blur(a, size):
    """Soft edges for a picture (0-255) or a mask (0-1); a fast filter from the picture library."""
    if a.ndim == 3:
        im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        return np.asarray(im.filter(ImageFilter.GaussianBlur(size)), np.float32)
    im = Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))
    return np.asarray(im.filter(ImageFilter.GaussianBlur(size)), np.float32) / 255


def enlarge(a, n):
    """Values per cell -> smooth n x n picture."""
    return np.asarray(Image.fromarray(np.asarray(a, np.float32)).resize((n, n), Image.BILINEAR))


# ---- realistic 2D map -----------------------------------------------------------------------------------
def flat_map(grid, photo=None):
    """The unburnt ground seen from above, 768 x 768. `photo` = the satellite picture of exactly this grid, or None."""
    n = H * PX
    if photo is not None:
        z = np.asarray(photo.convert("RGB").resize((n, n), Image.LANCZOS), np.float32)
        return np.clip(255 * (z / 255) ** .80 * 1.08, 0, 255)                 # the raw photo is rather dark
    rgb, at = painted_ground(grid, n), rough_cells(n)
    light = hillshade(gaussian_filter(np.asarray(grid.elevation, float), 1))  # stronger than real, so the hills can be read
    rgb = rgb * enlarge(np.clip(1 + 2.6 * (light - np.median(light)), .55, 1.45), n)[..., None]
    wood, bush = (np.take(m, at) for m in (np.isin(grid.veg, (SHOLA, PLANT)), grid.veg == SCRUB))
    crowns = np.clip(noise(n, 4.6, 21) * 1.6 - .45, 0, 1) * blur(wood, 1) + np.clip(noise(n, 3.6, 22) * 2.2 - 1.25, 0, 1) * blur(bush, 1)
    dark = np.roll(crowns, (2, -2), (0, 1)) * (1 - crowns)                    # each tree crown throws a shadow
    return np.clip(rgb * (1.12 + .40 * crowns - .55 * dark)[..., None], 0, 255)


def smoke_cover(heat, wind_speed, wind_from):
    """Drawn smoke, 0-1 per half cell: rises from burning cells and drifts the way the simulated wind blows."""
    src = np.repeat(np.repeat(np.asarray(heat, np.float32), 2, 0), 2, 1)
    a = np.radians(wind_from)
    to = np.array([np.cos(a), -np.sin(a)]) * wind_speed                      # (rows south, cols east) per unit of time
    out = np.zeros_like(src)
    for k in range(1, 9):                                                    # older puffs: farther, wider, thinner
        out += shift(gaussian_filter(src, .8 + .55 * k), to * k * .42, order=1) * (1 - k / 9)
    return np.clip(out * .34, 0, .62)


_STOPS = np.array([(70, 10, 4), (176, 34, 6), (238, 88, 12), (255, 150, 34), (255, 214, 104)], np.float32)    # ember -> flame
FLAME = np.stack([np.interp(np.linspace(0, 4, 256), range(5), _STOPS[:, k]) for k in range(3)], -1).astype(np.float32)


def paint_frame(base, fr, layer=None, smoke=True):
    """One moment on `base` (from flat_map): uint8 picture. The states come straight from the simulation's cells;
    `layer` = 0-1 per cell, drawn in the same purple as everywhere. Smoke is for the eye only."""
    n, fire = base.shape[0], np.asarray(fr["fire"])
    out = np.array(base)
    if layer is not None:
        L = np.clip(np.nan_to_num(np.asarray(layer, float)), 0, 1)
        out += (enlarge(L, n)[..., None] * .55) * (np.stack([enlarge(k, n) for k in np.moveaxis(ramp(L), -1, 0)], -1) - out)
    changed = np.isin(fire, (BURNING, BURNED, SUPPRESSED, BREAK))
    if not changed.any():
        return out.astype(np.uint8)
    lit = fire == BURNING
    level = heat_bin(fr["heat"]) if fr.get("heat") is not None else np.full(fire.shape, 2)
    heat = np.where(lit, (level + 1) / 4, 0).astype(np.float32)
    haze = None
    if smoke and lit.any():
        wx = fr.get("weather") or {}
        haze = smoke_cover(heat, float(wx.get("wind_speed", 0)), float(wx.get("wind_from", 0)))
        changed = changed | (haze.reshape(H, 2, W, 2).max((1, 3)) > .01)
    rows, cols = np.where(changed.any(1))[0], np.where(changed.any(0))[0]     # paint only the part of the map that changed
    box = tuple(slice(max(0, k[0] - 3) * PX, min(H, k[-1] + 4) * PX) for k in (rows, cols))
    rgb, at = out[box], rough_cells(n)[box]
    grain = (.5 * noise(n, 6, 31) + .5 * noise(n, 2.4, 32))[box]
    def soft(m): return blur(np.take(m, at), 1)[..., None]                    # noqa: E704
    def cover(colour, strength): rgb[:] = rgb + (colour - rgb) * strength     # noqa: E704

    if (fire == BREAK).any():
        cover(np.array((150, 118, 84), np.float32) * (.75 + .5 * grain)[..., None], soft(fire == BREAK))
    cover(24 + 50 * np.clip(grain * 2.4 - 1.1, 0, 1)[..., None], soft(np.isin(fire, (BURNING, BURNED, SUPPRESSED))) * .94)        # black, grey ash
    if (fire == SUPPRESSED).any():
        cover(np.array((24, 92, 88), np.float32) * (.6 + .8 * grain)[..., None], soft(fire == SUPPRESSED) * .80)
    if lit.any():
        tongues = (.6 * noise(n, 9, 33) + .4 * noise(n, 3.2, 34))[box]
        cover(FLAME[(255 * np.clip(.10 + .62 * np.take(heat, at) + 1.15 * (tongues - .5), 0, 1)).astype(np.uint8)], soft(lit) * .95)
        rgb += enlarge(gaussian_filter(heat, 1.2), n)[box][..., None] * np.array((120, 42, 6), np.float32)                        # firelight around it
    if haze is not None:
        s = enlarge(haze, n)[box] * (.45 + 1.1 * noise(n, 34, 41)[box])
        cover(np.array((190, 184, 178), np.float32), s[..., None])
    return np.clip(out, 0, 255).astype(np.uint8)
