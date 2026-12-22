"""3D terrain view (Plotly, offline: Streamlit ships plotly.js, no map tiles, no CDN).

The terrain mesh is built ONCE per grid (`terrain_figure`). A time step only changes the cell colours
(one small integer code per cell) and the markers (`view_3d`), so the step slider and Play never rebuild
the 64 x 64 geometry. Height exaggeration is a scene aspect ratio, not a change to the data.
The mesh is a Mesh3d with one colour per CELL (2 triangles per cell, intensitymode="cell"): a Surface
blends colours between vertices, which drew purple/orange fringes between e.g. water and built-up cells.
Axes: x = column (east), y = 63 - row (north is up), z = metres.
"""
from __future__ import annotations

import math

import numpy as np
import plotly.graph_objects as go

from .grid import GRASS, NONE, PLANT, SCRUB, SHOLA, H, W
from .render import FIRE_RGB, VEG_RGB, fire_labels
from .sim import BREAK, BURNED, BURNING, SUPPRESSED

# ---- one colour code per cell --------------------------------------------------------------------
HEAT_BINS = (100.0, 250.0, 500.0)      # litres still needed to put a burning cell out (fuel load x density)
GLOW = [(140, 35, 0), (220, 75, 0), (255, 145, 20), (255, 230, 90)]      # burning: dark orange -> yellow
N_RAMP = 10
RAMP = [tuple(int(a + (b - a) * i / (N_RAMP - 1)) for a, b in zip((235, 215, 250), (110, 0, 140)))
        for i in range(N_RAMP)]       # overlay layers (risk, newly at risk...): purple, never confused with fire
CODES = ([("water", VEG_RGB[NONE])]
         + [(n, VEG_RGB[k]) for n, k in (("grass", GRASS), ("shola", SHOLA), ("plantation", PLANT), ("scrub", SCRUB))]
         + [("road", (120, 110, 100)), ("burned", FIRE_RGB[BURNED]), ("firebreak", FIRE_RGB[BREAK]),
            ("suppressed", FIRE_RGB[SUPPRESSED])]
         + [(f"burning {i}", c) for i, c in enumerate(GLOW)]
         + [(f"layer {i}", c) for i, c in enumerate(RAMP)]
         + [("built-up / bare", (150, 150, 145))])
CODE = {name: i for i, (name, _) in enumerate(CODES)}
BURN0, RAMP0 = CODE["burning 0"], CODE["layer 0"]
N_CODES = len(CODES)
SCALE = [[stop, f"rgb{c}"] for i, (_, c) in enumerate(CODES) for stop in (i / N_CODES, (i + 1) / N_CODES)]

UNIT_STYLE = {"engine": ("square", "#1f6fd1", 15.0), "crew": ("diamond", "#ffffff", 15.0),
              "drone": ("cross", "#c03cff", 120.0)}      # marker, colour, metres above the ground


def cell_codes(grid, fire, heat=None, layer=None):
    """Colour code per cell: vegetation (or the 0-1 overlay `layer`), with fire states always on top."""
    code = np.full(grid.veg.shape, CODE["built-up / bare"], dtype=np.int16)
    for name, k in (("grass", GRASS), ("shola", SHOLA), ("plantation", PLANT), ("scrub", SCRUB)):
        code[grid.veg == k] = CODE[name]
    code[grid.water] = CODE["water"]
    code[grid.road & (grid.veg != NONE)] = CODE["road"]
    if layer is not None:
        L = np.clip(np.nan_to_num(np.asarray(layer, float)), 0, 1)
        m = L > 0.02
        code[m] = RAMP0 + np.minimum((L[m] * N_RAMP).astype(int), N_RAMP - 1)
    code[fire == BURNED] = CODE["burned"]
    code[fire == BREAK] = CODE["firebreak"]
    code[fire == SUPPRESSED] = CODE["suppressed"]
    b = fire == BURNING
    code[b] = BURN0 + (np.digitize(np.asarray(heat, float)[b], HEAT_BINS) if heat is not None else 2)
    return code


def _xy(r, c):
    return float(c), float(H - 1 - r)


def face_values(code):
    """Mesh3d intensity: the cell code for both triangles of each cell (+0.5 = middle of its colour band)."""
    c = np.asarray(code, float).ravel() + 0.5
    return np.concatenate([c, c])


def terrain_figure(grid, height=460):
    """The mesh, built once per grid: vertices at cell corners (65 x 65, corner height = mean of the
    touching cells), 2 triangles per cell. Colours and markers are added by view_3d."""
    z = np.asarray(grid.elevation, float)
    zp = np.pad(z, 1, mode="edge")
    zc = (zp[:-1, :-1] + zp[1:, :-1] + zp[:-1, 1:] + zp[1:, 1:]) / 4
    R, C = np.mgrid[0:H + 1, 0:W + 1]
    r, c = (a.ravel() for a in np.mgrid[0:H, 0:W])
    v00 = r * (W + 1) + c
    v01, v10 = v00 + 1, v00 + W + 1
    hover = [f"row {min(a, H - 1)}, col {min(b, W - 1)}" for a, b in zip(R.ravel(), C.ravel())]
    mesh = go.Mesh3d(x=(C - 0.5).ravel(), y=(H - 0.5 - R).ravel(), z=zc.ravel(),
                     i=np.concatenate([v00, v00]), j=np.concatenate([v10, v10 + 1]), k=np.concatenate([v10 + 1, v01]),
                     intensity=face_values(cell_codes(grid, np.zeros_like(grid.veg))), intensitymode="cell",
                     colorscale=SCALE, cmin=0, cmax=N_CODES, showscale=False, text=hover,
                     hovertemplate="%{text}<br>%{z:.0f} m<extra></extra>",
                     lighting=dict(ambient=0.5, diffuse=0.85, roughness=0.9, specular=0.05, fresnel=0.1),
                     lightposition=dict(x=-1e5, y=1e5, z=1e5), name="terrain")
    fig = go.Figure(mesh)
    ax = dict(visible=False, showbackground=False)
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=36, b=0), showlegend=False,
                      uirevision="terrain",                          # keep the user's camera between updates
                      scene=dict(xaxis=ax, yaxis=ax, zaxis=ax, aspectmode="manual",
                                 camera=CAMERAS["oblique"], dragmode="turntable"))
    return fig


CAMERAS = {"oblique": dict(eye=dict(x=0.95, y=-1.1, z=0.7), up=dict(x=0, y=0, z=1)),
           "top": dict(eye=dict(x=0, y=0, z=2.1), up=dict(x=0, y=1, z=0))}


def wind_vector(wind_from, speed):
    """(east, north) components of where the wind blows TO (wind_from + 180)."""
    t = math.radians(wind_from)
    return -math.sin(t) * speed, -math.cos(t) * speed


def view_3d(base, grid, fr, layer=None, ignition=None, title="", exaggeration=2.5):
    """Copy of the terrain figure for one frame: surface colours + units + fire labels + new fire + wind."""
    fig = go.Figure(base)
    z = np.asarray(grid.elevation, float)
    zmin, zmax = float(z.min()), float(z.max())
    rng = max(zmax - zmin, 1.0)
    fig.data[0].intensity = face_values(cell_codes(grid, fr["fire"], fr.get("heat"), layer))
    fig.update_layout(scene_aspectratio=dict(x=1, y=1, z=rng / (W * 100.0) * exaggeration),
                      title=dict(text=title, x=0.01, font=dict(size=14)))

    def elev(r, c):
        return float(z[int(r), int(c)])

    live = [u for u in fr["units"] if not u.get("failed")]
    for kind, (sym, col, dz) in UNIT_STYLE.items():
        us = [u for u in live if u["kind"] == kind]
        if us:
            xy = [_xy(*u["pos"]) for u in us]
            fig.add_trace(go.Scatter3d(
                x=[p[0] for p in xy], y=[p[1] for p in xy], z=[elev(*u["pos"]) + dz for u in us],
                mode="markers+text", text=[u["id"] for u in us], textposition="top center",
                textfont=dict(color="white", size=11), name=kind,
                marker=dict(symbol=sym, size=6, color=col, line=dict(color="black", width=1)),
                hovertext=[f"{u['id']} · {u['task']} · {u.get('reason', '')[:80]}" for u in us], hoverinfo="text"))
    down = [u for u in fr["units"] if u.get("failed")]
    if down:
        xy = [_xy(*u["pos"]) for u in down]
        fig.add_trace(go.Scatter3d(
            x=[p[0] for p in xy], y=[p[1] for p in xy], z=[elev(*u["pos"]) + 15 for u in down],
            mode="markers+text", text=[f"{u['id']} DOWN" for u in down], textposition="bottom center",
            textfont=dict(color="#dddddd", size=11), name="failed",
            marker=dict(symbol="x", size=7, color="#9a9a9a", line=dict(color="black", width=1)),
            hovertext=[f"{u['id']} failed: out of service" for u in down], hoverinfo="text"))
    labels = fire_labels(fr["fire"], ignition)
    if labels:
        fig.add_trace(go.Scatter3d(
            x=[_xy(r, c)[0] for r, c, _ in labels], y=[_xy(r, c)[1] for r, c, _ in labels],
            z=[elev(round(r), round(c)) + 0.12 * rng for r, c, _ in labels], mode="text",
            text=[f"<b>{t}</b>" for _, _, t in labels], textfont=dict(color="#ffe9d6", size=16),
            name="fires", hoverinfo="skip"))
    if ignition is not None:
        x0, y0 = _xy(*ignition)
        fig.add_trace(go.Scatter3d(x=[x0], y=[y0], z=[elev(*ignition) + 0.05 * rng], mode="markers+text",
                                   text=["★ new fire"], textposition="middle right",
                                   textfont=dict(color="#ffe600", size=12), name="new fire",
                                   marker=dict(symbol="diamond", size=7, color="#ffe600",
                                               line=dict(color="black", width=1)), hoverinfo="skip"))
    wx = fr.get("weather") or {}
    if wx:
        u, v = wind_vector(wx["wind_from"], wx["wind_speed"])
        cx, cy = W - 7.0, H - 7.0
        fig.add_trace(go.Cone(x=[cx], y=[cy], z=[zmax + 0.12 * rng], u=[u], v=[v], w=[0], anchor="center",
                              sizemode="raw", sizeref=1.0, showscale=False,
                              colorscale=[[0, "#4fc3f7"], [1, "#4fc3f7"]], name="wind",
                              hovertemplate=f"wind {wx['wind_speed']:.0f} m/s from {wx['wind_from']:.0f}°<extra></extra>"))
        fig.add_trace(go.Scatter3d(x=[cx], y=[cy - 4], z=[zmax + 0.12 * rng], mode="text",
                                   text=[f"wind {wx['wind_speed']:.0f} m/s"], textfont=dict(color="#4fc3f7", size=11),
                                   hoverinfo="skip", name="wind label"))
    return fig
