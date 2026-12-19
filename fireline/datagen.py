"""SYNTHETIC stand-in for the organisers' datasets, so the preprocessing and ML pipeline can be built
and tested before the real data arrives. It writes deliberately messy raw files (missing values,
duplicates, mixed units, mixed date formats, mixed class labels) plus a hidden clean truth, so the
pipeline's effectiveness can be measured. Replace data/raw/core/ with the real files when provided."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .grid import GRASS, NONE, PLANT, SCRUB, SHOLA, synthetic_nilgiris

VEG_LABELS = {GRASS: ["Grassland", "grass", "GRASSLAND"], SHOLA: ["Shola", "shola forest", "SHOLA"],
              PLANT: ["Plantation", "plantation (eucalyptus)", "PLANTATION"], SCRUB: ["Scrub", "scrubland"],
              NONE: ["Water", "water body"]}


def write_raw(root="data", seed=11):
    rng = np.random.default_rng(seed)
    g = synthetic_nilgiris()
    raw = Path(root, "raw", "core"); raw.mkdir(parents=True, exist_ok=True)
    (raw / "SYNTHETIC").write_text("This folder holds SYNTHETIC stand-in data, not the organisers' datasets.\n", encoding="utf-8")
    truth = Path(root, "synthetic_truth"); truth.mkdir(parents=True, exist_ok=True)
    rr, cc = np.mgrid[0:64, 0:64]

    # --- terrain: 3% missing, 1% duplicated with different value, a block exported in feet ---
    t = pd.DataFrame(dict(row=rr.ravel(), col=cc.ravel(), elevation=g.elevation.ravel().round(1)))
    np.save(truth / "elevation.npy", g.elevation)
    ft = (t.row < 8) & (t.col < 8)
    t.loc[ft, "elevation"] = (t.loc[ft, "elevation"] * 3.28084).round(1)
    t["unit"] = np.where(ft, "ft", "m")
    t.loc[rng.random(len(t)) < 0.03, "elevation"] = np.nan
    dup = t.sample(frac=0.01, random_state=1).copy()
    dup["elevation"] = dup["elevation"] + rng.normal(0, 30, len(dup))
    pd.concat([t, dup, t.sample(frac=0.01, random_state=2)]).sample(frac=1, random_state=3) \
        .to_csv(raw / "terrain.csv", index=False)

    # --- vegetation: mixed labels, density sometimes 0-100, moisture missing ---
    veg = g.veg.ravel()
    v = pd.DataFrame(dict(row=rr.ravel(), col=cc.ravel(),
                          veg_class=[VEG_LABELS[k][rng.integers(len(VEG_LABELS[k]))] for k in veg],
                          density=g.density.ravel().round(3), fuel_moisture=g.moisture.ravel().round(1),
                          road=g.road.ravel().astype(int)))
    np.savez(truth / "veg.npz", veg=g.veg, density=g.density, moisture=g.moisture)
    pct = rng.random(len(v)) < 0.15
    v.loc[pct, "density"] = (v.loc[pct, "density"] * 100).round(1)
    v.loc[rng.random(len(v)) < 0.05, "fuel_moisture"] = np.nan
    v.loc[rng.random(len(v)) < 0.01, "fuel_moisture"] = -99       # sentinel / impossible
    pd.concat([v, v.sample(frac=0.02, random_state=4)]).to_csv(raw / "vegetation.csv", index=False)

    # --- weather stations: 30-min data for 2 days, mixed formats and units ---
    times = pd.date_range("2026-03-10 00:00", periods=96, freq="30min")
    hours = times.hour + times.minute / 60
    rows = []
    for sid, (sr, sc_) in {"OOTY_N": (10, 20), "OOTY_S": (50, 40)}.items():
        temp = 18 + 8 * np.sin((hours - 9) / 24 * 2 * np.pi) + rng.normal(0, 0.5, 96)
        rh = 60 - 25 * np.sin((hours - 9) / 24 * 2 * np.pi) + rng.normal(0, 2, 96)
        ws = np.clip(4 + 2 * np.sin(hours / 24 * 2 * np.pi) + rng.normal(0, 0.7, 96), 0, None)
        wd = (260 + rng.normal(0, 10, 96)) % 360
        rain = np.where((times >= "2026-03-11 15:00") & (times < "2026-03-11 17:00"), 1.5, 0.0)
        for i, ts in enumerate(times):
            r = dict(station=sid, srow=sr, scol=sc_, timestamp=ts.strftime("%Y-%m-%d %H:%M"),
                     temp=round(temp[i], 1), rh=round(rh[i], 1), wind_speed=round(ws[i], 2),
                     wind_dir=round(wd[i]), rain_mm=rain[i])
            if sid == "OOTY_S":                                   # this logger: F, km/h, RH fraction, d/m/Y
                r.update(temp=round(temp[i] * 9 / 5 + 32, 1), wind_speed=round(ws[i] * 3.6, 1),
                         rh=round(rh[i] / 100, 3), timestamp=ts.strftime("%d/%m/%Y %H:%M"))
            rows.append(r)
    w = pd.DataFrame(rows)
    w.loc[rng.random(len(w)) < 0.05, ["temp", "rh"]] = np.nan
    w.loc[rng.choice(len(w), 3, replace=False), "wind_speed"] = 999.0     # spikes
    pd.concat([w, w.sample(frac=0.03, random_state=5)]).to_csv(raw / "weather_stations.csv", index=False)

    # --- historical ignitions (3 fire seasons) generated from a hidden rule ---
    days = pd.date_range("2024-01-01", "2026-04-30", freq="D")
    days = days[days.month <= 4]
    dist_road = np.min(np.abs(rr[None] - np.argwhere(g.road)[:, 0, None, None]) +
                       np.abs(cc[None] - np.argwhere(g.road)[:, 1, None, None]), axis=0)
    dw = pd.DataFrame(dict(date=days))
    doy = days.dayofyear.values
    dw["temp_max"] = 22 + 6 * (doy / 120) + rng.normal(0, 1.5, len(days))
    dw["rh_min"] = np.clip(45 - 20 * (doy / 120) + rng.normal(0, 6, len(days)), 8, 95)
    dw["wind_max"] = np.clip(rng.gamma(4, 1.5, len(days)), 0, 20)
    dw["rain_mm"] = np.where(rng.random(len(days)) < 0.08, rng.gamma(2, 4, len(days)), 0.0)
    dw.to_csv(raw / "daily_weather.csv", index=False)
    ign = []
    static = (np.where(g.veg == GRASS, 1.5, np.where(g.veg == PLANT, 0.6, np.where(g.veg == SHOLA, -1.5, 0.0)))
              - 0.08 * dist_road + 0.02 * g.slope - 0.06 * g.moisture)
    since = 10
    for i, d in enumerate(days):
        since = 0 if dw.rain_mm[i] > 2 else since + 1
        wx = 0.08 * (dw.temp_max[i] - 25) - 0.05 * (dw.rh_min[i] - 30) + 0.05 * min(since, 20)
        logit = -8.0 + static + wx
        p = 1 / (1 + np.exp(-logit))
        p[~g.burnable] = 0
        for r, c in np.argwhere(rng.random(p.shape) < p):
            ign.append(dict(date=d.strftime("%Y-%m-%d"), row=r, col=c, cause="unknown"))
    pd.DataFrame(ign).to_csv(raw / "historical_ignitions.csv", index=False)
    return raw
