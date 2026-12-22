"""Predictive intelligence (G8): relative fire-risk ranking of the cells for a day + vulnerable regions.

Target: an ignition recorded in the cell on that day (historical_ignitions.csv).
Split: TIME-based (train on earlier seasons, test on the last season), no random split.
Models: prevalence baseline, rule-based index, logistic regression, gradient-boosted trees,
calibrated (isotonic) on a validation season. The output is used to RANK cells, not as an accurate probability.
Outputs: reports/model_metrics.md, models/ignition_model.pkl, relative fire-risk map -> optimiser risk.
"""
from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.frozen import FrozenEstimator
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .grid import GRASS, PLANT, SCRUB, SHOLA, GridStack, rule_risk_index

FIRE_SEASON = (1, 2, 3, 4, 5)   # FIRMS is downloaded for Jan-May only: other months would be false "no fire"
FEATURES = ["elevation", "slope", "is_grass", "is_shola", "is_plant", "is_scrub", "density", "moisture",
            "dist_road", "temp_max", "rh_min", "wind_max", "days_since_rain", "dryness"]


def static_features(g: GridStack):
    rr, cc = np.mgrid[0:64, 0:64]
    roads = np.argwhere(g.road)
    dist = np.min(np.abs(rr[None] - roads[:, 0, None, None]) + np.abs(cc[None] - roads[:, 1, None, None]), 0) \
        if len(roads) else np.full(rr.shape, 64)
    return dict(elevation=g.elevation, slope=g.slope, is_grass=(g.veg == GRASS) * 1.0,
                is_shola=(g.veg == SHOLA) * 1.0, is_plant=(g.veg == PLANT) * 1.0,
                is_scrub=(g.veg == SCRUB) * 1.0, density=g.density, moisture=g.moisture,
                dist_road=dist.astype(float))


def daily_weather_features(dw: pd.DataFrame):
    dw = dw.copy()
    dw["date"] = pd.to_datetime(dw["date"])
    since, out = 10, []
    for r in dw["rain_mm"]:
        since = 0 if r > 2 else since + 1
        out.append(min(since, 30))
    dw["days_since_rain"] = out
    dw["dryness"] = (dw["temp_max"] - 20) / 10 + (50 - dw["rh_min"]) / 20 + dw["days_since_rain"] / 10
    return dw


def cell_day_frame(g, dw, ign=None):
    st = static_features(g)
    burn = g.burnable.ravel()
    n = int(burn.sum())
    S = {k: np.tile(v.ravel()[burn], len(dw)) for k, v in st.items()}
    D = {k: np.repeat(dw[k].values, n) for k in ("temp_max", "rh_min", "wind_max", "days_since_rain", "dryness")}
    cells = np.flatnonzero(burn)
    df = pd.DataFrame({**S, **D})
    df["date"] = np.repeat(dw["date"].values, n)
    df["cell"] = np.tile(cells, len(dw))
    df["y"] = 0
    if ign is not None:
        key = set(zip(pd.to_datetime(ign["date"]).values, ign["row"] * 64 + ign["col"]))
        df["y"] = [int((d, c) in key) for d, c in zip(df["date"].values, df["cell"].values)] \
            if len(df) < 200_000 else _fast_label(df, ign)
    return df


def _fast_label(df, ign):
    k = pd.to_datetime(ign["date"]).dt.strftime("%Y%m%d").astype(np.int64) * 10000 + ign["row"] * 64 + ign["col"]
    dk = pd.to_datetime(df["date"]).dt.strftime("%Y%m%d").astype(np.int64) * 10000 + df["cell"]
    return dk.isin(set(k)).astype(int).values


def train(g: GridStack, raw="data/raw/core", out_reports="reports", out_models="models", neg_frac=0.08, seed=0):
    rng = np.random.default_rng(seed)
    dw = daily_weather_features(pd.read_csv(Path(raw, "daily_weather.csv")))   # days-since-rain needs all days
    dw = dw[dw["date"].dt.month.isin(FIRE_SEASON)].reset_index(drop=True)      # ...then keep the fire season
    ign = pd.read_csv(Path(raw, "historical_ignitions.csv"))
    ign = ign[pd.to_datetime(ign["date"]).dt.month.isin(FIRE_SEASON)]
    df = cell_day_frame(g, dw, ign)
    year = pd.to_datetime(df["date"]).dt.year
    years = sorted(year.unique())
    if len(years) >= 3:
        tr_m, va_m, te_m = year <= years[-3], year == years[-2], year == years[-1]
    else:                                # fewer than 3 seasons: 2-way split
        tr_m, va_m, te_m = year < years[-1], year < years[-1], year == years[-1]
    # subsample negatives in training only (weights keep probabilities honest)
    keep = (df["y"] == 1) | (rng.random(len(df)) < neg_frac)
    tr = df[tr_m & keep]; va = df[va_m]; te = df[te_m]
    if df["y"].sum() < 30 or te["y"].sum() < 5 or tr["y"].sum() < 10 or va["y"].sum() < 3:
        Path(out_reports, "model_metrics.md").write_text(
            "# Relative fire-risk ranking model\n\nNot trained: too few recorded fires inside the study box "
            f"({int(df['y'].sum())} cell-days in total, {int(te['y'].sum())} in the test season). "
            "Honest fallback: the optimiser uses the rule-based risk index (dryness x fuel x slope). "
            "Fix: run `fetch_open_data.py --pick-box` to move the box to where FIRMS saw more fires.\n", encoding="utf-8")
        mp = Path(out_models, "ignition_model.pkl")
        if mp.exists():
            mp.unlink()
        return None, pd.DataFrame(), pd.Series(dtype=float)
    wtr = np.where(tr["y"] == 1, 1.0, 1 / neg_frac)
    X = lambda d: d[FEATURES].values
    models = {
        "logistic": make_pipeline(StandardScaler(), LogisticRegression(max_iter=500, C=0.5)),
        "gbt": HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_leaf_nodes=15,
                                              l2_regularization=1.0, random_state=seed),
    }
    for m in models.values():
        m.fit(X(tr), tr["y"], **({"logisticregression__sample_weight": wtr} if hasattr(m, "steps")
                                  else {"sample_weight": wtr}))
    cal = CalibratedClassifierCV(FrozenEstimator(models["gbt"]), method="isotonic").fit(X(va), va["y"])

    prev = tr["y"].sum() / (len(tr[tr.y == 1]) + (len(tr) - tr.y.sum()) / neg_frac)
    rule = rule_risk_index(g).ravel()[te["cell"].values] * (1 + te["dryness"].clip(lower=0).values)
    preds = {"prevalence (baseline)": np.full(len(te), prev), "rule index (baseline)": rule,
             "logistic regression": models["logistic"].predict_proba(X(te))[:, 1],
             "gradient-boosted trees (calibrated)": cal.predict_proba(X(te))[:, 1]}
    rows = []
    for name, p in preds.items():
        rows.append(dict(model=name, roc_auc=roc_auc_score(te["y"], p) if name != "prevalence (baseline)" else 0.5,
                         pr_auc=average_precision_score(te["y"], p),
                         brier=np.nan if name.startswith("rule") else brier_score_loss(te["y"], np.clip(p, 0, 1))))
    met = pd.DataFrame(rows)
    sub = te.sample(min(len(te), 60000), random_state=seed)
    pi = permutation_importance(models["gbt"], X(sub), sub["y"], scoring="average_precision",
                                n_repeats=3, random_state=seed)
    imp = pd.Series(pi.importances_mean, FEATURES).sort_values(ascending=False)

    Path(out_models).mkdir(exist_ok=True)
    pickle.dump(dict(model=cal, features=FEATURES), open(Path(out_models, "ignition_model.pkl"), "wb"))
    md = ["# Relative fire-risk ranking model: held-out metrics", "",
          "The output is a **relative fire-risk ranking** of the cells (higher = more fire-prone than the others), "
          "**not an accurate probability**. The map and the planner use the gradient-boosted trees.", "",
          f"Train seasons ≤ {years[-3] if len(years) >= 3 else years[-2]}, calibration {years[-2]}, "
          f"test {years[-1]} (time-based split, no leakage).",
          f"Test rows: {len(te):,} cell-days, positives: {int(te['y'].sum())} "
          f"(rate {te['y'].mean():.5f}). Accuracy is not reported: it is meaningless at this imbalance.",
          f"Fire-season days only (months {FIRE_SEASON[0]}-{FIRE_SEASON[-1]}): fire history covers those months only. "
          f"Fire cell-days: train {int(df.loc[tr_m, 'y'].sum())}, calibration {int(df.loc[va_m, 'y'].sum())}, "
          f"test {int(te['y'].sum())}.",
          "Fire cell-days per year: " + ", ".join(f"{y} {n}" for y, n in df.groupby(year)['y'].sum().astype(int).items()) + ".",
          "Label caveat: a satellite detection (375 m pixel for VIIRS) is placed in the one 100 m cell under the "
          "pixel centre; the burn can be anywhere in about 4 x 4 cells, so cell-level scores are pessimistic.", "",
          "| model | ROC-AUC | PR-AUC | Brier |", "|---|---|---|---|"]
    md += [f"| {r.model} | {r.roc_auc:.3f} | {r.pr_auc:.7f} | {'n/a (score, not a probability)' if np.isnan(r.brier) else f'{r.brier:.4e}'} |" for r in met.itertuples()]
    wins = {}
    for col, label in (("roc_auc", "ROC-AUC"), ("pr_auc", "PR-AUC"), ("brier", "Brier (lower is better)")):
        wins.setdefault(met.loc[met[col].idxmin() if col == "brier" else met[col].idxmax(), "model"], []).append(label)
    b = met.set_index("model")["brier"]
    trees, base = b["gradient-boosted trees (calibrated)"], b["prevalence (baseline)"]
    md += ["", "; ".join(f"**{m} wins on {' and '.join(v)}**" for m, v in wins.items())
               + f", on {int(te['y'].sum())} test fire cell-days. Prevalence = always predict the base rate: the trees' "
               f"Brier is {'better' if trees < base else 'no better'} than that."]
    md += ["", "## Permutation importance (PR-AUC drop)", "", "| feature | importance |", "|---|---|"]
    md += [f"| {k} | {v:.4f} |" for k, v in imp.items()]
    md += ["", "Data note: when run on the synthetic stand-in data these numbers only prove the pipeline works."]
    Path(out_reports, "model_metrics.md").write_text("\n".join(md), encoding="utf-8")
    return cal, met, imp


def ignition_prob_map(model, g: GridStack, day: dict) -> np.ndarray:
    """Raw model output per cell (use as a relative ranking) for one day's weather (dict with temp_max, rh_min, wind_max, days_since_rain)."""
    st = static_features(g)
    burn = g.burnable
    d = dict(day)
    d.setdefault("dryness", (d["temp_max"] - 20) / 10 + (50 - d["rh_min"]) / 20 + d["days_since_rain"] / 10)
    X = np.column_stack([st[f][burn] if f in st else np.full(burn.sum(), d[f]) for f in FEATURES])
    out = np.zeros(burn.shape)
    out[burn] = model.predict_proba(X)[:, 1]
    return out


def risk_from_prob(p, g, weather=None):
    """0-1 risk for the optimiser: normalised model output blended with the rule index
    (weather-aware when `weather` is given)."""
    q = p / (np.quantile(p[g.burnable], 0.99) + 1e-12)
    return np.clip(0.5 * np.clip(q, 0, 1) + 0.5 * rule_risk_index(g, weather), 0, 1)


def risk_class(p, g):
    """Vulnerable regions: 0 low, 1 moderate, 2 high, 3 very high (quantiles of burnable cells)."""
    qs = np.quantile(p[g.burnable], [0.5, 0.8, 0.95])
    return np.where(g.burnable, np.digitize(p, qs), -1)
