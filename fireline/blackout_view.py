"""One Blackout forecast as a moment the map views can draw: the estimated fire at the cutoff, the chance of new cells in the
next 3 and 6 steps and, for CAL01 only, the real fire. Shows forecasts, never makes or tunes them (that is blackout.py)."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.ndimage import grey_dilation

from . import blackout as B, packets
from .blackout_score import rate
from .grid import H, W
from .organisers import RAW, load_truth
from .sim import BURNED, BURNING, NONBURN, UNBURNED

WITH_TRUTH = "CAL01"                                       # the only scenario whose real fire was supplied


def available(raw=RAW):
    """{scenario: [cutoff steps]} from the organisers' checkpoint list, or {} if their files are not on this computer."""
    p = Path(raw, "checkpoints.csv")
    if not p.exists():
        return {}
    cp = pd.read_csv(p)
    found = {s: sorted(int(k) for k in g["cutoff_step"].unique()) for s, g in cp.groupby("scenario_id")}
    return dict(sorted(found.items(), key=lambda x: x[0] != WITH_TRUTH))              # the scenario with a truth file first


def as_frame(grid, burning, affected, step, wind):
    """Yes / no maps -> a frame like the simulation's snapshots, without units (the Blackout data has none)."""
    fire = np.where(burning, BURNING, np.where(affected, BURNED, np.where(grid.burnable, UNBURNED, NONBURN))).astype(np.int8)
    return dict(step=int(step), fire=fire, burned=int((burning | affected).sum()), heat=np.where(burning, 300.0, 0.0),
                contained=None, units=[], weather=dict(wind))


def moment(grid, scenario, cutoff, raw=RAW, seed=0, particles=B.PARTICLES):
    """-> dict(frame, chance, yes, real, scores). `real` and `scores` are None without a truth file.
    The truth is opened only after the forecast is finished, and the forecast never sees it."""
    thermal, weather = packets.load(raw)
    known = packets.prepare(thermal, weather, scenario, cutoff)
    tables = B.calibrate(raw, thermal, weather)[0]
    chance = B.forecast(grid, known, tables, B.start_cell(raw, scenario), seed, particles)["chance"]
    yes = B.decide(chance)
    out = dict(frame=as_frame(grid, yes["burning_now"], yes["affected_now"], cutoff, known["wind"][-1]), chance=chance, yes=yes,
               real=None, scores=None)
    if scenario == WITH_TRUTH:
        out["real"] = load_truth(raw, (cutoff,))[cutoff]
        m = out["real"]["burnable"]
        out["scores"] = {k: rate(chance[k][m], yes[k][m], out["real"][k][m]) for k in B.YES}
    return out


def glow(m, horizons=B.HORIZONS):
    """The three maps scene_data() draws: chance at +3, chance at +6, and the real fire as steps of one height map
    (1 = burnt at the cutoff, 0.67 = reached by +3, 0.33 = reached by +6), so its outlines are the edges between them."""
    none = np.zeros((H, W))
    now = m["yes"]["affected_now"]                         # the glow is only about NEW cells
    maps = [np.where(now, 0, m["chance"][f"new_affected_{h}"]) if h in horizons else none for h in B.HORIZONS]
    real = none
    if m["real"]:
        t = m["real"]
        real = np.select([t["affected_now"], t["new_affected_3"] & (3 in horizons), t["new_affected_6"] & (6 in horizons)], [1, 2 / 3, 1 / 3], 0.0)
        real = np.where(t["burnable"], real, grey_dilation(real, 3))       # rock never burns: it takes its neighbours' value, not a ring of its own
    return [*maps, real]
