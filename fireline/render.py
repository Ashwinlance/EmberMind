"""Frame recording and drawing (used by the UI). Everything local, no map tiles."""
from __future__ import annotations

import numpy as np
from scipy.ndimage import label as cc_label

from .grid import GRASS, NONE, PLANT, SCRUB, SHOLA
from .sim import BREAK, BURNED, BURNING, SUPPRESSED

VEG_RGB = {GRASS: (196, 190, 120), SHOLA: (60, 110, 60), PLANT: (110, 140, 70), SCRUB: (160, 150, 100),
           NONE: (90, 140, 190)}
FIRE_RGB = {BURNING: (255, 80, 0), BURNED: (40, 30, 30), SUPPRESSED: (90, 160, 255), BREAK: (230, 230, 230)}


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
    hs = hillshade(grid.elevation)[..., None]
    rgb = rgb * (0.55 + 0.6 * hs)
    rgb[grid.road] = (120, 110, 100)
    return np.clip(rgb, 0, 255)


def snapshot(world, extra=None):
    s = dict(step=world.state.step, fire=world.state.fire.copy(), burned=world.burned_ha(),
             heat=world.state.heat.astype(np.float16),      # water still needed per burning cell = intensity
             units=[dict(id=u.id, kind=u.kind, pos=u.pos, load=round(u.load, 1), cap=u.p["capacity"],
                         cooldown=u.cooldown, task=(u.task or {}).get("type", "idle"),
                         failed=bool(getattr(u, "failed", False)),
                         reason=(u.task or {}).get("reason", "")) for u in world.units],
             weather=dict(world.weather_now), decisions=list(world.decisions[-8:]))
    if hasattr(world, "particles"):
        pb, _ = world.belief_map()
        s.update(belief=pb, seen=world.last_obs.copy(), drone=world.drone.pos,
                 drone_reason=world.drone_reason, estimate=world.estimate(),
                 truth_params=dict(world.hidden), towers=world.towers)
    if extra:
        s.update(extra)
    return s


def fire_labels(fire, ignition=None):
    """(row, col, name) for each burning fire: B = the one grown from the second ignition, A = the first."""
    burnt = np.isin(fire, (BURNING, BURNED, SUPPRESSED))
    lab, n = cc_label(burnt, structure=np.ones((3, 3), int))
    kb = lab[tuple(ignition)] if ignition else 0
    out = []
    for k in range(1, n + 1):
        cells = np.argwhere((lab == k) & (fire == BURNING))
        if len(cells):
            r_, c_ = cells.mean(0)
            out.append((float(r_), float(c_), "B (new)" if k == kb else "A"))
    return out


def frame_rgb(base, fire, layer=None, layer_alpha=0.55):
    rgb = base.copy()
    if layer is not None:        # 0-1 overlay in red/yellow
        L = np.clip(layer, 0, 1)[..., None]
        heat = np.stack([np.full_like(layer, 255), 220 * (1 - np.clip(layer, 0, 1)), np.zeros_like(layer)], -1)
        rgb = rgb * (1 - layer_alpha * L) + heat * layer_alpha * L
    for k, c in FIRE_RGB.items():
        rgb[fire == k] = c
    return rgb.astype(np.uint8)
