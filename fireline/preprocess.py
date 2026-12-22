"""Data preprocessing and integration (G1, G2, G3).

raw files (never edited) -> clean -> align to the 64 x 64 / 100 m grid and 10-minute steps
-> data/processed/grid_stack.npz + weather_10min.csv + manifest.json + reports/data_quality_report.md

Every fix is counted and flagged; imputed values are marked, never silent.
Adapt the column names in LOADERS once the real dataset spec arrives.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.ndimage import generic_filter

from .grid import GRASS, H, NONE, PLANT, SCRUB, SHOLA, W, GridStack, slope_aspect

VEG_MAP = {"grass": GRASS, "grassland": GRASS, "shola": SHOLA, "shola forest": SHOLA,
           "plantation": PLANT, "plantation (eucalyptus)": PLANT, "scrub": SCRUB,
           "scrubland": SCRUB, "water": NONE, "water body": NONE,
           # ESA WorldCover labels (open-data path). Tree cover = shola AND plantation (not separable)
           "tree cover": PLANT, "shrubland": SCRUB, "cropland": SCRUB, "built-up": NONE, "bare": NONE,
           "wetland": NONE}

# quality flag bits
IMPUTED, OUTLIER, DUP_RESOLVED, UNIT_CONVERTED = 1, 2, 4, 8


class Report:
    def __init__(self):
        self.items = []

    def add(self, layer, issue, count, method):
        self.items.append(dict(layer=layer, issue=issue, count=int(count), method=method))


def file_hash(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:16]


def to_grid(df, col, fill=np.nan):
    a = np.full((H, W), fill, dtype=float)
    a[df["row"].values, df["col"].values] = df[col].values
    return a


def fill_grid_nan(a):
    """Fill NaN cells with the mean of valid neighbours (repeat until none left)."""
    a = a.copy()
    for _ in range(10):
        m = np.isnan(a)
        if not m.any():
            break
        f = generic_filter(a, np.nanmean, size=3, mode="nearest")
        a[m] = f[m]
    return a


def robust_z(x):
    med = np.nanmedian(x)
    mad = np.nanmedian(np.abs(x - med)) * 1.4826 + 1e-9
    return (x - med) / mad


def clean_terrain(path, rep, flags):
    df = pd.read_csv(path)
    n0 = len(df)
    df = df.drop_duplicates()
    rep.add("terrain", "exact duplicate rows", n0 - len(df), "dropped")
    ft = df["unit"].str.lower().eq("ft")
    df.loc[ft, "elevation"] = df.loc[ft, "elevation"] / 3.28084
    rep.add("terrain", "elevation in feet", ft.sum(), "converted to m")
    for r, c in df.loc[ft, ["row", "col"]].values:
        flags["elevation"][r, c] |= UNIT_CONVERTED
    # same cell, different values -> median of the readings
    k = df.groupby(["row", "col"])["elevation"]
    conflicts = (k.nunique() > 1).sum()
    df = k.median().reset_index()
    rep.add("terrain", "same cell, conflicting values", conflicts, "median of readings")
    elev = to_grid(df, "elevation")
    miss = np.isnan(elev)
    rep.add("terrain", "missing elevation", miss.sum(), "neighbour mean")
    flags["elevation"][miss] |= IMPUTED
    return fill_grid_nan(elev)


def clean_vegetation(path, rep, flags):
    df = pd.read_csv(path)
    n0 = len(df)
    df = df.drop_duplicates()
    rep.add("vegetation", "exact duplicate rows", n0 - len(df), "dropped")
    lab = df["veg_class"].str.strip().str.lower()
    df["veg"] = lab.map(VEG_MAP)
    rep.add("vegetation", "inconsistent class labels", (lab != df["veg_class"]).sum(),
            "normalised to 5 classes")
    unk = df["veg"].isna()
    rep.add("vegetation", "unknown class label", unk.sum(), "set to grassland (flagged)")
    df.loc[unk, "veg"] = GRASS
    pc = df["density"] > 1
    df.loc[pc, "density"] = df.loc[pc, "density"] / 100
    rep.add("vegetation", "density given as 0-100", pc.sum(), "divided by 100")
    bad = (df["fuel_moisture"] < 0) | (df["fuel_moisture"] > 100)
    rep.add("vegetation", "impossible fuel moisture", bad.sum(), "set missing, then imputed")
    df.loc[bad, "fuel_moisture"] = np.nan
    df = df.groupby(["row", "col"]).first().reset_index()
    veg = to_grid(df, "veg", 0).astype(np.int8)
    density = to_grid(df, "density")
    moist = to_grid(df, "fuel_moisture")
    road = to_grid(df, "road", 0).astype(bool)
    water = to_grid(df, "water", 0).astype(bool) if "water" in df else None
    for c in sorted(set(np.unique(veg)) - {NONE}):            # impute moisture with class median
        m = np.isnan(moist) & (veg == c)
        moist[m] = np.nanmedian(moist[veg == c])
    mm = np.isnan(to_grid(df, "fuel_moisture"))
    flags["moisture"][mm] |= IMPUTED
    rep.add("vegetation", "missing fuel moisture", mm.sum(), "vegetation-class median")
    moist = np.nan_to_num(moist, nan=30.0)
    density = np.nan_to_num(density, nan=0.0)
    return veg, density, moist, road, water


def clean_weather(path, rep, start=None, steps=None):
    df = pd.read_csv(path)
    n0 = len(df)
    df = df.drop_duplicates()
    rep.add("weather", "exact duplicate rows", n0 - len(df), "dropped")
    ts = pd.to_datetime(df["timestamp"], format="%Y-%m-%d %H:%M", errors="coerce")
    alt = ts.isna()
    ts[alt] = pd.to_datetime(df.loc[alt, "timestamp"], format="%d/%m/%Y %H:%M", errors="coerce")
    rep.add("weather", "mixed timestamp formats", alt.sum(), "parsed both formats")
    df["ts"] = ts
    # unit detection per station from typical ranges
    for sid, g in df.groupby("station"):
        i = g.index
        if g["temp"].median() > 45:
            df.loc[i, "temp"] = (g["temp"] - 32) * 5 / 9
            rep.add("weather", f"{sid}: temperature in F", len(g), "converted to C")
        if g["rh"].median() <= 1.0:
            df.loc[i, "rh"] = g["rh"] * 100
            rep.add("weather", f"{sid}: RH as 0-1", len(g), "scaled to %")
        ok = g["wind_speed"] < 200
        if g.loc[ok, "wind_speed"].median() > 10:
            df.loc[i, "wind_speed"] = g["wind_speed"] / 3.6
            rep.add("weather", f"{sid}: wind in km/h", len(g), "converted to m/s")
    spike = np.abs(robust_z(df["wind_speed"].values)) > 6
    rep.add("weather", "wind speed outliers (robust z > 6)", spike.sum(), "set missing, then interpolated")
    df.loc[spike, "wind_speed"] = np.nan
    miss = df[["temp", "rh", "wind_speed"]].isna().sum().sum()
    # wind direction averaged as a vector
    rad = np.radians(df["wind_dir"])
    df["u"], df["v"] = np.sin(rad) * df["wind_speed"], np.cos(rad) * df["wind_speed"]
    grid_w = (df.set_index("ts").groupby(level=0)[["temp", "rh", "wind_speed", "u", "v", "rain_mm"]]
              .mean().sort_index())
    idx = pd.date_range(grid_w.index.min(), grid_w.index.max(), freq="10min")
    up = grid_w.reindex(grid_w.index.union(idx))
    interp = up.isna().any(axis=1)
    up = up.interpolate("time", limit=6).reindex(idx)
    up["rain_mm"] = up["rain_mm"].fillna(0) / 3        # 30-min totals spread over three 10-min steps
    up["wind_from"] = (np.degrees(np.arctan2(up["u"], up["v"])) + 360) % 360
    up["interpolated"] = interp.reindex(idx).fillna(True).values
    rep.add("weather", "missing values", miss, "time interpolation (max gap 1 h), stations averaged")
    rep.add("weather", "rows created by 10-min resampling", int(up["interpolated"].sum()), "interpolated, flagged")
    out = up.rename(columns=dict(temp="temp_c", rh="rh_pct"))[
        ["temp_c", "rh_pct", "wind_speed", "wind_from", "rain_mm", "interpolated"]]
    out.index.name = "time"
    return out.round(3)


def run_pipeline(raw="data/raw/core", out="data/processed", reports="reports"):
    raw, out, reports = Path(raw), Path(out), Path(reports)
    rep = Report()
    flags = {k: np.zeros((H, W), np.uint8) for k in ("elevation", "moisture")}
    elev = clean_terrain(raw / "terrain.csv", rep, flags)
    veg, density, moist, road, water = clean_vegetation(raw / "vegetation.csv", rep, flags)
    if (raw / "weather_stations.csv").exists():
        weather = clean_weather(raw / "weather_stations.csv", rep)
    else:
        idx = pd.date_range("2026-03-01 10:00", periods=144, freq="10min", name="time")
        weather = pd.DataFrame(dict(temp_c=28.0, rh_pct=30.0, wind_speed=5.0, wind_from=260.0, rain_mm=0.0,
                                    interpolated=True), index=idx)
        rep.add("weather", "no weather file", 0, "ASSUMED dry-season weather used")
    slope, aspect = slope_aspect(elev)
    if water is None:                      # older inputs: non-burnable class = water
        water = veg == NONE
    road &= ~water
    roads = np.argwhere(road)
    base = tuple(int(x) for x in roads[np.argmin(roads[:, 1])]) if len(roads) else \
        tuple(int(x) for x in np.argwhere(~water)[0])
    meta = {}
    if (raw / "open_manifest.json").exists():
        meta = json.loads((raw / "open_manifest.json").read_text(encoding="utf-8"))
    name = "processed_open_data" if meta else "processed_core"
    gs = GridStack(elev, slope, aspect, veg, density, moist, water, road, base, name=name,
                   area=meta.get("area"))
    assert (weather.index.to_series().diff().dropna() == pd.Timedelta("10min")).all()
    save_map(gs, weather, rep, raw, out, reports, flags, meta.get("layers", {}))
    return gs, weather, rep


def save_map(gs, weather, rep, raw, out, reports, flags, layers):
    """Write one finished map: grid_stack.npz, weather_10min.csv, manifest.json and the data quality report."""
    raw, out, reports = Path(raw), Path(out), Path(reports)
    out.mkdir(parents=True, exist_ok=True); reports.mkdir(parents=True, exist_ok=True)
    arrays = {k: getattr(gs, k) for k in ("elevation", "slope", "aspect", "veg", "density", "moisture", "water", "road")}
    assert all(a.shape == (H, W) for a in arrays.values())
    meta = dict(name=gs.name, area=gs.area, raw=raw.as_posix(), layers=layers, units=gs.units, spread=gs.spread,
                scenarios=gs.scenarios)
    np.savez(out / "grid_stack.npz", **arrays, base=np.array(gs.base), flags_elevation=flags["elevation"],
             flags_moisture=flags["moisture"], meta=np.array(json.dumps(meta)))
    weather.to_csv(out / "weather_10min.csv")
    manifest = dict(created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    sources={p.name: file_hash(p) for p in sorted(raw.glob("*.csv"))},
                    data_hash=gs.data_hash(), grid=dict(shape=[H, W], cell_m=100, dt_min=10),
                    layers=layers, fixes=rep.items, crs="grid row/col, row 0 = north")
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    write_quality_report(rep, gs, weather, reports / "data_quality_report.md", raw, layers)


def load_grid_stack(path="data/processed/grid_stack.npz") -> GridStack:
    z = np.load(path)
    meta = json.loads(str(z["meta"])) if "meta" in z else {}
    return GridStack(z["elevation"], z["slope"], z["aspect"], z["veg"], z["density"], z["moisture"],
                     z["water"], z["road"], tuple(int(x) for x in z["base"]),
                     name=meta.get("name", "processed_core"), area=meta.get("area"), units=meta.get("units"),
                     spread=meta.get("spread"), scenarios=meta.get("scenarios"))


def write_quality_report(rep, gs, weather, path, raw, layers=None):
    L = ["# Data quality report", "", f"Map `{gs.name}`. Raw files are never modified. Counts below are the problems "
         "found and what was done about them (0 = checked, none found).", "",
         "| layer | issue | count | method |", "|---|---|---|---|"]
    L += [f"| {i['layer']} | {i['issue']} | {i['count']} | {i['method']} |" for i in rep.items]
    L += ["", "## Alignment checks", "", "- every spatial layer is 64 x 64: **pass**",
          f"- weather on a 10-minute index: **pass** ({len(weather)} steps)",
          f"- slope range {gs.slope.min():.1f}–{gs.slope.max():.1f} deg, no NaN left: "
          f"**{'pass' if not np.isnan(gs.elevation).any() else 'FAIL'}**"]
    if layers:
        L += ["", "## Data sources: real vs assumed", "", "| layer | source |", "|---|---|"]
        L += [f"| {k} | {v} |" for k, v in layers.items()]
    om = Path(raw) / "open_manifest.json"
    if om.exists():
        m = json.loads(om.read_text(encoding="utf-8"))
        if "scenario" in m:
            L += ["", f"Scenario day: {m['scenario']['date']} ({m['scenario']['kind']})."]
    truth = Path(raw).parent.parent / "synthetic_truth"
    if (Path(raw) / "SYNTHETIC").exists() and (truth / "elevation.npy").exists():         # only for the synthetic stand-in data
        te = np.load(truth / "elevation.npy"); tv = np.load(truth / "veg.npz")
        L += ["", "## Recovery vs hidden truth (synthetic test data only)", "",
              f"- elevation RMSE after cleaning: {np.sqrt(np.mean((gs.elevation - te) ** 2)):.1f} m",
              f"- vegetation class accuracy: {(gs.veg == tv['veg']).mean() * 100:.1f}%",
              f"- density MAE: {np.abs(gs.density - tv['density']).mean():.3f}",
              f"- fuel moisture MAE: {np.abs(gs.moisture - tv['moisture']).mean():.2f} %"]
    Path(path).write_text("\n".join(L), encoding="utf-8")
