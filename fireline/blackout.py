"""Blackout, step 2: clean packets -> where is the fire now, and which cells will it reach in the next 3 and 6 steps.

A particle filter, like the fog-of-war one in belief.py: many complete simulated fires ("particles") run side by side
with the fitted spread rule and the wind from the packets, and the packets decide which of them to believe.
What is different here, and why:
  - every source has its own reliability table, learned on CAL01 at the tuning cutoffs (calibrate());
  - weights are LOCAL: each part of the map keeps the fires that match the packets near it. With one weight per whole
    fire, no simulated fire out of 200 fits a 2,000-cell fire everywhere, and all but one would be thrown away;
  - each particle also carries its own pace (spread faster or slower than the fitted rule), selected the same way;
  - all particles are stepped together as one array, with the same rule as sim.FittedEngine.

A packet is compared with the simulated fire at the step it was MEASURED, but only if it had ARRIVED by the cutoff
(packets.visible). For each cutoff the filter starts again from step 0, so late packets find their right place.
The forecast keeps the last known wind: a wind shift after the cutoff cannot be known.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter

from . import packets
from .grid import H, W
from .organisers import RAW, TUNE_CUTOFFS, cell_rc, load_truth
from .sim import BURNED, BURNING, DIRS, UNBURNED, make_engine, nb

HORIZONS = (3, 6)
# Chosen on CAL01 at cutoffs 18, 30 and 42 only (54 and 66 were not scored before these were fixed)
PARTICLES = 200
NEAR = 6.0            # cells: how far a packet's word counts (Gaussian width)
TRUST = 0.2           # packets near each other are not independent witnesses, so each counts for this much
PACE = 0.5            # spread of the particles' pace (log scale)
BLUR = 0.7            # cells: smooths the last sampling noise out of the chances
YES = dict(burning_now=0.35, affected_now=0.5, new_affected_3=0.25, new_affected_6=0.35)   # chance that counts as a yes
BINS = np.array([.05, .15, .25, .35, .45, .55, .65, .75, .85])     # heat classes of the reliability tables
POOL = 20             # each source's table starts from this many readings of the average source
CALIB_STEP = max(TUNE_CUTOFFS) + max(HORIZONS)      # 48: nothing later than this is used to learn the sensors


# ---- how far can each source be trusted? ------------------------------------------------------------------
def label_readings(heat, truth):
    """True state of the cell each packet looked at (0 clear, 1 burning, 2 burned, -1 unknown), from the CAL01 truth at
    the tuning cutoffs. A cell that stays clear until step k was clear before it; one that burned out stays burned out;
    one caught in the last 3 steps is still burning, because every cell burns for at least 4 steps."""
    e, r, c = (heat[k].to_numpy() for k in ("event_step", "r", "c"))
    out = np.full(len(heat), -1)
    for only_burning in (False, True):
        for k, t in truth.items():
            hit, burn, n3, n6 = (t[x][r, c] for x in ("affected_now", "burning_now", "new_affected_3", "new_affected_6"))
            if only_burning:
                out[((e == k) & burn) | ((e == k + 3) & n3) | ((e == k + 6) & n6 & ~n3)] = BURNING
            else:
                out[((e <= k) & ~hit) | ((e <= k + 3) & ~hit & ~n3) | ((e <= k + 6) & ~hit & ~n6)] = UNBURNED
                out[(e >= k) & hit & ~burn] = BURNED
    return out


def calibrate(raw=RAW, thermal=None, weather=None):
    """Reliability of each source from CAL01: {source: 3 x 10 table, chance of a heat class given the cell's state}.
    Uses the truth at cutoffs 18, 30 and 42 and packets that arrived by step 48. Returns (tables, summary)."""
    if thermal is None:
        thermal, weather = packets.load(raw)
    heat = packets.prepare(thermal, weather, "CAL01", CALIB_STEP)["heat"]
    lab, cls = label_readings(heat, load_truth(raw)), np.digitize(heat["x"], BINS)
    count = lambda m: np.array([np.bincount(cls[m & (lab == s)], minlength=len(BINS) + 1) for s in (0, 1, 2)], float)
    pool = count(np.ones(len(heat), bool)) + 0.5
    pool /= pool.sum(1, keepdims=True)
    tables, rows = {}, []
    for name in packets.SOURCES:
        n = count((heat["source_id"] == name).to_numpy())
        t = n + POOL * pool
        tables[name] = t / t.sum(1, keepdims=True)
        hot = n[:, 7:].sum(1) / np.maximum(n.sum(1), 1)          # classes from 0.65 up
        rows.append(dict(source=name, readings=int(n.sum()), on_fire=int(n[1].sum()), hot_when_burning=hot[1],
                         hot_when_clear=hot[0], hot_when_burned=hot[2]))
    return tables, pd.DataFrame(rows)


def evidence(heat, tables, steps):
    """(step, 3 states, H, W): how strongly the packets speak for each state, compared with "clear" (log ratio)."""
    out = np.zeros((steps + 1, 3, H, W), np.float32)
    cls = np.digitize(heat["x"], BINS)
    e, r, c = (heat[k].to_numpy() for k in ("event_step", "r", "c"))
    for name, t in tables.items():
        m = (heat["source_id"] == name).to_numpy()
        for s in (BURNING, BURNED):
            np.add.at(out, (e[m], s, r[m], c[m]), np.log(t[s] / t[UNBURNED])[cls[m]])
    return out


# ---- the filter -------------------------------------------------------------------------------------------
class Fires:
    """N simulated fires as arrays: state, burning steps left, pace; all (N, H, W)."""

    def __init__(self, grid, start, n, seed):
        self.rng, self.eng, self.n = np.random.default_rng(seed), make_engine(grid), n
        self.lo, self.hi = grid.spread["burn_steps"]
        self.plain = self.eng.init_state([])                    # carries the dry, neutral settings for eng.rate()
        self.fire = np.zeros((n, H, W), np.int8)
        self.left = np.zeros((n, H, W), np.int8)
        pace = np.exp(self.rng.normal(0, PACE, n)) if n > 1 else np.ones(1)
        self.pace = np.broadcast_to(pace.astype(np.float32)[:, None, None], (n, H, W)).copy()
        if start is not None:
            self.light((slice(None), *start), n)

    def light(self, where, count):
        self.fire[where] = BURNING
        self.left[where] = self.rng.integers(self.lo, self.hi + 1, count)

    def step(self, wind):
        """The rule of sim.FittedEngine.step for all fires at once."""
        rate = self.eng.rate(self.plain, wind).astype(np.float32)
        burning = self.fire == BURNING
        push = burning * self.pace
        reach = sum(nb(push * rate[k], -dr, -dc, 0.0) for k, (dr, dc) in enumerate(DIRS))
        new = (self.fire == UNBURNED) & self.eng.burnable & (self.rng.random(reach.shape, np.float32) < 1 - np.exp(-reach))
        self.left[burning] -= 1
        self.fire[burning & (self.left <= 0)] = BURNED
        self.light(new, int(new.sum()))

    def listen(self, ev):
        """Reweigh by one step of packets and redraw: around every cell, fires that match the packets are copied over
        those that do not. Cells far from any packet keep their fires."""
        if not ev.any():
            return
        fit = np.take_along_axis(ev[None], self.fire[:, None].astype(np.int64), 1)[:, 0] * TRUST
        fit = gaussian_filter(fit, (0, NEAR, NEAR), mode="constant", truncate=2.5) * (2 * np.pi * NEAR ** 2)
        fit = (fit - fit.max(0)).reshape(self.n, -1)
        share = np.cumsum(np.exp(fit), 0)
        share /= share[-1]
        draw = (self.rng.random() + np.arange(self.n)) / self.n
        pick = np.repeat(np.arange(self.n)[:, None], H * W, 1)
        for j in np.nonzero(np.ptp(fit, axis=0) > 0.02)[0]:
            pick[:, j] = np.minimum(np.searchsorted(share[:, j], draw), self.n - 1)
        pick = pick.reshape(self.n, H, W)
        self.fire, self.left, self.pace = (np.take_along_axis(a, pick, 0) for a in (self.fire, self.left, self.pace))


def look_ahead(fires, wind):
    """Chance of every cell being newly affected within each horizon, with the wind held as it is now."""
    before, out = fires.fire != UNBURNED, {}
    for h in range(1, max(HORIZONS) + 1):
        fires.step(wind)
        if h in HORIZONS:
            out[f"new_affected_{h}"] = ((fires.fire != UNBURNED) & ~before).mean(0)
    return out


def start_cell(raw, scenario):
    cat = pd.read_csv(Path(raw, "scenario_catalog.csv")).set_index("scenario_id")
    return tuple(int(v) for v in cell_rc(str(cat.loc[scenario, "initial_ignition_cell"])))


def forecast(grid, known, tables, start, seed=0, particles=PARTICLES, use_heat=True):
    """known = packets.prepare(...). Returns {column of the truth file: 64 x 64 chances} plus the mean pace.
    use_heat=False runs the same simulated fires without the thermal packets (a baseline)."""
    f = Fires(grid, start, particles, seed)
    ev = evidence(known["heat"], tables, known["cutoff"]) if use_heat else np.zeros((known["cutoff"] + 1, 3, H, W), np.float32)
    f.listen(ev[0])
    for s in range(known["cutoff"]):
        f.step(known["wind"][s])
        f.listen(ev[s + 1])
    hit = f.fire != UNBURNED
    out = dict(burning_now=(f.fire == BURNING).mean(0), affected_now=hit.mean(0))
    pace = float(f.pace[hit].mean())
    out.update(look_ahead(f, known["wind"][-1]))
    rock = ~grid.burnable
    for k, p in out.items():
        p = np.clip(gaussian_filter(p, BLUR), 0, 1)
        p[rock] = 0.0
        out[k] = p
    return dict(chance=out, pace=pace)


def decide(chance):
    """Chances -> yes / no per cell, without contradictions: burning cells are affected, new cells are not affected yet,
    and whatever is reached within 3 steps is also reached within 6."""
    yes = {k: chance[k] >= YES[k] for k in YES}
    yes["affected_now"] |= yes["burning_now"]
    yes["new_affected_3"] &= ~yes["affected_now"]
    yes["new_affected_6"] = (yes["new_affected_6"] & ~yes["affected_now"]) | yes["new_affected_3"]
    return yes
