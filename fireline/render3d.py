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
from .render import HEAT_BINS, PALETTE, UNIT_STYLE, fire_labels, heat_bin, layer_for, ramp, trail_xy
from .sim import BREAK, BURNED, BURNING, SUPPRESSED

# ---- one colour code per cell (colours from render.PALETTE, shared with 2D, legend and video) -----------
N_RAMP = 10
RAMP = [tuple(int(v) for v in ramp(i / (N_RAMP - 1))) for i in range(N_RAMP)]   # overlays: purple, never fire-like
CODES = ([("water", PALETTE["water"])]
         + [(n, PALETTE[n]) for n in ("grass", "shola", "plantation", "scrub")]
         + [("road", PALETTE["road"]), ("burned", PALETTE["burned"]), ("firebreak", PALETTE["firebreak"]),
            ("suppressed", PALETTE["suppressed"])]
         + [(f"burning {i}", c) for i, c in enumerate(PALETTE["burning"])]
         + [(f"layer {i}", c) for i, c in enumerate(RAMP)]
         + [("built-up / bare", PALETTE["built"])])
CODE = {name: i for i, (name, _) in enumerate(CODES)}
BURN0, RAMP0 = CODE["burning 0"], CODE["layer 0"]
N_CODES = len(CODES)
SCALE = [[stop, f"rgb{tuple(c)}"] for i, (_, c) in enumerate(CODES) for stop in (i / N_CODES, (i + 1) / N_CODES)]
UNIT_HEIGHT = {"engine": 15.0, "crew": 15.0, "team": 15.0, "drone": 120.0}      # metres above the ground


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
    code[b] = BURN0 + (heat_bin(np.asarray(heat, float)[b]) if heat is not None else 2)
    return code


def _xy(r, c):
    return float(c), float(H - 1 - r)


def face_values(code):
    """Mesh3d intensity: the cell code (uint8, small in JSON) for both triangles of each cell."""
    c = np.asarray(code, np.uint8).ravel()
    return np.concatenate([c, c])


def terrain_figure(grid, height=460):
    """The mesh, built once per grid: vertices at cell corners (65 x 65, corner height = mean of the
    touching cells), 2 triangles per cell. Colours and markers are added by view_3d / animate_3d."""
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
                     colorscale=SCALE, cmin=-0.5, cmax=N_CODES - 0.5, showscale=False, text=hover,   # code k = band k
                     hovertemplate="%{text}<br>%{z:.0f} m<extra></extra>",
                     lighting=dict(ambient=0.5, diffuse=0.85, roughness=0.9, specular=0.05, fresnel=0.1),
                     lightposition=dict(x=-1e5, y=1e5, z=1e5), name="terrain")
    fig = go.Figure(mesh)
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=36, b=0), showlegend=False,
                      uirevision="terrain-oblique",                  # keep the user's camera between updates
                      scene=_scene(grid, 2.5, CAMERAS["oblique"]))
    return fig


CAMERAS = {"oblique": dict(eye=dict(x=0.95, y=-1.1, z=0.7), up=dict(x=0, y=0, z=1)),
           "top": dict(eye=dict(x=0, y=0, z=1.6), up=dict(x=0, y=1, z=0))}
CAMERA_NAMES = ("oblique", "top", "follow fire")


def camera(name="oblique", fire=None):
    """Camera preset. 'follow fire' looks at the centre of the burning cells from closer in."""
    if name == "follow fire" and fire is not None and (np.asarray(fire) == BURNING).any():
        r, c = np.argwhere(np.asarray(fire) == BURNING).mean(0)
        cx, cy = c / (W - 1) - 0.5, (H - 1 - r) / (H - 1) - 0.5          # scene units: the box spans -0.5..0.5
        return dict(center=dict(x=cx, y=cy, z=-0.1), eye=dict(x=cx + 0.45, y=cy - 0.55, z=0.35),
                    up=dict(x=0, y=0, z=1))
    return CAMERAS.get(name, CAMERAS["oblique"])


def _scene(grid, exaggeration, cam):
    z = np.asarray(grid.elevation, float)
    rng = max(float(z.max() - z.min()), 1.0)
    ax = dict(visible=False, showbackground=False)
    return dict(xaxis=ax, yaxis=ax, zaxis=ax, aspectmode="manual", camera=cam, dragmode="turntable",
                aspectratio=dict(x=1, y=1, z=rng / (W * 100.0) * exaggeration))


def wind_vector(wind_from, speed):
    """(east, north) components of where the wind blows TO (wind_from + 180)."""
    t = math.radians(wind_from)
    return -math.sin(t) * speed, -math.cos(t) * speed


def frame_traces(grid, fr, layer=None, ignition=None):
    """The traces that change per step, always the same 7 in the same order (animation frames need that):
    mesh colours, unit trails, live units, failed units, fire labels, wind cone, wind label."""
    z = np.asarray(grid.elevation, float)
    zmax, rng = float(z.max()), max(float(z.max() - z.min()), 1.0)

    def elev(r, c):
        return float(z[int(round(r)), int(round(c))])
    live = [u for u in fr["units"] if not u.get("failed")]
    down = [u for u in fr["units"] if u.get("failed")]
    labels = fire_labels(fr, ignition)
    out = [go.Mesh3d(intensity=face_values(cell_codes(grid, fr["fire"], fr.get("heat"), layer_for(layer, fr))))]
    tx, ty, tk = trail_xy(fr["units"], _xy)
    tz = [None if k is None else elev(H - 1 - y, x) + UNIT_HEIGHT[k] for x, y, k in zip(tx, ty, tk)]
    out.append(go.Scatter3d(x=tx, y=ty, z=tz, mode="lines", name="trails", hoverinfo="skip",
                            line=dict(color=PALETTE["trail"], width=3), opacity=0.8))
    out.append(go.Scatter3d(
        x=[_xy(*u["pos"])[0] for u in live], y=[_xy(*u["pos"])[1] for u in live],
        z=[elev(*u["pos"]) + UNIT_HEIGHT[u["kind"]] for u in live], mode="markers+text", name="units",
        text=[u["id"] for u in live], textposition="top center", textfont=dict(color="white", size=11),
        marker=dict(symbol=[UNIT_STYLE[u["kind"]][0] for u in live], color=[UNIT_STYLE[u["kind"]][1] for u in live],
                    size=6, line=dict(color="black", width=1)),
        hovertext=[f"{u['id']} · {u['task']} · {u.get('reason', '')[:80]}" for u in live], hoverinfo="text"))
    out.append(go.Scatter3d(
        x=[_xy(*u["pos"])[0] for u in down], y=[_xy(*u["pos"])[1] for u in down],
        z=[elev(*u["pos"]) + 15 for u in down], mode="markers+text", name="failed",
        text=[f"{u['id']} DOWN" for u in down], textposition="bottom center", textfont=dict(color="#dddddd", size=11),
        marker=dict(symbol="x", size=7, color=PALETTE["failed"], line=dict(color="black", width=1)),
        hovertext=[f"{u['id']} failed: out of service" for u in down], hoverinfo="text"))
    out.append(go.Scatter3d(
        x=[_xy(r, c)[0] for r, c, _ in labels], y=[_xy(r, c)[1] for r, c, _ in labels],
        z=[elev(r, c) + 0.12 * rng for r, c, _ in labels], mode="text", name="fires",
        text=[f"<b>{t}</b>" for _, _, t in labels], textfont=dict(color="#ffe9d6", size=16), hoverinfo="skip"))
    wx = fr.get("weather") or {"wind_from": 0.0, "wind_speed": 0.0}
    u, v = wind_vector(wx["wind_from"], wx["wind_speed"])
    cx, cy = W - 7.0, H - 7.0
    out.append(go.Cone(x=[cx], y=[cy], z=[zmax + 0.12 * rng], u=[u], v=[v], w=[0], anchor="center",
                       sizemode="raw", sizeref=0.7, showscale=False,
                       colorscale=[[0, PALETTE["wind"]], [1, PALETTE["wind"]]], name="wind",
                       hovertemplate=f"wind {wx['wind_speed']:.0f} m/s from {wx['wind_from']:.0f}°<extra></extra>"))
    out.append(go.Scatter3d(x=[cx], y=[cy], z=[zmax + 0.3 * rng], mode="text", name="wind label",
                            text=[f"wind {wx['wind_speed']:.0f} m/s"], textfont=dict(color=PALETTE["wind"], size=11),
                            hoverinfo="skip"))
    return out


def _star(grid, ignition):
    z = np.asarray(grid.elevation, float)
    rng = max(float(z.max() - z.min()), 1.0)
    x0, y0 = _xy(*ignition)
    return go.Scatter3d(x=[x0], y=[y0], z=[float(z[tuple(ignition)]) + 0.05 * rng], mode="markers+text",
                        text=["★ new fire"], textposition="middle right", name="new fire",
                        textfont=dict(color=PALETTE["new_fire"], size=12), hoverinfo="skip",
                        marker=dict(symbol="diamond", size=7, color=PALETTE["new_fire"],
                                    line=dict(color="black", width=1)))


def view_3d(base, grid, fr, layer=None, ignition=None, title="", exaggeration=2.5, cam="oblique"):
    """Copy of the terrain figure for one frame: cell colours + units + fire labels + new fire + wind."""
    fig = go.Figure(base)
    ft = frame_traces(grid, fr, layer, ignition)
    fig.data[0].intensity = ft[0].intensity
    for tr in ft[1:]:
        fig.add_trace(tr)
    if ignition is not None:
        fig.add_trace(_star(grid, ignition))
    fig.update_layout(scene=_scene(grid, exaggeration, camera(cam, fr["fire"])), uirevision=f"terrain-{cam}",
                      title=dict(text=title, x=0.01, font=dict(size=14)))
    return fig


def animate_3d(base, grid, runs, titles=None, layer=None, ignition=None, exaggeration=2.5, cam="oblique",
               start=0, stride=None, label=lambda t: f"+{t * 10} min", height=480, max_frames=160):
    """Client-side Play: one figure, one 3D scene per run (side by side, stepping together), Plotly frames
    that only carry the changing traces (cell codes as uint8 + markers). `runs` = {name: [snapshots]}."""
    from plotly.subplots import make_subplots
    names = list(runs)
    fig = make_subplots(rows=1, cols=len(names), specs=[[{"type": "scene"}] * len(names)],
                        subplot_titles=[(titles or {}).get(k, k.upper()) for k in names], horizontal_spacing=0.01)
    dyn = []                                             # trace indices that change, in frame order
    for s, k in enumerate(names, 1):
        sid = "scene" if s == 1 else f"scene{s}"
        fr = runs[k][min(start, len(runs[k]) - 1)]
        ft = frame_traces(grid, fr, layer, ignition)
        mesh = go.Mesh3d(base.data[0])
        mesh.update(intensity=ft[0].intensity, scene=sid)
        first = len(fig.data)
        for tr in [mesh, *ft[1:]]:
            tr.update(scene=sid)
            fig.add_trace(tr)
        dyn += list(range(first, first + len(ft)))
        if ignition is not None:
            fig.add_trace(_star(grid, ignition).update(scene=sid))
        fig.update_layout({sid: _scene(grid, exaggeration, camera(cam, fr["fire"]))})
    n = max(len(v) for v in runs.values())
    stride = stride or max(1, math.ceil(n * len(names) / max_frames))     # runs x frames <= max_frames: < 3 MB
    steps = list(range(0, n, stride)) + ([n - 1] if (n - 1) % stride else [])
    frames = []
    for t in steps:
        data = []
        for k in names:
            ft = frame_traces(grid, runs[k][min(t, len(runs[k]) - 1)], layer, ignition)
            data += [go.Mesh3d(intensity=ft[0].intensity), *ft[1:]]
        frames.append(go.Frame(name=str(t), data=data, traces=dyn))
    fig.frames = frames
    play = dict(frame=dict(duration=250, redraw=True), fromcurrent=True, transition=dict(duration=0))
    fig.update_layout(
        height=height, margin=dict(l=0, r=0, t=30, b=0), showlegend=False, uirevision=f"anim-{cam}",
        updatemenus=[dict(type="buttons", direction="left", x=0.0, y=0.0, xanchor="left", yanchor="top",
                          pad=dict(t=4, r=6), showactive=False,
                          buttons=[dict(label="▶ Play", method="animate", args=[None, play]),
                                   dict(label="⏸ Pause", method="animate",
                                        args=[[None], dict(frame=dict(duration=0, redraw=False), mode="immediate")])])],
        sliders=[dict(active=steps.index(min(steps, key=lambda x: abs(x - start))), x=0.16, len=0.84, y=0.0,
                      yanchor="top", pad=dict(t=4), currentvalue=dict(prefix="", visible=True),
                      steps=[dict(label=label(t), method="animate",
                                  args=[[str(t)], dict(frame=dict(duration=0, redraw=True), mode="immediate")])
                             for t in steps])])
    return fig
