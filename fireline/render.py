"""Frame recording and drawing (used by the UI and the video). Everything local, no map tiles.

One palette (`PALETTE`) for 2D, 3D, the legend and the video. Map colours are identical in light and dark
mode; only text, grid lines and backgrounds change (Plotly templates `fireline_light` / `fireline_dark`).
"""
from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
import plotly.io as pio
from scipy.ndimage import label as cc_label

from .grid import GRASS, NONE, PLANT, SCRUB, SHOLA
from .sim import BREAK, BURNED, BURNING, SUPPRESSED

PALETTE = dict(
    grass=(196, 190, 120), shola=(60, 110, 60), plantation=(110, 140, 70), scrub=(160, 150, 100),
    water=(90, 140, 190), road=(120, 110, 100), built=(150, 150, 145),
    burning=[(140, 35, 0), (220, 75, 0), (255, 145, 20), (255, 230, 90)],   # intensity bins: dark -> bright
    burned=(40, 30, 30), suppressed=(60, 215, 200), firebreak=(230, 230, 230),   # suppressed: turquoise, not water-blue
    overlay=((235, 215, 250), (110, 0, 140)),    # 0-1 overlays (risk, newly at risk, ...): purple, never fire-like
    engine="#1f6fd1", crew="#ffffff", drone="#c03cff", failed="#9a9a9a", new_fire="#ffe600",
    label_bg="rgba(120,0,0,0.75)", wind="#4fc3f7", tower="#ffd400", front="#ff3355", trail="#f2f2f2",
    strategy=dict(baseline="#5a6b8c", original="#9a9a9a", optimised="#ff7a1a", adapted="#ff7a1a",
                  robust="#e0457b", nearest_front="#2f9e8f", no_intervention="#7f7f7f"),
)
HEAT_BINS = (100.0, 250.0, 500.0)       # litres still needed to put a burning cell out (fuel load x density)
VEG_RGB = {GRASS: PALETTE["grass"], SHOLA: PALETTE["shola"], PLANT: PALETTE["plantation"],
           SCRUB: PALETTE["scrub"], NONE: PALETTE["water"]}
FIRE_RGB = {BURNING: PALETTE["burning"][2], BURNED: PALETTE["burned"], SUPPRESSED: PALETTE["suppressed"],
            BREAK: PALETTE["firebreak"]}
UNIT_STYLE = {"engine": ("square", PALETTE["engine"]), "crew": ("diamond", PALETTE["crew"]),
              "team": ("square", PALETTE["engine"]),            # units supplied with the data
              "drone": ("cross", PALETTE["drone"])}           # same symbols in 2D and 3D


def ramp(L):
    """0-1 values -> RGB on the purple overlay ramp (array (..., 3))."""
    lo, hi = (np.array(c, float) for c in PALETTE["overlay"])
    L = np.clip(np.asarray(L, float), 0, 1)[..., None]
    return lo + (hi - lo) * L


def heat_bin(heat):
    """Intensity bin 0-3 per cell (water still needed): 0 = smouldering ... 3 = hottest."""
    return np.digitize(np.asarray(heat, float), HEAT_BINS)


# ---- light / dark Plotly templates (map colours unchanged, only chrome) ---------------------------------
for _name, _fg, _grid in (("fireline_light", "#262730", "#e6e6e6"), ("fireline_dark", "#fafafa", "#3a3d45")):
    pio.templates[_name] = go.layout.Template(layout=dict(
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(color=_fg, size=13),
        title=dict(font=dict(size=14), x=0.01, xanchor="left"),
        colorway=[PALETTE["strategy"][k] for k in ("baseline", "optimised", "original", "robust")],
        xaxis=dict(gridcolor=_grid, zerolinecolor=_grid, linecolor=_grid, automargin=True, title=dict(standoff=8)),   # room for the
        yaxis=dict(gridcolor=_grid, zerolinecolor=_grid, linecolor=_grid, automargin=True, title=dict(standoff=8)),   # axis numbers
        legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0, title=None),
        hoverlabel=dict(font=dict(size=12))))


def template(theme_type=None):
    return "fireline_dark" if theme_type == "dark" else "fireline_light"


# ---- legend shown under every map ---------------------------------------------------------------------
def _chip(rgb, text, shape="square"):
    col = rgb if isinstance(rgb, str) else f"rgb{tuple(rgb)}"
    style = {"square": "border-radius:2px", "round": "border-radius:50%"}.get(shape, "")
    return (f"<span style='white-space:nowrap;margin-right:12px'><span style='display:inline-block;width:11px;"
            f"height:11px;background:{col};border:1px solid #555;{style};vertical-align:-1px'></span> {text}</span>")


def _line(parts):
    return "<div style='font-size:12.5px;line-height:1.9;opacity:0.9'>" + "".join(parts) + "</div>"


def _text(t):
    return f"<span style='margin-right:12px'>{t}</span>"


NATURAL = [_chip((255, 140, 30), "flames, glowing edge = burning"), _chip((52, 48, 46), "black ground, ash = burned"),
           _chip((24, 74, 90), "wet, dark blue-grey ground with light steam = put out"), _chip((158, 132, 100), "bare earth = firebreak")]


def legend_html(overlay=None, view="2D cells", supplied=False):
    """One HTML line: fire states, units, markers, overlay. Same colours in "2D cells" and "3D cells"; the realistic views
    draw the same states as flames, burnt ground, wet ground and bare earth.
    `supplied`: the map has the organisers' units (U1, U2, ...) instead of our engines and crews."""
    if view.startswith("Realistic"):
        parts = [*NATURAL, *([_chip(PALETTE["engine"], "U supplied units")] if supplied else
                             [_chip(PALETTE["engine"], "E engines"), _chip("#d98200", "C crews")]), _chip("#8a22c4", "D drone"),
                 _chip("#8a8f96", "✕ failed unit"), _text("<b>A</b>/<b>B</b> = fires by start time"), _chip("#c79a00", "★ where the new fire started"),
                 _text("drag = turn or move · click, then wheel = zoom" + (" · Shift + drag = move" if view == "Realistic 3D" else ""))]
        return _line(parts + ([_chip(tuple(int(v) for v in ramp(0.8)), f"purple shading = {overlay}")] if overlay else []))
    glow = "".join(f"<span style='display:inline-block;width:8px;height:11px;background:rgb{tuple(c)}'></span>"
                   for c in PALETTE["burning"])
    parts = [f"<span style='white-space:nowrap;margin-right:12px'>{glow} burning (dark → bright = more intense)</span>",
             _chip(PALETTE["burned"], "burned"), _chip(PALETTE["suppressed"], "suppressed"),
             _chip(PALETTE["firebreak"], "firebreak"),
             *([_chip(PALETTE["engine"], "supplied unit ■")] if supplied else
               [_chip(PALETTE["engine"], "engine ■"), _chip(PALETTE["crew"], "crew ◆")]), _chip(PALETTE["drone"], "drone ✚"),
             _chip(PALETTE["failed"], "failed unit ✕"), _chip(PALETTE["new_fire"], "new fire ★"),
             "<span style='margin-right:12px'><b>A</b>/<b>B</b> = fires by start time</span>",
             f"<span style='white-space:nowrap;margin-right:12px'><span style='display:inline-block;width:16px;"
             f"border-top:2px solid {PALETTE['front']};vertical-align:middle'></span> fire front (2D)</span>",
             "<span style='white-space:nowrap;margin-right:12px'><span style='display:inline-block;width:16px;"
             "border-top:2px dotted #999;vertical-align:middle'></span> unit trail (last hour)</span>"]
    if overlay:
        parts.append(_chip(tuple(int(v) for v in ramp(0.8)), f"shading = {overlay}"))
    return _line(parts)


def blackout_legend(view, real=False):
    """Legend of the Blackout tab: the estimated fire, the forecast glow and, for CAL01, the real fire's outline."""
    if view.startswith("Realistic"):
        parts = [_chip((255, 140, 30), "flames = estimated burning now"), _chip((52, 48, 46), "black ground = estimated burned"),
                 _chip((242, 40, 150), "pink glow = chance of new fire within 3 steps"), _chip((60, 110, 255), "blue glow = within 6 steps")]
        if real:
            parts += [_chip("#ffffff", "white line = REAL edge now"), _chip((255, 115, 199), "pink line = real edge after 3 steps"),
                      _chip((89, 158, 255), "blue line = real edge after 6 steps")]
    else:
        parts = [_chip(PALETTE["burning"][2], "estimated burning now"), _chip(PALETTE["burned"], "estimated burned"),
                 _chip(tuple(int(v) for v in ramp(0.8)), "shading = chance of new fire within the chosen steps")]
        if real:
            parts.append(_chip("#ffffff", "white line = REAL edge at the end of the chosen steps"))
    return _line(parts)


# ---- base map and frames ------------------------------------------------------------------------------
def hillshade(elev, az=315, alt=45):
    dy, dx = np.gradient(elev, 100.0)
    slope = np.pi / 2 - np.arctan(np.hypot(dx, dy))
    aspect = np.arctan2(-dx, dy)
    a, z = np.radians(360 - az + 90), np.radians(alt)
    hs = np.sin(z) * np.sin(slope) + np.cos(z) * np.cos(slope) * np.cos(a - aspect)
    return np.clip(hs, 0, 1)


def base_rgb(grid):
    rgb = np.zeros(grid.veg.shape + (3,))
    for k, c in VEG_RGB.items():
        rgb[grid.veg == k] = c
    rgb[(grid.veg == NONE) & ~grid.water] = PALETTE["built"]          # rock, built-up or bare ground is not water
    hs = hillshade(grid.elevation)[..., None]
    rgb = rgb * (0.55 + 0.6 * hs)
    rgb[grid.road] = PALETTE["road"]
    return np.clip(rgb, 0, 255)


def snapshot(world, extra=None):
    s = dict(step=world.state.step, fire=world.state.fire.copy(), burned=world.burned_ha(),
             first=tuple(int(v) for v in world.ignition),    # where fire A started
             heat=np.clip(world.state.heat, 0, 6e4).astype(np.float16),      # water still needed per burning cell = intensity
             contained=world.contained_at,                   # minutes, or None while the fire still spreads
             units=[dict(id=u.id, kind=u.kind, pos=u.pos, load=round(u.load, 1), cap=u.p["capacity"],
                         cooldown=u.cooldown, task=(u.task or {}).get("type", "idle"),
                         failed=bool(getattr(u, "failed", False)),
                         act=getattr(world, "acts", {}).get(u.id),           # (type, row, col) if it treated a cell in this step
                         trail=list(getattr(world, "trails", {}).get(u.id, [])),
                         reason=(u.task or {}).get("reason", "")) for u in world.units],
             weather=dict(world.weather_now), decisions=list(world.decisions[-8:]))
    arr = getattr(world.strategy, "last", {}).get("arrival")
    if arr is not None:                                     # planner's predicted arrival (min), for the layer
        s["arrival"] = np.minimum(arr, 6e4).astype(np.float16)
    if hasattr(world, "particles"):
        pb, _ = world.belief_map()
        s.update(belief=pb, seen=world.last_obs.copy(), drone=world.drone.pos,
                 drone_reason=world.drone_reason, estimate=world.estimate(),
                 truth_params=dict(world.hidden), towers=world.towers)
    if extra:
        s.update(extra)
    return s


def fire_labels(fr, ignition=None):
    """(row, col, name) for each burning fire: B = the one grown from the second ignition, A = the first,
    A + B once they have burnt into each other."""
    fire = fr["fire"]
    burnt = np.isin(fire, (BURNING, BURNED, SUPPRESSED))
    lab, n = cc_label(burnt, structure=np.ones((3, 3), int))
    kb = lab[tuple(ignition)] if ignition else 0
    name_b = "A + B" if kb and lab[tuple(fr["first"])] == kb else "B (new)"
    out = []
    for k in range(1, n + 1):
        cells = np.argwhere((lab == k) & (fire == BURNING))
        if len(cells):
            r_, c_ = cells.mean(0)
            out.append((float(r_), float(c_), name_b if k == kb else "A"))
    return out


def frame_rgb(base, fire, layer=None, layer_alpha=0.55, heat=None):
    """2D map image: base map, optional 0-1 overlay (purple ramp), fire states; burning cells by intensity."""
    rgb = base.copy()
    if layer is not None:
        L = np.clip(np.nan_to_num(np.asarray(layer, float)), 0, 1)[..., None]
        rgb = rgb * (1 - layer_alpha * L) + ramp(L[..., 0]) * layer_alpha * L
    for k, c in FIRE_RGB.items():
        rgb[fire == k] = c
    if heat is not None:
        b = fire == BURNING
        rgb[b] = np.array(PALETTE["burning"], float)[heat_bin(np.asarray(heat, float)[b])]
    return np.clip(rgb, 0, 255).astype(np.uint8)


def arrival_layer(fr, horizon=180):
    """0-1 layer from the planner's predicted fire arrival: 1 = now, 0 = beyond `horizon` minutes (or none)."""
    a = fr.get("arrival")
    if a is None:
        return None
    a = np.asarray(a, float)
    return np.where(np.isfinite(a), 1 - np.clip(a / horizon, 0, 1), 0)


def layer_for(layer, fr):
    """A layer is an array, None, or a function of the frame (e.g. arrival_layer)."""
    return layer(fr) if callable(layer) else layer


def trail_xy(units, to_xy):
    """One line trace's points for all unit trails, segments separated by None."""
    xs, ys, ks = [], [], []
    for u in units:
        pts = u.get("trail", [])
        if len(pts) > 1:
            for p in pts:
                x, y = to_xy(*p)
                xs.append(x); ys.append(y); ks.append(u["kind"])
            xs.append(None); ys.append(None); ks.append(None)
    return xs, ys, ks


# ---- KPI header -----------------------------------------------------------------------------------------
ARROWS = "↑↗→↘↓↙←↖"


def wind_arrow(wind_from):
    """Arrow pointing where the wind blows TO (wind_from + 180), north up."""
    return ARROWS[int(((wind_from + 180) % 360 + 22.5) // 45) % 8]


def kpis(fr):
    """Header numbers for one frame: burned, contained (minutes or None), units active / total, wind."""
    us = fr["units"]
    c = fr.get("contained")
    w = fr.get("weather") or {}
    return dict(burned_ha=int(fr["burned"]), contained_min=c if c is not None and c <= fr["step"] * 10 else None,
                units_active=sum(1 for u in us if not u.get("failed") and not u.get("cooldown")),
                units_total=len(us), units_down=sum(1 for u in us if u.get("failed")),
                wind_speed=float(w.get("wind_speed", 0.0)), wind_from=float(w.get("wind_from", 0.0)),
                arrow=wind_arrow(float(w.get("wind_from", 0.0))))
