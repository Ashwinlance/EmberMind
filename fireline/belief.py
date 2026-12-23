"""Headline feature: fog of war + learning while watching + active sensing.

Truth world : the real simulated fire, with HIDDEN parameter offsets (spread multiplier, wind bias).
Belief      : N particles, each a full fire grid + its own guess of the hidden parameters.
Sensors     : watchtowers (line of sight over the DEM, so ridges hide fire), units (2-cell radius),
              one drone (3-cell radius footprint, battery + recharge).
Every 10 minutes:
  1. advance every particle with the same unit actions as the truth;
  2. weight each particle by how well it matches what the sensors saw (detection 90%, false alarm 2%);
  3. resample when too few particles carry the weight, jitter the survivors' parameters;
  4. rescue: if even the best particle misses most confirmed fire, nudge all grids toward it;
  5. doubt map = p_burn * (1 - p_burn) * value; the drone flies to the footprint with the most doubt;
  6. the optimiser plans on the most likely particle, not on the truth.
"""
from __future__ import annotations

import math

import numpy as np

from .agents import Unit
from .grid import CELL_M
from .sim import BURNED, BURNING, UNBURNED, DIRS, nb
from .strategy import Optimised
from .world import World

P_DETECT, P_FALSE = 0.9, 0.02
DRONE_CELLS = 40    # max cells the drone flies per 10-min step (24 km/h average incl. hovering; same as comms relay)
RESCUE = False      # rescue nudging; off by default (tested: it erases the learning signal)
PRIOR = dict(ros_mult=(0.6, 1.6), wind_bias=(-40.0, 40.0))


def viewshed(elev, tower, height=20.0, max_range=30):
    """Cells visible from a tower: no terrain above the sight line (sampled)."""
    Hh, Ww = elev.shape
    rr, cc = np.mgrid[0:Hh, 0:Ww]
    r0, c0 = tower
    z0 = elev[r0, c0] + height
    vis = np.zeros((Hh, Ww), bool)
    dist = np.hypot(rr - r0, cc - c0)
    ts = np.linspace(0.05, 0.95, 24)
    zt = elev + 2.0
    blocked = np.zeros((Hh, Ww), bool)
    for t in ts:
        ri = np.rint(r0 + (rr - r0) * t).astype(int)
        ci = np.rint(c0 + (cc - c0) * t).astype(int)
        line = z0 + (zt - z0) * t
        blocked |= elev[ri, ci] > line + 1.0
    vis = (~blocked) & (dist <= max_range)
    return vis


def fly(pos, target, max_cells=DRONE_CELLS):
    """Fly in a straight line toward target, at most max_cells this step (no teleporting).
    Returns (new position, cells flown)."""
    d = math.dist(pos, target)
    if d <= max_cells:
        new = tuple(int(x) for x in target)
    else:                     # (max_cells - 1) keeps the rounded position inside the limit
        k = (max_cells - 1) / d
        new = (int(round(pos[0] + (target[0] - pos[0]) * k)), int(round(pos[1] + (target[1] - pos[1]) * k)))
    return new, math.dist(pos, new)


def disk(shape, center, radius):
    rr, cc = np.mgrid[0:shape[0], 0:shape[1]]
    return (rr - center[0]) ** 2 + (cc - center[1]) ** 2 <= radius ** 2


class FogWorld(World):
    """World where the planner sees only the belief. mode:
    'perfect'       : no fog, planner knows truth and true parameters (upper bound)
    'fog_static'    : fog, particles track the fire but never learn the parameters (prior mean)
    'fog_patrol'    : fog + learning, drone flies a fixed patrol
    'fog_active'    : fog + learning, drone goes where the particles disagree most
    """

    def __init__(self, grid, scenario="steady", mode="fog_active", seed=0, n_particles=30,
                 hidden=dict(ros_mult=1.4, wind_bias=25.0), steps=72, planner=None, **kw):
        super().__init__(grid, scenario, planner or Optimised(), seed=seed, steps=steps, **kw)
        self.strategy.name = mode
        self.mode = mode
        self.hidden = dict(hidden)
        self.state.params.update(hidden)
        self.rng = np.random.default_rng(1000 + seed)
        hi = np.argsort(grid.elevation.ravel())[::-1]
        t1 = np.unravel_index(hi[0], grid.elevation.shape)
        far = [np.unravel_index(i, grid.elevation.shape) for i in hi[:400]]
        t2 = max(far, key=lambda x: (x[0] - t1[0]) ** 2 + (x[1] - t1[1]) ** 2)
        self.towers = [tuple(map(int, t1)), tuple(map(int, t2))]
        self.tower_vis = viewshed(grid.elevation, self.towers[0]) | viewshed(grid.elevation, self.towers[1])
        self.drone = Unit("D1", "drone", tuple(grid.base))
        self.drone_home = False       # True while flying back to base to recharge
        self.patrol = [(16, 16), (16, 48), (48, 48), (48, 16)]
        self.patrol_i = 0
        self.particles, self.logw = [], np.zeros(n_particles)
        for i in range(n_particles):
            p = self.state.copy()
            p.rng = np.random.default_rng(seed * 997 + i)
            if mode == "fog_static":
                p.params.update(ros_mult=1.0, wind_bias=0.0)
            else:
                p.params.update(ros_mult=self.rng.uniform(*PRIOR["ros_mult"]),
                                wind_bias=self.rng.uniform(*PRIOR["wind_bias"]))
            self.particles.append(p)
        self.history = []       # per step: param estimate, nowcast IoU
        self.last_obs = np.zeros_like(self.tower_vis)
        self.drone_reason = ""

    # ----- sensing -----
    def observe(self):
        seen = self.tower_vis.copy()
        for u in self.units:
            seen |= disk(seen.shape, u.pos, 2)
        if self.drone.free:
            seen |= disk(seen.shape, self.drone.pos, 3)
        fire = (self.state.fire == BURNING) | (self.state.fire == BURNED)
        noise = self.rng.random(seen.shape)
        obs = np.where(fire, noise < P_DETECT, noise < P_FALSE)
        return seen, obs

    def belief_map(self):
        w = np.exp(self.logw - self.logw.max()); w /= w.sum()
        pb = np.zeros(self.state.fire.shape)
        for wi, p in zip(w, self.particles):
            pb += wi * ((p.fire == BURNING) | (p.fire == BURNED))
        return pb, w

    def estimate(self):
        _, w = self.belief_map()
        return {k: float(sum(wi * p.params[k] for wi, p in zip(w, self.particles))) for k in PRIOR}

    def _ess(self):
        w = np.exp(self.logw - self.logw.max()); w /= w.sum()
        return 1.0 / (w ** 2).sum()

    def _resample(self):
        w = np.exp(self.logw - self.logw.max()); w /= w.sum()
        n = len(self.particles)
        pos = (self.rng.random() + np.arange(n)) / n
        idx = np.minimum(np.searchsorted(np.cumsum(w), pos), n - 1)
        new = []
        for i in idx:
            p = self.particles[i].copy()
            p.params["ros_mult"] = float(np.clip(p.params["ros_mult"] * np.exp(self.rng.normal(0, 0.05)), 0.4, 2.5))
            p.params["wind_bias"] = float(np.clip(p.params["wind_bias"] + self.rng.normal(0, 4), -90, 90))
            new.append(p)
        self.particles, self.logw = new, np.zeros(n)

    def _drone_target(self, pb):
        doubt = pb * (1 - pb) * (0.5 + self.grid.value)
        if self.mode == "fog_active" and self.verify_requests:
            tgt = self.verify_requests.pop()
            self.verify_requests.clear()
            self.drone_reason = f"D1 -> ({tgt[0]},{tgt[1]}): verifying a held low-confidence decision"
            return tgt
        if self.mode == "fog_patrol":
            self.patrol_i = (self.patrol_i + 1) % len(self.patrol)
            self.drone_reason = "fixed patrol waypoint"
            return self.patrol[self.patrol_i]
        k = np.ones((7, 7))
        from scipy.signal import convolve2d
        score = convolve2d(doubt, k, mode="same")
        tgt = tuple(int(x) for x in np.unravel_index(np.argmax(score), score.shape))
        self.drone_reason = (f"D1 -> ({tgt[0]},{tgt[1]}): particles disagree most here "
                             f"(doubt {score[tgt]:.1f} in 7x7 footprint)")
        return tgt

    # ----- one step -----
    def tick(self):
        if self.mode == "perfect":
            super().tick()
            self.history.append(dict(step=self.state.step, **self.hidden, iou=1.0))
            return
        truth = self.state
        w = self.weather_now
        actions, waiting = [], self.waiting
        if not waiting:           # plan on the most likely particle (planner never sees the truth)
            best = self.particles[int(np.argmax(self.logw))]
            self.state = best.copy()
            self.strategy.plan(self)
            self.state = truth
            for u in self.units:
                actions += u.act(self)
        self.engine.step(self.state, w, actions)
        for u in self.units:
            u.retreat_if_needed(self)
        # drone: flies at most DRONE_CELLS per step, both to its target and back to base
        if waiting:
            self.drone_reason = "D1 at base: units and drone have not been called out yet"
        elif self.drone.free and self.drone_home:
            self.drone.pos, dc = fly(self.drone.pos, tuple(self.grid.base))
            self.drone.log["dist_m"] += dc * CELL_M
            self.drone_reason = "D1 flying back to base to recharge"
            if self.drone.pos == tuple(self.grid.base):
                self.drone_home, self.drone.cooldown = False, self.drone.p["cooldown"]
        elif self.drone.free:
            pb, _ = self.belief_map()
            tgt = self._drone_target(pb)
            self.drone.pos, dc = fly(self.drone.pos, tgt)
            self.drone.log["dist_m"] += dc * CELL_M
            self.drone.load -= 1
            self.drone.log["active"] += 1
            # head home while the battery still covers the trip (one step of charge per DRONE_CELLS cells)
            if self.drone.load <= math.ceil(math.dist(self.drone.pos, self.grid.base) / DRONE_CELLS):
                self.drone_home = True
        else:
            self.drone.act(self)
        # particle filter
        seen, obs = self.observe()
        self.last_obs = seen
        for i, p in enumerate(self.particles):
            self.engine.step(p, w, actions)
            pf = ((p.fire == BURNING) | (p.fire == BURNED))[seen]
            o = obs[seen]
            ll = np.where(pf, np.where(o, np.log(P_DETECT), np.log(1 - P_DETECT)),
                          np.where(o, np.log(P_FALSE), np.log(1 - P_FALSE)))
            self.logw[i] += ll.sum() * 0.25          # tempered likelihood (avoid instant collapse)
        if self.mode != "fog_static" and self._ess() < len(self.particles) / 2:
            self._resample()
        # rescue only: if even the most likely particle misses most of the confirmed fire, the belief
        # has lost track, so nudge every particle toward it (nudging every step erases the learning signal)
        confirmed = seen & obs
        best = self.particles[int(np.argmax(self.logw))]
        missed = (confirmed & (best.fire == UNBURNED)).sum() / max(confirmed.sum(), 1)
        self.rescues = getattr(self, "rescues", 0)
        if RESCUE and missed > 0.7 and confirmed.sum() >= 15:
            self.rescues += 1
            for p in self.particles:
                m = confirmed & (p.fire == UNBURNED)
                if m.any():
                    rr, cc = np.nonzero(m)
                    self.engine.ignite(p, rr, cc, p.t_min, self.engine.ros(p, w, noise=False))
        pb, _ = self.belief_map()
        tf = (truth.fire == BURNING) | (truth.fire == BURNED)
        bf = pb > 0.5
        iou = (tf & bf).sum() / max((tf | bf).sum(), 1)
        self.history.append(dict(step=self.state.step, **self.estimate(), iou=float(iou)))
        if self.contained_at is None and not self.engine.active_front(self.state).any():
            self.contained_at = self.state.step * 10
        self.burned_curve.append(self.burned_ha())
        if getattr(self, "comms", None):
            self.comms.update()


FOG_MODES = ("perfect", "fog_static", "fog_patrol", "fog_active")


def _fog_row(grid, scenario, mode, seed, steps):
    import pandas as pd
    w = FogWorld(grid, scenario, mode, seed=seed, steps=steps).run()
    h = pd.DataFrame(w.history)
    last = h.iloc[-1]
    e1 = h[h.step == 6].iloc[0] if (h.step == 6).any() else last
    return dict(mode=mode, seed=seed, burned_ha=w.burned_ha(),
                ros_err_1h=abs(e1["ros_mult"] - w.hidden["ros_mult"]),
                wind_err_1h=abs(e1["wind_bias"] - w.hidden["wind_bias"]),
                ros_mult_err=abs(last["ros_mult"] - w.hidden["ros_mult"]),
                wind_bias_err=abs(last["wind_bias"] - w.hidden["wind_bias"]),
                mean_nowcast_iou=h["iou"].mean())


def compare_fog(grid, scenario="steady", seeds=3, steps=48, out="reports/fog_of_war.md", workers=1):
    import pandas as pd
    from .evaluate import run_many
    rows = run_many(_fog_row, [(grid, scenario, m, s, steps) for s in range(seeds) for m in FOG_MODES], workers)
    df = pd.DataFrame(rows)
    t = df.groupby("mode")[["burned_ha", "ros_err_1h", "wind_err_1h", "ros_mult_err", "wind_bias_err",
                            "mean_nowcast_iou"]].mean() \
        .loc[["perfect", "fog_static", "fog_patrol", "fog_active"]].round(3)
    md = ["# Fog of war: value of information (SIMULATED)", "",
          f"Scenario `{scenario}`, {seeds} seeds, {steps} steps. Hidden truth: spread x1.4, wind bias +25°.",
          "Planner sees only the belief, except in `perfect`.", "",
          "| mode | burned ha | spread error @1h | wind error @1h (°) | spread error @end | wind error @end (°) | mean belief IoU |",
          "|---|---|---|---|---|---|---|"]
    md += [f"| {k} | {r.burned_ha} | {r.ros_err_1h} | {r.wind_err_1h} | {r.ros_mult_err} | {r.wind_bias_err} | {r.mean_nowcast_iou} |"
           for k, r in t.iterrows()]
    md += ["", "Errors are absolute differences between the belief's estimate and the hidden truth.",
           "`perfect` is the upper bound; the gap to it is the value of information."]
    open(out, "w", encoding="utf-8").write("\n".join(md))
    return t
