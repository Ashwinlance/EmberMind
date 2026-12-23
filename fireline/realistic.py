"""Realistic 3D view: hands the simulation's own frames to the three.js scene in `scene3d/scene.js` (offline).

This file only packs data; scene.js only draws it. Nothing here feeds back into the simulation.
    ground(grid)        heights every 33 m + satellite photo of the box, and a coarser ring of land around it.
                        Without a photo of this map (the organisers' data, the synthetic grid): the grid itself,
                        painted (paint.py), with invented hills around it that the view labels as invented.
    run_data(...)       one byte per cell per step (fire state, or intensity while burning) + units + labels
    scene_data(...)     everything for one view: ground, 1-3 runs side by side, optional colour layer
    show_scene(...)     puts the view in the Streamlit page
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import zlib
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter, map_coordinates, zoom

from .geo import H, W, bounds, load_area
from .grid import NONE
from .paint import flat_map, hills_around, jpeg, jpeg_url, painted_ground
from .render import fire_labels, heat_bin, layer_for
from .sim import BURNING

HERE = Path(__file__).with_name("scene3d")
SCENE_FILES = ("textures.js", "shaders.js", "scene.js")
OPEN = Path("data/raw/open")
DEM, LANDCOVER = "Copernicus_DSM_10_*.tif", "ESA_WorldCover_*.tif"
PAINTED = "ground painted from the land-cover map, no photo"
EXAGGERATION = 1.6                   # heights are drawn 1.6 x taller; written under every view
BURNING0 = 10                        # code of a burning cell = 10 + intensity bin 0..3; other states keep their number
NOTE = ("fire is computed on 100 m cells · flames, smoke, trees and vehicles are illustrative, not to scale · "
        "{photo} · heights ×{ex:g}")


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _pack(a) -> str:
    return _b64(zlib.compress(np.ascontiguousarray(a).tobytes(), 6))


# ---- the ground ------------------------------------------------------------------------------------------
def dem_heights(box, n, folder=OPEN):
    """n x n heights (m) of the real terrain; the first and last samples lie exactly on the box edges."""
    import rasterio
    from rasterio.windows import Window
    w, s, e, north = box
    path = sorted(Path(folder).glob(DEM))[0]
    with rasterio.open(path) as r:
        t = r.transform                                                  # pixel positions of the box edges
        c0, c1, r0, r1 = (w - t.c) / t.a, (e - t.c) / t.a, (north - t.f) / t.e, (s - t.f) / t.e
        pad = 3
        win = Window(int(c0) - pad, int(r0) - pad, int(c1 - c0) + 2 * pad + 2, int(r1 - r0) + 2 * pad + 2)
        z = r.read(1, window=win, boundless=True, fill_value=0).astype(float)
    rr, cc = np.meshgrid(np.linspace(r0, r1, n) - win.row_off - .5, np.linspace(c0, c1, n) - win.col_off - .5, indexing="ij")
    return map_coordinates(z, [rr, cc], order=1, mode="nearest")


def water_mask(box, folder=OPEN, n=320):
    """n x n map of open water (255) from the 10 m land cover, so the lake has its real shore line."""
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.transform import from_bounds
    from rasterio.vrt import WarpedVRT
    with rasterio.open(sorted(Path(folder).glob(LANDCOVER))[0]) as r, WarpedVRT(
            r, crs="EPSG:4326", transform=from_bounds(*box, n, n), width=n, height=n, resampling=Resampling.nearest) as v:
        return np.where(v.read(1) == 80, 255, 0).astype(np.uint8)        # 80 = permanent water


def _photo_info(folder=OPEN):
    p = Path(folder) / "satellite_box.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() and (p.parent / "satellite_box.jpg").exists() else None


def _same_place(grid, heights):
    """Is this DEM cut the ground the simulation runs on? (the synthetic test grid is not)"""
    n = heights.shape[0]
    at = (np.arange(H) + .5) / H * (n - 1)
    z = map_coordinates(heights, np.meshgrid(at, at, indexing="ij"), order=1)
    return float(np.abs(z - grid.elevation).mean()) < 25


def photo_of(grid, folder=OPEN):
    """(photo bytes, its label, DEM heights) if photo and heights show exactly this grid's land, else None."""
    box, info = list(bounds(load_area())), _photo_info(folder)
    if not info or not np.allclose(info["bounds"], box, atol=1e-6) or not list(Path(folder).glob(DEM)):
        return None
    near = dem_heights(box, 193, folder)
    if not _same_place(grid, near):
        return None
    return (Path(folder) / "satellite_box.jpg").read_bytes(), f"photo: Sentinel-2, {info['date']}", near


def flat_ground(grid, folder=OPEN):
    """(ground picture of the realistic 2D map, its label)"""
    own = photo_of(grid, folder)
    return (flat_map(grid, Image.open(io.BytesIO(own[0]))), own[1]) if own else (flat_map(grid), PAINTED)


def ground(grid, folder=OPEN):
    """Terrain for the scene. `real` says whether the photo and the DEM are used."""
    own, box, far = photo_of(grid, folder), list(bounds(load_area())), None
    water = zoom(np.asarray(grid.water, float), 5, order=1) * 255
    if own:
        raw, label, near = own
        water = water_mask(box, folder)
        ring = Path(folder) / "satellite_around.jpg"
        if ring.exists():                                                # 3 x 3 boxes of land around ours, for the horizon
            w, s, e, n = box
            z = dem_heights([w - (e - w), s - (n - s), e + (e - w), n + (n - s)], 193, folder)
            far = dict(n=193, heights=_pack(np.round((z - z.min()) * 10).astype("<u2")), photo=jpeg_url(ring.read_bytes()),
                       offset=round(float(near.min() - z.min()), 1))
    else:
        r = np.linspace(-.5, H - .5, 129)
        near = map_coordinates(np.asarray(grid.elevation, float), np.meshgrid(r, r, indexing="ij"), order=3, mode="reflect")
        rgb = painted_ground(grid)
        raw, label = jpeg(rgb), PAINTED + " · hills outside the white line are invented"
        z = hills_around(grid, 193)
        small = np.asarray(Image.fromarray(rgb.astype(np.uint8)).resize((256, 256), Image.LANCZOS))
        wide = np.pad(small, ((256, 256), (256, 256), (0, 0)), mode="symmetric")
        wide = gaussian_filter(wide.astype(float), (1.6, 1.6, 0))
        far = dict(n=193, heights=_pack(np.round((z - z.min()) * 10).astype("<u2")), photo=jpeg_url(jpeg(wide, 80)),
                   offset=round(float(near.min() - z.min()), 1), invented=True)
    veg = np.where(np.asarray(grid.water), NONE, grid.veg).astype(np.uint8)
    density = (np.clip(np.asarray(grid.density, float), 0, 1) * 255).astype(np.uint8)      # more fuel = more plants
    d = dict(n=near.shape[0], heights=_pack(np.round((near - near.min()) * 10).astype("<u2")), exaggeration=EXAGGERATION,
             photo=jpeg_url(raw), veg=_b64(veg.tobytes()), density=_b64(density.tobytes()),
             water=_pack(np.asarray(water).astype(np.uint8)), around=far, label=label, real=bool(own))
    d["id"] = hashlib.md5(json.dumps(d, sort_keys=True).encode()).hexdigest()[:12]
    return d


# ---- the runs --------------------------------------------------------------------------------------------
def cell_bytes(fire, heat=None):
    """One byte per cell: the simulation's state number, or 10 + intensity bin while the cell burns."""
    fire = np.asarray(fire)
    hot = heat_bin(heat) if heat is not None else np.full(fire.shape, 2)
    return np.where(fire == BURNING, BURNING0 + hot, fire).astype(np.uint8)


def _act(u):
    """[1 water or 2 digging, row, col] when the simulation treated a cell with this unit in this step, else 0."""
    a = u.get("act")
    return [1 if a[0] == "suppress" and u["kind"] != "crew" else 2, a[1], a[2]] if a else 0


def run_data(frames, title, layer=None, ignition=None, star=True, relative_time=False):
    """One run. Layers follow the 2D/3D rule: an array, None, or a function of the frame (predicted arrival)."""
    steps = []
    for i, fr in enumerate(frames):
        wx = fr["weather"]
        steps.append(dict(t=(i if relative_time else fr["step"]) * 10, burned=int(fr["burned"]),
                          contained=fr.get("contained") is not None, star=bool(ignition) and star,
                          wind=[round(float(wx["wind_speed"]), 1), round(float(wx["wind_from"]), 1)],
                          units=[[u["id"], u["kind"], round(float(u["pos"][0]), 2), round(float(u["pos"][1]), 2),
                                  int(bool(u.get("failed"))), _act(u)] for u in fr["units"]],
                          labels=[[round(r, 1), round(c, 1), name] for r, c, name in fire_labels(fr, ignition)]))
    layers = None
    if layer is not None:
        maps = [layer_for(layer, fr) for fr in (frames if callable(layer) else frames[:1])]
        if any(m is not None for m in maps):                             # the baseline predicts nothing: no layer
            blank = np.zeros((H, W))
            layers = _pack(np.stack([np.round(np.clip(np.nan_to_num(blank if m is None else np.asarray(m, float)), 0, 1) * 255)
                                     for m in maps]).astype(np.uint8))
    return dict(title=title, codes=_pack(np.stack([cell_bytes(f["fire"], f.get("heat")) for f in frames])), steps=steps,
                layers=layers, star=[int(v) for v in ignition] if ignition else None)


def scene_data(land, runs, titles, layer=None, ignition=None, start=0, height=520, minutes="t={t} min", live=None,
               relative_time=False, replay=None):
    """Everything scene.js needs. `runs` = {name: [snapshot, ...]}; `live` marks an incident that grows step by step,
    so the view glides from the old state to the new one instead of starting again; a new `replay` value restarts it."""
    rs = [run_data(fr, titles[k], layer, ignition, relative_time=relative_time) for k, fr in runs.items()]
    runs_id = hashlib.md5(json.dumps([[r["codes"], r["steps"]] for r in rs]).encode()).hexdigest()[:12]
    full = hashlib.md5((runs_id + str([r["layers"] for r in rs])).encode()).hexdigest()[:12]
    return dict(ground=land, runs=rs, runs_id=runs_id, id=full, start=int(start), height=int(height), minutes=minutes,
                live=live, replay=replay, note=NOTE.format(photo=land["label"], ex=land["exaggeration"]))


# ---- the page --------------------------------------------------------------------------------------------
def scene_js() -> str:
    """three.js (MIT, stored in the project) followed by our scene: one script, nothing loaded from the internet."""
    return "\n".join((HERE / f).read_text(encoding="utf-8") for f in ("three.min.js", *SCENE_FILES))


@lru_cache(maxsize=1)
def _component():
    import streamlit as st
    return st.components.v2.component("fireline_scene", js=scene_js())


def show_scene(data, key):
    return _component()(data=data, key=key, height=data["height"])
