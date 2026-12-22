"""Experiment runner: S scenarios x N seeds x strategies under identical initial conditions.
Writes reports/comparison.csv and reports/comparison.md. All results are SIMULATED."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .world import World, scenario_names

METRICS = ["burned_ha", "high_risk_burned_ha", "containment_min", "water_l", "travel_km",
           "unit_active_h", "refills", "retreats", "runtime_s"]


def run_one(grid, scenario, strategy, seed, risk=None, steps=72):
    w = World(grid, scenario, strategy, seed=seed, risk=risk, steps=steps).run()
    return dict(w.metrics(), **{k: v for k, v in w.manifest().items() if k in
                               ("run_id", "data_hash", "scenario", "seed", "strategy")})


def replay(grid, manifest: dict, risk=None):
    """Re-run any result from its manifest (one-click replay)."""
    w = World(grid, manifest["scenario"], manifest["strategy"], seed=manifest["seed"],
              steps=manifest["steps"], noise_sigma=manifest["noise_sigma"], risk=risk,
              ignition=tuple(manifest["ignition"])).run()
    return w


def compare(grid, seeds=10, scenarios=None, strategies=("no_intervention", "baseline", "optimised"),
            risk=None, out_dir="reports", steps=72):
    scenarios = scenarios or scenario_names(grid)
    rows = [run_one(grid, sc, st, s, risk, steps) for sc in scenarios for s in range(seeds) for st in strategies]
    df = pd.DataFrame(rows)
    out = Path(out_dir); out.mkdir(exist_ok=True, parents=True)
    df.to_csv(out / "comparison.csv", index=False)
    (out / "comparison.md").write_text(to_markdown(df, grid, seeds), encoding="utf-8")
    return df


def to_markdown(df, grid, seeds):
    L = ["# Baseline vs optimised: SIMULATED results", "",
         f"Grid `{grid.name}` (data hash `{grid.data_hash()}`), {seeds} seeds per scenario, "
         "identical initial conditions per seed (same grid, ignition, weather, roster and RNG seed).", "",
         "## Mean ± std per scenario", ""]
    agg = df.groupby(["scenario", "strategy"])[METRICS[:6]].agg(["mean", "std"]).round(1)
    cols = ["burned_ha", "high_risk_burned_ha", "containment_min", "water_l", "travel_km", "unit_active_h"]
    L.append("| scenario | strategy | " + " | ".join(cols) + " |")
    L.append("|---" * (len(cols) + 2) + "|")
    for (sc, st), r in agg.iterrows():
        L.append(f"| {sc} | {st} | " + " | ".join(f"{r[(c, 'mean')]} ± {r[(c, 'std')]}" for c in cols) + " |")
    L += ["", "## Optimised vs baseline (paired by seed)", "",
          "| scenario | burned ha (base → opt) | change | win rate | losses |", "|---|---|---|---|---|"]
    for sc, g in df.groupby("scenario"):
        b = g[g.strategy == "baseline"].set_index("seed")["burned_ha"]
        o = g[g.strategy == "optimised"].set_index("seed")["burned_ha"]
        if b.empty or o.empty:
            continue
        diff = (o - b)
        pct = 100 * diff.mean() / max(b.mean(), 1e-9)
        losses = list(diff[diff > 0].index)
        L.append(f"| {sc} | {b.mean():.0f} → {o.mean():.0f} | {pct:+.0f}% | "
                 f"{(diff < 0).mean() * 100:.0f}% | seeds {losses if losses else 'none'} |")
    L += ["", "Containment time is NaN when the fire is not contained within the horizon.",
          "Label: SIMULATED result from a simplified model, not an operational forecast."]
    return "\n".join(L)


def ablation(grid, seeds=5, scenarios=("steady", "wind_shift"), risk=None, out_dir="reports"):
    """Which part of the optimiser matters? (risk priority, look-ahead)"""
    strategies = ("baseline", "opt_no_lookahead", "opt_no_risk", "optimised")
    rows = [run_one(grid, sc, st, s, risk) for sc in scenarios for s in range(seeds) for st in strategies]
    df = pd.DataFrame(rows)
    t = df.groupby("strategy")[["burned_ha", "high_risk_burned_ha"]].mean().round(1).loc[list(strategies)]
    md = ["# Ablation (SIMULATED)", "", f"{seeds} seeds x {list(scenarios)}", "",
          "| strategy | burned ha | high-risk ha burned |", "|---|---|---|"]
    md += [f"| {k} | {r.burned_ha} | {r.high_risk_burned_ha} |" for k, r in t.iterrows()]
    Path(out_dir, "ablation.md").write_text("\n".join(md), encoding="utf-8")
    return t
