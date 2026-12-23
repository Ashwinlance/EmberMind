"""The organisers' core data (data/raw/organisers/core_reference/) -> the default map.

terrain.csv                 one row per cell           -> elevation, land cover, fuel density, fuel moisture
weather.csv                 64 stations x 24 hours     -> one wind / temperature / humidity row per 10 minutes
resources.csv               6 units                    -> the units of this map (speed, capacity_cells, cooldown_min)
historical_transitions.csv  12,000 neighbour pairs     -> the spread rule (logistic regression)

The raw files are read-only and are never edited. Every fix is counted in the data quality report.

Orientation: cell_id = (y_m / 100) * 64 + x_m / 100 and y grows to the NORTH, while our row 0 is the north edge,
so row = 63 - y_m / 100. orientation_check() proves it on the CAL01 fire.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .grid import GRASS, H, NONE, SCRUB, SHOLA, W, GridStack, slope_aspect
from .preprocess import IMPUTED, UNIT_CONVERTED, Report, save_map

RAW = Path("data/raw/organisers")
NAME = "organisers_core"
COVER = {"forest": SHOLA, "grass": GRASS, "shrub": SCRUB, "rock": NONE}   # drawn and valued like these classes
MISSING = -999.0
MAX_WIND_MS = 40.0          # above this a reading is a fault code (the packets use 55 and 95 m/s), not weather
MAX_STEP_GAP = 6            # weather is interpolated between hours: 6 steps of 10 minutes
TUNE_CUTOFFS = (18, 30, 42)  # CAL01 truth we may learn from; 54 and 66 are held out for scoring (Blackout)
# Steps a cell burns: 4, 5, 6 or 7, equally likely. ESTIMATED from CAL01 at the tuning cutoffs (burn_table()).
BURN_STEPS = (4, 7)
FEATURES = ["fuel_density", "moisture", "slope_deg", "wind_toward_target_ms", "diagonal"]


# ---- cells ------------------------------------------------------------------------------------------------
def cell_rc(cell_id):
    """'C2015' -> (row, col) with row 0 = north. Works on one id or a pandas Series of ids."""
    if isinstance(cell_id, str):
        n = int(cell_id[1:])
        return H - 1 - n // W, n % W
    n = cell_id.str[1:].astype(int)
    return H - 1 - n // W, n % W


def rc_cell(r, c):
    return f"C{(H - 1 - int(r)) * W + int(c):04d}"


# ---- cleaning ---------------------------------------------------------------------------------------------
def clean_terrain(path, rep, flags):
    df = pd.read_csv(path)
    n0 = len(df)
    df = df.drop_duplicates()
    rep.add("terrain", "exact duplicate rows", n0 - len(df), "dropped")
    rep.add("terrain", "same cell twice with different values", df["cell_id"].duplicated().sum(), "first row kept")
    df = df.drop_duplicates("cell_id").reset_index(drop=True)
    r, c = cell_rc(df["cell_id"])
    wrong = (df["y_m"] / 100 * W + df["x_m"] / 100 != (H - 1 - r) * W + c).sum()
    rep.add("terrain", "cell_id does not match x_m, y_m", wrong, "cell_id used")
    ft = df["elevation_unit"].str.strip().str.lower().eq("ft")
    df.loc[ft, "elevation"] *= 0.3048
    flags["elevation"][r[ft], c[ft]] |= UNIT_CONVERTED
    rep.add("terrain", "elevation in feet", ft.sum(), "converted to m")
    cover = df["land_cover"].str.strip().str.lower()
    rep.add("terrain", "unknown land cover", (~cover.isin(list(COVER))).sum(), "treated as grass (flagged)")
    df["veg"] = cover.map(COVER).fillna(GRASS).astype(int)
    for col, name in (("fuel_density", "fuel density"), ("fuel_moisture", "fuel moisture")):
        coded = df[col] == MISSING
        df.loc[coded | ~df[col].between(0, 1), col] = np.nan
        gone = df[col].isna()
        rep.add("terrain", f"missing {name} ({int(coded.sum())} coded as -999)", gone.sum(),
                "median of the same land cover (neighbours carry no information here: correlation 0.0)")
        df[col] = df[col].fillna(df.groupby("veg")[col].transform("median")).fillna(df[col].median())
        if col == "fuel_moisture":
            flags["moisture"][r[gone], c[gone]] |= IMPUTED

    def layer(v, dtype=float):
        a = np.full((H, W), np.nan)
        a[r, c] = v
        if np.isnan(a).any():
            raise ValueError(f"terrain.csv has no row for {int(np.isnan(a).sum())} cells")
        return a.astype(dtype)
    return layer(df["elevation"]), layer(df["veg"], np.int8), layer(df["fuel_density"]), \
        layer(df["fuel_moisture"] * 100).round(6)                      # our grids hold fuel moisture in %


def clean_readings(df, rep, layer):
    """Weather readings (stations or packets) with one set of units and faults removed: adds wind_ms.
    A fault is dropped, never converted: 400 and 721 degrees are fixed codes, not a wrapped-round direction."""
    n0 = len(df)
    df = df.drop_duplicates().copy()
    rep.add(layer, "exact duplicate rows", n0 - len(df), "dropped")
    cols = ["wind_speed", "wind_from_deg", "temp_c", "humidity_pct"]
    coded = df[cols] == MISSING
    rep.add(layer, "values coded as -999", coded.sum().sum(), "set missing")
    df[cols] = df[cols].mask(coded)
    kmh = df["speed_unit"].str.strip().str.lower().eq("km/h")
    df["wind_ms"] = np.where(kmh, df["wind_speed"] / 3.6, df["wind_speed"])
    rep.add(layer, "wind speed in km/h", kmh.sum(), "converted to m/s")
    for col, bad, text in (("wind_ms", ~df["wind_ms"].between(0, MAX_WIND_MS), f"wind outside 0-{MAX_WIND_MS:g} m/s"),
                           ("wind_from_deg", ~df["wind_from_deg"].between(0, 360), "wind direction outside 0-360"),
                           ("humidity_pct", ~df["humidity_pct"].between(0, 100), "humidity outside 0-100 %")):
        rep.add(layer, text, (bad & df[col].notna()).sum(), "set missing")
        df.loc[bad, col] = np.nan
    rep.add(layer, "readings with a missing value", df[["wind_ms", "wind_from_deg", "temp_c", "humidity_pct"]]
            .isna().any(axis=1).sum(), "left out of that average only")
    rad = np.radians(df["wind_from_deg"])                    # where the wind blows TO, as east / north parts
    df["east"], df["north"] = -df["wind_ms"] * np.sin(rad), -df["wind_ms"] * np.cos(rad)
    return df


def wind_from_parts(east, north):
    """(speed, direction the wind blows FROM) of an east / north wind vector."""
    return np.hypot(east, north), np.degrees(np.arctan2(-np.asarray(east), -np.asarray(north))) % 360


def clean_weather(path, rep):
    """64 stations x 24 hours -> 144 rows of 10 minutes: average of all stations (wind as a vector), interpolated."""
    df = clean_readings(pd.read_csv(path), rep, "weather")
    hourly = df.groupby("hour")[["temp_c", "humidity_pct", "east", "north"]].mean().reindex(range(24))
    rep.add("weather", "hours without any reading", hourly.isna().any(axis=1).sum(), "interpolated")
    out = hourly.set_axis(hourly.index * MAX_STEP_GAP).reindex(range(24 * MAX_STEP_GAP)).interpolate().ffill().bfill()
    out["wind_speed"], out["wind_from"] = wind_from_parts(out["east"], out["north"])
    out["rain_mm"], out["interpolated"] = 0.0, out.index % MAX_STEP_GAP != 0
    rep.add("weather", "10-minute rows between two hours", out["interpolated"].sum(), "interpolated, flagged")
    out.index = pd.Index([f"{k // 6:02d}:{k % 6}0" for k in out.index], name="time")
    return out.rename(columns=dict(humidity_pct="rh_pct"))[
        ["temp_c", "rh_pct", "wind_speed", "wind_from", "rain_mm", "interpolated"]].round(3)


def load_units(path):
    """The supplied units, as plain dicts that travel with the grid (agents.supplied_roster turns them into units)."""
    df = pd.read_csv(path)
    return [dict(id=str(u.unit_id), pos=[int(v) for v in cell_rc(str(u.start_cell))], speed=float(u.speed_m_per_min),
                 capacity=int(u.capacity_cells), cooldown_min=float(u.cooldown_min)) for u in df.itertuples()]


def clean_history(path, rep):
    df = pd.read_csv(path)
    n0 = len(df)
    df = df.drop_duplicates()
    rep.add("spread history", "exact duplicate rows", n0 - len(df), "dropped")
    df = df.replace(MISSING, np.nan)
    rep.add("spread history", "missing fuel moisture", df["moisture"].isna().sum(), "median of the training rows")
    df["diagonal"] = (df["distance_m"] > 120).astype(float)
    return df.reset_index(drop=True)


# ---- the spread rule --------------------------------------------------------------------------------------
def fit_spread(df):
    """Chance that ONE burning neighbour sets a cell alight within one 10-minute step:
        p = 1 / (1 + exp(-(intercept + sum of coefficient x feature)))
    Units: density and moisture 0-1, slope in degrees (uphill +), wind toward the target in m/s, diagonal 0 / 1."""
    from sklearn.linear_model import LogisticRegression
    med = float(df["moisture"].median())
    X = df[FEATURES].fillna({"moisture": med})
    scale = X.std()
    m = LogisticRegression().fit(X / scale, df["ignited_next_step"])
    return dict(intercept=round(float(m.intercept_[0]), 4), **{f: round(float(b), 4) for f, b in zip(FEATURES, m.coef_[0] / scale)},
                moisture_median=med, burn_steps=list(BURN_STEPS))


def spread_p(coef, df):
    """Fitted chance for rows of the history table."""
    X = df[FEATURES].fillna({"moisture": coef["moisture_median"]})
    return 1 / (1 + np.exp(-(coef["intercept"] + sum(coef[f] * X[f] for f in FEATURES)).to_numpy()))


def compare_spread_models(df, folds=5):
    """Every row is predicted by a model that never saw its scenario (split by scenario_id).
    Returns (scores table, out-of-fold chances of the model we use)."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
    from sklearn.model_selection import GroupKFold
    y = df["ignited_next_step"].to_numpy()
    X, wind = df[FEATURES], df[["wind_toward_target_ms"]]
    names = ["always the average", "wind only", "boosted trees", "logistic regression (used)"]
    P = {k: np.zeros(len(df)) for k in names}
    for tr, te in GroupKFold(folds).split(X, y, df["scenario_id"]):
        assert not set(df["scenario_id"].iloc[tr]) & set(df["scenario_id"].iloc[te])
        P[names[0]][te] = y[tr].mean()
        P[names[1]][te] = LogisticRegression().fit(wind.iloc[tr], y[tr]).predict_proba(wind.iloc[te])[:, 1]
        P[names[2]][te] = HistGradientBoostingClassifier(max_iter=150, learning_rate=0.05, max_leaf_nodes=8,
                                                         random_state=0).fit(X.iloc[tr], y[tr]).predict_proba(X.iloc[te])[:, 1]
        P[names[3]][te] = spread_p(fit_spread(df.iloc[tr]), df.iloc[te])
    # the average differs a little per fold, so its ROC is 0.5 by definition, not by measurement
    rows = [dict(model=k, roc_auc=0.5 if k == names[0] else roc_auc_score(y, p),
                 pr_auc=y.mean() if k == names[0] else average_precision_score(y, p),
                 brier=brier_score_loss(y, p), log_loss=log_loss(y, p)) for k, p in P.items()]
    return pd.DataFrame(rows).set_index("model"), P[names[3]]


# ---- CAL01: how long a cell burns, and which way is north -------------------------------------------------
def load_truth(raw=RAW, cutoffs=TUNE_CUTOFFS):
    """CAL01 truth as {cutoff: {column: 64 x 64 array}}, tuning cutoffs only unless asked otherwise."""
    df = pd.read_csv(Path(raw, "calibration_truth.csv"))
    out = {}
    for k in cutoffs:
        q = df[df["cutoff_step"] == k]
        r, c = cell_rc(q["cell_id"])
        out[k] = {}
        for col in ("burning_now", "affected_now", "new_affected_3", "new_affected_6", "burnable"):
            a = np.zeros((H, W), bool)
            a[r, c] = q[col].to_numpy() == 1
            out[k][col] = a
    return out


def burn_table(truth):
    """Share of cells still burning by the time since they caught fire, CAL01 against the 4-7 step rule."""
    lo, hi = BURN_STEPS
    alive = [np.mean([d > age for d in range(lo, hi + 1)]) for age in range(12)]    # burns while age < duration
    rows = []
    ks = sorted(truth)
    for a, b in zip(ks, ks[1:]):
        A, B = truth[a], truth[b]
        by6 = A["affected_now"] | A["new_affected_6"]
        for label, m, ages in ((f"{b - a - 6} to {b - a - 4}", by6 & ~A["affected_now"] & ~A["new_affected_3"], range(b - a - 6, b - a - 3)),
                               (f"0 to {b - a - 7}", B["affected_now"] & ~by6, range(0, b - a - 6))):
            rows.append(dict(cutoff=b, steps_since_caught=label, cells=int(m.sum()),
                             still_burning=float(B["burning_now"][m].mean()), rule=float(np.mean([alive[k] for k in ages]))))
    return pd.DataFrame(rows)


def recorded_wind(raw=RAW, scenario="CAL01"):
    """Median wind of all packets per step, whenever they arrived. For checking directions only: a forecast must
    never use it, because it contains packets that arrive after the cutoff."""
    df = pd.read_csv(Path(raw, "weather_packets.csv"))
    df = clean_readings(df[df["scenario_id"] == scenario], Report(), "packets")
    w = df.groupby("event_step")[["east", "north"]].median().reindex(range(73)).ffill()
    speed, frm = wind_from_parts(w["east"], w["north"])
    return [dict(wind_speed=float(s), wind_from=float(f)) for s, f in zip(speed, frm)]


def orientation_check(grid, raw=RAW, runs=30, horizon=6):
    """Which way does y point? Start the fitted spread from the true CAL01 fire at each tuning cutoff, blow the recorded
    wind over it, and compare with the cells that really caught fire. If y pointed south, the same wind would act
    mirrored on this map (from 30 degrees -> from 150 degrees). Returns the log loss of both readings (lower fits better)."""
    from .sim import BURNED, BURNING, make_engine
    eng, wind, truth = make_engine(grid), recorded_wind(raw), load_truth(raw)
    out = {}
    for name in ("y = north", "y = south"):
        loss = []
        for k, t in truth.items():
            hits = np.zeros((H, W))
            for s in range(runs):
                st = eng.init_state([], seed=s)
                st.fire[t["affected_now"]] = BURNED
                st.fire[t["burning_now"]] = BURNING
                st.t_out[t["burning_now"]] = 10.0 * st.rng.integers(1, BURN_STEPS[1], int(t["burning_now"].sum()))
                before = st.fire == 0
                for h in range(horizon):
                    w = dict(wind[k + h])
                    if name == "y = south":
                        w["wind_from"] = (180.0 - w["wind_from"]) % 360
                    eng.step(st, w)
                hits += before & (st.fire != 0)
            m = t["burnable"] & ~t["affected_now"]
            p, y = np.clip((hits[m] + 0.5) / (runs + 1), 1e-3, 1 - 1e-3), t[f"new_affected_{horizon}"][m]
            loss.append(float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean()))
        out[name] = loss
    return pd.DataFrame(out, index=pd.Index(truth, name="cutoff"))


# ---- scenarios, report, build -----------------------------------------------------------------------------
# ASSUMED, chosen after a first look without a delay and before any run with one: units leave 60 min after the fire starts (seen, reported, called out). For scale:
# the Forest Survey of India needs 60-90 min just to turn a satellite pass into an alert (fsiforestfire.gov.in, FAQ).
# Other delays: reports/organisers/delay.md.
DISPATCH_STEP = 6


def scenarios(grid, weather, ignition):
    """Scenario values for this map: the supplied ignition cell and winds taken from the supplied weather."""
    med = weather["wind_speed"].median()
    e, n = np.sin(np.radians(weather["wind_from"])).mean(), np.cos(np.radians(weather["wind_from"])).mean()
    frm = float(np.degrees(np.arctan2(e, n)) % 360)
    top = weather.loc[weather["wind_speed"].idxmax()]
    hours = weather.iloc[::MAX_STEP_GAP]
    day = [dict(step=6 * h, until=6 * (h + 1), wind_speed=float(w.wind_speed), wind_from=float(w.wind_from),
                temp_c=float(w.temp_c), rh_pct=float(w.rh_pct)) for h, w in enumerate(hours.itertuples())]
    typical = dict(wind_speed=round(float(med), 1), wind_from=round(frm))
    sc = {
        "supplied_day": dict(ignition=ignition, wind_speed=day[0]["wind_speed"], wind_from=day[0]["wind_from"], events=day),
        "steady": dict(ignition=ignition, **typical),
        "strong": dict(ignition=ignition, wind_speed=round(float(top.wind_speed), 1), wind_from=round(float(top.wind_from))),
        # a turn like the first one in CAL01 (about 70 -> 190 degrees)
        "wind_shift": dict(ignition=ignition, **typical, events=[dict(step=12, wind_from=190.0, wind_speed=9.0)]),
        "upslope": dict(ignition=ignition, wind_speed=typical["wind_speed"], wind_from=round(float(grid.aspect[tuple(ignition)]))),
        "long_burn": dict(ignition=ignition, **typical),
    }
    return {k: dict(v, dispatch_step=DISPATCH_STEP) for k, v in sc.items()}


def spread_report(coef, scores, df, oof, burn, orient, path):
    y = df["ignited_next_step"]
    bins = pd.qcut(oof, 5, duplicates="drop")
    cal = pd.DataFrame(dict(p=oof, y=y)).groupby(bins, observed=True).agg(predicted=("p", "mean"), real=("y", "mean"), rows=("y", "size"))
    L = ["# Fire spread fitted on the organisers' history", "",
         f"`historical_transitions.csv`: {len(df)} neighbour pairs from {df['scenario_id'].nunique()} scenarios; "
         f"the neighbour caught fire in {100 * y.mean():.1f}% of them.",
         "Every score is for scenarios the model never saw (5 folds, split by `scenario_id`).", "",
         "| model | ROC AUC | PR AUC | Brier | log loss |", "|---|---|---|---|---|"]
    L += [f"| {k} | {r.roc_auc:.3f} | {r.pr_auc:.3f} | {r.brier:.4f} | {r.log_loss:.4f} |" for k, r in scores.iterrows()]
    L += ["", "Higher ROC and PR are better, lower Brier and log loss are better. Logistic regression is used because it "
          "scores at least as well as boosted trees here and every number in it can be explained.", "",
          "## The rule", "",
          "Chance that one burning neighbour sets a cell alight within 10 minutes: `p = 1 / (1 + exp(-z))` with", "",
          f"`z = {coef['intercept']:.2f} {coef['fuel_density']:+.2f} x fuel density {coef['moisture']:+.2f} x fuel moisture "
          f"{coef['slope_deg']:+.4f} x slope (deg, uphill +) {coef['wind_toward_target_ms']:+.4f} x wind toward the cell (m/s) "
          f"{coef['diagonal']:+.2f} if diagonal`", "",
          "Several burning neighbours act independently: `1 - (1 - p1)(1 - p2)...`.", "",
          "## Are the chances honest?", "", "| predicted chance | real share | rows |", "|---|---|---|"]
    L += [f"| {r.predicted:.3f} | {r.real:.3f} | {int(r.rows)} |" for _, r in cal.iterrows()]
    L += ["", "## How long a cell burns", "",
          f"The history does not say. ESTIMATED from CAL01 at cutoffs {', '.join(map(str, TUNE_CUTOFFS))} only: "
          f"{BURN_STEPS[0]} to {BURN_STEPS[1]} steps, equally likely.", "",
          "| cutoff | steps since the cell caught fire | cells | still burning (CAL01) | still burning (rule) |", "|---|---|---|---|---|"]
    L += [f"| {r.cutoff} | {r.steps_since_caught} | {r.cells} | {100 * r.still_burning:.0f}% | {100 * r.rule:.0f}% |" for r in burn.itertuples()]
    L += ["", "## Which way is north", "",
          "The fitted spread, started from the true CAL01 fire and driven by the recorded wind, compared with the cells that "
          "caught fire in the next 6 steps. Log loss, lower fits better. This is a check of the map's direction, not a "
          "forecast score: it uses the true fire and the wind after the cutoff.", "",
          "| cutoff | " + " | ".join(orient.columns) + " |", "|---" * (1 + len(orient.columns)) + "|"]
    L += [f"| {k} | " + " | ".join(f"{v:.4f}" for v in r) + " |" for k, r in orient.iterrows()]
    L += [f"| **mean** | " + " | ".join(f"**{v:.4f}**" for v in orient.mean()) + " |", "",
          "So `row = 63 - y_m / 100`: y grows to the north, our row 0 is the north edge."]
    Path(path).write_text("\n".join(L), encoding="utf-8")


def available(raw=RAW):
    return all(Path(raw, "core_reference", f"{n}.csv").exists()
               for n in ("terrain", "weather", "resources", "historical_transitions"))


def build(raw=RAW, out="data/processed/organisers", reports="reports/organisers"):
    """Raw organisers' files -> cleaned map, spread rule and reports. Returns (grid, weather, report)."""
    raw, core = Path(raw), Path(raw, "core_reference")
    rep, flags = Report(), {k: np.zeros((H, W), np.uint8) for k in ("elevation", "moisture")}
    elev, veg, density, moist = clean_terrain(core / "terrain.csv", rep, flags)
    weather = clean_weather(core / "weather.csv", rep)
    units = load_units(core / "resources.csv")
    hist = clean_history(core / "historical_transitions.csv", rep)
    coef = fit_spread(hist)
    slope, aspect = slope_aspect(elev)
    none = np.zeros((H, W), bool)                       # the files contain no water and no roads
    gs = GridStack(elev, slope, aspect, veg, density, moist, none, none.copy(), base=tuple(units[-1]["pos"]), name=NAME,
                   units=units, spread=coef)
    cat = raw / "scenario_catalog.csv"
    start = cell_rc(str(pd.read_csv(cat)["initial_ignition_cell"].iloc[0])) if cat.exists() else (H // 2, W // 2)
    gs.scenarios = scenarios(gs, weather, [int(v) for v in start])
    layers = {"elevation": "SUPPLIED: organisers' terrain.csv", "vegetation": "SUPPLIED: organisers' land_cover",
              "density": "SUPPLIED: organisers' fuel_density", "fuel_moisture": "SUPPLIED: organisers' fuel_moisture",
              "weather": "SUPPLIED: organisers' weather.csv, average of 64 stations",
              "units": "SUPPLIED: organisers' resources.csv (speed, capacity, cooldown); one cell treated per 10-minute step is ASSUMED",
              "spread": "FITTED on the organisers' historical_transitions.csv", "burn time": "ESTIMATED from CAL01, cutoffs 18, 30 and 42",
              "dispatch delay": f"ASSUMED: units leave {DISPATCH_STEP * 10} min after the fire starts",
              "command post": f"ASSUMED: the start cell of {units[-1]['id']} (the files name none)",
              "roads, water, villages, past ignitions": "MISSING: not in the organisers' files"}
    save_map(gs, weather, rep, core, out, reports, flags, layers)
    if (raw / "calibration_truth.csv").exists() and (raw / "weather_packets.csv").exists():
        scores, oof = compare_spread_models(hist)
        spread_report(coef, scores, hist, oof, burn_table(load_truth(raw)), orientation_check(gs, raw),
                      Path(reports, "spread_model.md"))
    return gs, weather, rep
