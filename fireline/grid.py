"""Grid conventions and the GridStack.

Grid: 64 x 64 cells, 100 m per cell (1 cell = 1 ha), row 0 = north edge, col 0 = west edge.
Time step: 10 minutes.

`synthetic_nilgiris()` builds a Nilgiris-style TEST grid (ridges, grassland, shola, plantation,
a reservoir and a road) so the engine can be built before the real datasets arrive.
When the core datasets arrive, build a GridStack from them with the same fields.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

import numpy as np
from scipy.ndimage import gaussian_filter

H = W = 64
CELL_M = 100.0
DT_MIN = 10.0

# Vegetation classes
NONE, GRASS, SHOLA, PLANT, SCRUB = 0, 1, 2, 3, 4
VEG_NAMES = {NONE: "non-burnable", GRASS: "grassland", SHOLA: "shola forest",
             PLANT: "plantation", SCRUB: "scrub"}

# ASSUMED fuel parameters (document in docs/methodology.md, tune on historical data if provided)
#   ros0  : base rate of spread on flat ground, no wind, dry fuel (m/min)
#   mx    : moisture of extinction (%)  -> no spread at or above it
#   res   : residence time, how long a cell burns (min)
#   load  : fuel load (kg/m2) -> sets how much water a burning cell needs
#   value : ecological / asset value used for prioritisation
#   brk   : 10-min steps for one crew to cut a firebreak through the cell
FUELS = {
    NONE:  dict(ros0=0.0,  mx=1.0,  res=0,  load=0.0, value=0.0, brk=1),
    GRASS: dict(ros0=10.0, mx=15.0, res=10, load=0.5, value=1.0, brk=1),
    SHOLA: dict(ros0=1.0,  mx=30.0, res=60, load=3.0, value=3.0, brk=3),
    PLANT: dict(ros0=4.0,  mx=25.0, res=40, load=2.0, value=2.0, brk=2),
    SCRUB: dict(ros0=3.0,  mx=20.0, res=20, load=1.0, value=1.0, brk=2),
}


def fuel_map(veg: np.ndarray, key: str) -> np.ndarray:
    lut = np.array([FUELS[k][key] for k in range(len(FUELS))], dtype=float)
    return lut[veg]


@dataclass
class GridStack:
    elevation: np.ndarray      # m
    slope: np.ndarray          # deg
    aspect: np.ndarray         # deg, clockwise from north, downslope direction
    veg: np.ndarray            # int class
    density: np.ndarray        # 0-1
    moisture: np.ndarray       # fuel moisture %
    water: np.ndarray          # bool, impassable and non-burnable
    road: np.ndarray           # bool
    base: tuple                # (r, c) unit base / refill point
    name: str = "grid"
    area: dict | None = None   # where the grid sits on Earth (None = no known place)
    units: list | None = None  # units supplied with the data (None = our assumed engines and crews)
    spread: dict | None = None     # spread rule fitted on supplied history (None = our physics formula)
    scenarios: dict | None = None  # scenario values for this map (None = the built-in ones)

    @property
    def burnable(self) -> np.ndarray:
        return (self.veg != NONE) & ~self.water & (self.density > 0)

    @property
    def value(self) -> np.ndarray:
        return fuel_map(self.veg, "value")

    @property
    def veg_names(self) -> dict:
        """Class names for this map: the organisers' files say forest / grass / shrub / rock."""
        return {NONE: "rock", GRASS: "grass", SHOLA: "forest", SCRUB: "shrub"} if self.spread else VEG_NAMES

    def data_hash(self) -> str:
        h = hashlib.sha256()
        for k in ("elevation", "veg", "density", "moisture", "water", "road"):
            h.update(np.ascontiguousarray(getattr(self, k)).tobytes())
        h.update(json.dumps(list(self.base)).encode())
        if self.units or self.spread:                       # results depend on them too (older maps keep their hash)
            h.update(json.dumps([self.units, self.spread], sort_keys=True).encode())
        return h.hexdigest()[:16]


def slope_aspect(elev: np.ndarray, cell=CELL_M):
    dzdr, dzdc = np.gradient(elev, cell)          # d/d(row) points south, d/d(col) east
    slope = np.degrees(np.arctan(np.hypot(dzdr, dzdc)))
    # downslope direction: -gradient. north component = +dzdr (row grows south), east = -dzdc
    aspect = (np.degrees(np.arctan2(-dzdc, dzdr)) + 360) % 360
    return slope, aspect


def _smooth_noise(rng, sigma):
    n = gaussian_filter(rng.standard_normal((H, W)), sigma)
    return (n - n.mean()) / (n.std() + 1e-9)


def synthetic_nilgiris(seed: int = 7) -> GridStack:
    """Nilgiris-style test terrain. LABEL: synthetic, for development only."""
    rng = np.random.default_rng(seed)
    rr, cc = np.mgrid[0:H, 0:W]
    elev = np.full((H, W), 2000.0)
    # a NE-SW ridge plus a few hills and a valley
    ridge = np.exp(-(((rr - 0.6 * cc - 10) / 9.0) ** 2)) * 350
    elev += ridge
    for (r0, c0, a, s) in [(15, 45, 300, 8), (48, 20, 250, 10), (50, 52, 200, 7)]:
        elev += a * np.exp(-((rr - r0) ** 2 + (cc - c0) ** 2) / (2 * s * s))
    elev += 40 * _smooth_noise(rng, 3)
    slope, aspect = slope_aspect(elev)

    # vegetation: grass on high open slopes, shola in folds/valleys, plantation patches, scrub low
    fold = gaussian_filter(elev, 4) - elev            # >0 in hollows
    patch = _smooth_noise(rng, 5)
    veg = np.full((H, W), GRASS)
    veg[fold > 8] = SHOLA
    veg[(patch > 0.8) & (veg == GRASS)] = PLANT
    veg[(elev < 2030) & (veg == GRASS)] = SCRUB

    # reservoir in the lowest area
    water = elev < np.percentile(elev, 3)
    # road: a gentle west-east line with a bend
    road = np.zeros((H, W), bool)
    for c in range(W):
        r = int(round(56 - 6 * np.sin(c / 12)))
        road[r, c] = True

    density = np.select([veg == GRASS, veg == SHOLA, veg == PLANT, veg == SCRUB],
                        [0.8, 0.95, 0.7, 0.6], 0.0)
    density = np.clip(density + 0.08 * _smooth_noise(rng, 2), 0.05, 1.0)
    density[road] = 0.15                                 # roads burn weakly, but do burn
    moisture = np.select([veg == GRASS, veg == SHOLA, veg == PLANT, veg == SCRUB],
                         [7.0, 22.0, 11.0, 9.0], 30.0)
    moisture = np.clip(moisture + 1.0 * _smooth_noise(rng, 3), 3, 40)
    veg[water] = NONE
    density[water] = 0.0
    road[water] = False

    base_r = int(round(56 - 6 * np.sin(2 / 12)))
    return GridStack(elev, slope, aspect, veg.astype(np.int8), density, moisture,
                     water, road, base=(base_r, 2), name=f"synthetic_nilgiris_seed{seed}")


def weather_danger(weather: dict) -> float:
    """Fire-danger factor 0.3-1.0 from temperature, humidity, wind and rain
    (same terms as comms.danger_level, minus 20 points per mm of rain in the step)."""
    t, rh = float(weather.get("temp_c", 24.0)), float(weather.get("rh_pct", 35.0))
    ws, rain = float(weather.get("wind_speed", 4.0)), float(weather.get("rain_mm", 0.0))
    idx = 1.6 * (t - 10) + 0.9 * (60 - rh) + 3.0 * ws - 20.0 * rain
    return float(np.clip(idx / 100.0, 0.3, 1.0))


def fuel_chance(grid: GridStack) -> np.ndarray:
    """Fitted chance (0-1) that fire enters each cell from one burning neighbour, no wind, along the cell's own slope."""
    c = grid.spread
    z = (c["intercept"] + c["fuel_density"] * grid.density + c["moisture"] * grid.moisture / 100
         + c["slope_deg"] * np.clip(grid.slope, 0, 30))
    return 1 / (1 + np.exp(-z))


def rule_risk_index(grid: GridStack, weather: dict | None = None) -> np.ndarray:
    """Rule-based risk (0-1) used until the ML model is ready: dryness x fuel x slope.

    With `weather` it also reacts to the day, so it changes when the wind changes:
      - windward slopes score higher: wind blowing UP a slope drives fire fastest
        (exponential in wind speed, like the spread engine, scaled by slope up to 30 deg);
      - the result saturates smoothly toward 1 (1 - exp(-1.5 x)) instead of being clipped;
      - the whole map scales with weather_danger() (temperature, humidity, wind, rain).
    Without `weather` it is the original static index."""
    ros0 = fuel_map(grid.veg, "ros0")
    mx = fuel_map(grid.veg, "mx")
    dry = np.clip(1 - grid.moisture / np.maximum(mx, 1e-6), 0, 1)
    r = ros0 * np.sqrt(grid.density) * dry * (1 + grid.slope / 30)
    if grid.spread:                # spread fitted on supplied history: use it instead of our assumed fuel numbers
        r = np.where(grid.burnable, fuel_chance(grid), 0.0)
    r = r / (r.max() + 1e-9)       # 0-1 against the no-wind map, so a stronger wind can raise the level
    if weather is not None:
        from .sim import C_WIND
        # aspect = downslope direction; it faces the wind when aspect == wind_from (wind then blows uphill)
        facing = np.cos(np.radians(grid.aspect - float(weather.get("wind_from", 0.0))))
        expo = np.exp(C_WIND * float(weather.get("wind_speed", 0.0)) * facing * np.clip(grid.slope, 0, 30) / 30)
        r = (1 - np.exp(-1.5 * r * expo)) * weather_danger(weather)    # saturates smoothly below 1 (no ties)
    return np.where(grid.burnable, r, 0.0)
