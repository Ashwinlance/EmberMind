"""Physics-based fire-spread engine (simplified; NOT an operational forecast).

ROS for spread from cell i into neighbour j (m/min):
    ROS_ij = ROS0(fuel_j) * sqrt(density_j) * f_moisture(m_j / mx_j) * f_wind * f_slope * noise
f_moisture: Rothermel damping 1 - 2.59r + 5.11r^2 - 3.52r^3  (0 at extinction)
f_wind    : exp(C_WIND * V * cos(angle between spread direction and wind-TO direction))
f_slope   : exp(C_SLOPE * slope angle along the spread direction), clipped to +-30 deg
Time-correct: each burning cell accumulates progress (m) toward each of its 8 neighbours;
a neighbour ignites when progress >= distance (100 m or 141.4 m). Progress carries over between
10-min steps, and each step is split into sub-steps so fast fires can cross several cells.

Maps with a spread rule fitted on supplied history (`grid.spread`) use FittedEngine instead: same states, actions
and calls, but a neighbour catches fire by chance, with the fitted chance per 10-min step. make_engine() picks.

Wind convention: weather["wind_from"] is the direction the wind blows FROM, clockwise from north.
Fire is pushed toward wind_from + 180.
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

import numpy as np

from .grid import CELL_M, DT_MIN, GridStack, fuel_map

UNBURNED, BURNING, BURNED, SUPPRESSED, NONBURN, BREAK = range(6)
STATE_NAMES = ["unburned", "burning", "burned", "suppressed", "non-burnable", "firebreak"]

DIRS = [(-1, 0), (-1, 1), (0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1)]
DIST = np.array([CELL_M * math.hypot(dr, dc) for dr, dc in DIRS])
BEARING = np.array([(math.degrees(math.atan2(dc, -dr)) + 360) % 360 for dr, dc in DIRS])

C_WIND = 0.12     # per m/s   (assumed, Alexandridis-style exponential)
C_SLOPE = 0.05    # per degree (assumed)
PACE = 2.0        # FittedEngine: with this pace the planner's 1-hour forecast is as large as simulated fires (tested)
HEAT_PER_LOAD = 300.0   # litres of water needed per kg/m2 of fuel (assumed)


def nb(a: np.ndarray, dr: int, dc: int, fill) -> np.ndarray:
    """out[r, c] = a[r + dr, c + dc]; cells outside the grid get `fill`."""
    out = np.full_like(a, fill)
    Hh, Ww = a.shape[-2:]
    out[..., max(0, -dr):Hh - max(0, dr), max(0, -dc):Ww - max(0, dc)] = \
        a[..., max(0, dr):Hh - max(0, -dr), max(0, dc):Ww - max(0, -dc)]
    return out


def moisture_damping(m, mx):
    r = np.clip(m / np.maximum(mx, 1e-6), 0, 1)
    eta = 1 - 2.59 * r + 5.11 * r ** 2 - 3.52 * r ** 3
    return np.where(r >= 1, 0.0, np.clip(eta, 0, 1))


@dataclass
class SimState:
    step: int
    fire: np.ndarray          # int8 cell state
    t_ignite: np.ndarray      # minutes since start (inf = never)
    heat: np.ndarray          # litres of water still needed to put a burning cell out
    progress: np.ndarray      # (8, H, W) metres of spread toward each neighbour
    wet: np.ndarray           # extra fuel moisture % from rain / wetting (decays)
    brk: np.ndarray           # firebreak work done (steps)
    t_out: np.ndarray         # minute the cell burns out
    rng: np.random.Generator
    params: dict = field(default_factory=lambda: dict(ros_mult=1.0, wind_bias=0.0, moist_off=0.0))

    @property
    def t_min(self) -> float:
        return self.step * DT_MIN

    def copy(self) -> "SimState":
        return copy.deepcopy(self)


class Engine:
    def __init__(self, grid: GridStack, noise_sigma: float = 0.0):
        self.g = grid
        self.noise_sigma = noise_sigma
        self.ros0 = fuel_map(grid.veg, "ros0")
        self.mx = fuel_map(grid.veg, "mx")
        self.res = fuel_map(grid.veg, "res")
        self.load = fuel_map(grid.veg, "load")
        self.brk_need = fuel_map(grid.veg, "brk")
        self.burnable = grid.burnable
        # slope factor per direction (source cell -> neighbour)
        fs = np.empty((8,) + grid.elevation.shape)
        for k, (dr, dc) in enumerate(DIRS):
            dz = nb(grid.elevation, dr, dc, np.nan) - grid.elevation
            ang = np.degrees(np.arctan(dz / DIST[k]))
            fs[k] = np.exp(C_SLOPE * np.clip(np.nan_to_num(ang), -30, 30))
        self.f_slope = fs

    # ---------- state ----------
    def init_state(self, ignitions, seed=0, params=None) -> SimState:
        shp = self.g.elevation.shape
        fire = np.where(self.burnable, UNBURNED, NONBURN).astype(np.int8)
        st = SimState(0, fire, np.full(shp, np.inf), np.zeros(shp), np.zeros((8,) + shp),
                      np.zeros(shp), np.zeros(shp), np.full(shp, np.inf), np.random.default_rng(seed))
        if params:
            st.params.update(params)
        ros = self.ros(st, {}, noise=False)
        for (r, c) in ignitions:
            self.ignite(st, np.array([r]), np.array([c]), 0.0, ros)
        return st

    def ignite(self, st, rr, cc, t, ros):
        m = np.zeros_like(st.fire, bool)
        m[rr, cc] = True
        m &= st.fire == UNBURNED
        st.fire[m] = BURNING
        st.t_ignite[m] = t
        st.heat[m] = HEAT_PER_LOAD * self.load[m] * np.sqrt(self.g.density[m])
        # a cell keeps burning for its residence time PLUS the time its head fire needs to cross it,
        # so slow fires on 100 m cells still advance (capped at 6 h)
        head = np.maximum(ros[:, m].max(axis=0), 0.3)
        st.t_out[m] = t + np.minimum(self.res[m] + DIST[1] / head, 360.0)
        return m

    # ---------- physics ----------
    def ros(self, st: SimState, weather: dict, noise: bool = True) -> np.ndarray:
        """(8, H, W) rate of spread from each cell toward each neighbour (m/min)."""
        p = st.params
        m = self.g.moisture + st.wet + p.get("moist_off", 0.0)
        base = self.ros0 * np.sqrt(self.g.density) * moisture_damping(m, self.mx) * p.get("ros_mult", 1.0)
        if noise and self.noise_sigma > 0:
            base = base * st.rng.lognormal(0.0, self.noise_sigma, base.shape)
        base = np.where(self.burnable, base, 0.0)
        V = float(weather.get("wind_speed", 0.0))
        wind_to = (float(weather.get("wind_from", 0.0)) + p.get("wind_bias", 0.0) + 180.0) % 360
        out = np.empty((8,) + base.shape)
        for k, (dr, dc) in enumerate(DIRS):
            fw = math.exp(C_WIND * V * math.cos(math.radians(BEARING[k] - wind_to)))
            out[k] = nb(base, dr, dc, 0.0) * fw * self.f_slope[k]
        return out

    def apply_actions(self, st: SimState, actions):
        for a in actions or []:
            kind, r, c = a["type"], a["r"], a["c"]
            if kind == "suppress" and st.fire[r, c] == BURNING:
                st.heat[r, c] -= a["amount"]
                if st.heat[r, c] <= 0:
                    st.fire[r, c] = SUPPRESSED
                    st.progress[:, r, c] = 0
            elif kind == "break" and st.fire[r, c] == UNBURNED:
                st.brk[r, c] += a.get("amount", 1.0)
                if st.brk[r, c] >= self.brk_need[r, c]:
                    st.fire[r, c] = BREAK
            elif kind == "wet" and st.fire[r, c] == UNBURNED:
                st.wet[r, c] += a["amount"] / 100.0      # 100 L per +1 % moisture (assumed)

    def step(self, st: SimState, weather: dict, actions=None, noise: bool = True) -> dict:
        """Advance one 10-minute step in place. Returns events."""
        self.apply_actions(st, actions)
        rain = float(weather.get("rain_mm", 0.0))
        st.wet = np.minimum(st.wet * 0.97 + 3.0 * rain, 40.0)
        ros = self.ros(st, weather, noise)
        burning = st.fire == BURNING
        maxr = float(ros[:, burning].max()) if burning.any() else 0.0
        nsub = int(min(20, max(1, math.ceil(maxr * DT_MIN / 50.0))))
        h = DT_MIN / nsub
        t0 = st.t_min
        new_total = 0
        for s in range(nsub):
            tsub = t0 + s * h
            burning = st.fire == BURNING
            out = burning & (tsub >= st.t_out)
            st.fire[out] = BURNED
            st.progress[:, out] = 0
            burning &= ~out
            st.progress += ros * h * burning[None]
            unb = st.fire == UNBURNED
            new = np.zeros_like(unb)
            for k, (dr, dc) in enumerate(DIRS):
                reached = burning & (st.progress[k] >= DIST[k])
                new |= nb(reached, -dr, -dc, False)
            new &= unb
            if new.any():
                rr, cc = np.nonzero(new)
                self.ignite(st, rr, cc, tsub + h, ros)
                new_total += int(new.sum())
        st.step += 1
        return {"step": st.step, "new_ignitions": new_total, "substeps": nsub}

    # ---------- helpers ----------
    def active_front(self, st: SimState) -> np.ndarray:
        """Burning cells that still have an unburned burnable neighbour."""
        unb = st.fire == UNBURNED
        has = np.zeros_like(unb)
        for dr, dc in DIRS:
            has |= nb(unb, dr, dc, False)
        return (st.fire == BURNING) & has


class FittedEngine(Engine):
    """Spread fitted on the organisers' historical_transitions.csv (organisers.fit_spread):
        p = chance that ONE burning neighbour sets a cell alight within one 10-min step (logistic in fuel density,
        fuel moisture, slope, wind toward the cell, diagonal). Several burning neighbours act independently.
    A cell burns for 4 to 7 steps, drawn at random (estimated from CAL01). `noise_sigma` is not used: the chance
    itself is the randomness. Every step draws whole-map random fields, so two strategies with the same seed meet
    the same luck."""

    def __init__(self, grid: GridStack, noise_sigma: float = 0.0):
        super().__init__(grid, noise_sigma)
        c = self.c = grid.spread
        self.brk_need = np.ones_like(self.brk_need)          # supplied units treat one cell per step (assumed)
        fixed = c["intercept"] + c["fuel_density"] * grid.density
        self.fixed = np.empty((8,) + grid.elevation.shape)
        for k, (dr, dc) in enumerate(DIRS):
            dz = nb(grid.elevation, dr, dc, np.nan) - grid.elevation
            up = np.clip(np.nan_to_num(np.degrees(np.arctan(dz / DIST[k]))), -30, 30)     # history covers +-30 deg
            self.fixed[k] = nb(fixed, dr, dc, 0.0) + c["slope_deg"] * up + c["diagonal"] * (DIST[k] > 120)

    def rate(self, st: SimState, weather: dict) -> np.ndarray:
        """(8, H, W) ignitions per 10-min step from each cell toward each neighbour; chance = 1 - exp(-rate)."""
        p, c = st.params, self.c
        wet = c["moisture"] * (self.g.moisture + st.wet + p.get("moist_off", 0.0)) / 100      # grid moisture is in %
        V = float(weather.get("wind_speed", 0.0))
        wind_to = (float(weather.get("wind_from", 0.0)) + p.get("wind_bias", 0.0) + 180.0) % 360
        out = np.empty_like(self.fixed)
        for k, (dr, dc) in enumerate(DIRS):
            z = self.fixed[k] + nb(wet, dr, dc, 0.0) \
                + c["wind_toward_target_ms"] * V * math.cos(math.radians(BEARING[k] - wind_to))
            out[k] = np.where(nb(self.burnable, dr, dc, False), np.logaddexp(0.0, z), 0.0)       # = -ln(1 - p)
        return out * p.get("ros_mult", 1.0)

    def ros(self, st: SimState, weather: dict, noise: bool = True) -> np.ndarray:
        """Average speed (m/min) that gives the planner's shortest-path forecast the pace of the real spread."""
        return self.rate(st, weather) * DIST[:, None, None] / DT_MIN * PACE

    def ignite(self, st, rr, cc, t, ros=None):
        lo, hi = self.c["burn_steps"]
        burn = st.rng.integers(lo, hi + 1, st.fire.shape)
        m = super().ignite(st, rr, cc, t, np.zeros((8,) + st.fire.shape))
        st.t_out[m] = t + burn[m] * DT_MIN
        return m

    def step(self, st: SimState, weather: dict, actions=None, noise: bool = True) -> dict:
        """One 10-minute step in place. noise=False: a cell catches fire once its chance passes one half."""
        self.apply_actions(st, actions)
        st.wet = np.minimum(st.wet * 0.97 + 3.0 * float(weather.get("rain_mm", 0.0)), 40.0)
        rate = self.rate(st, weather) * (st.fire == BURNING)
        reach = sum(nb(rate[k], -dr, -dc, 0.0) for k, (dr, dc) in enumerate(DIRS))      # from all burning neighbours
        luck = st.rng.random(st.fire.shape) if noise else 0.5
        rr, cc = np.nonzero((st.fire == UNBURNED) & (luck < 1 - np.exp(-reach)))
        st.step += 1
        self.ignite(st, rr, cc, st.t_min)
        st.fire[(st.fire == BURNING) & (st.t_out <= st.t_min)] = BURNED
        return {"step": st.step, "new_ignitions": len(rr), "substeps": 1}


def make_engine(grid: GridStack, noise_sigma: float = 0.0) -> Engine:
    return (FittedEngine if grid.spread else Engine)(grid, noise_sigma)
