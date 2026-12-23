"""Experiment runner: S scenarios x N seeds x strategies under identical initial conditions.
Writes reports/comparison.csv and reports/comparison.md. All results are SIMULATED."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .world import World, scenario_for, scenario_names

METRICS = ["burned_ha", "high_risk_burned_ha", "containment_min", "water_l", "travel_km",
           "unit_active_h", "refills", "retreats", "runtime_s"]


def run_one(grid, scenario, strategy, seed, risk=None, steps=72):
    w = World(grid, scenario, strategy, seed=seed, risk=risk, steps=steps).run()
    return dict(w.metrics(), **{k: v for k, v in w.manifest().items() if k in
                               ("run_id", "data_hash", "scenario", "seed", "strategy")})


def run_many(fn, jobs, workers=1):
    """fn(*job) for every job, in order. More workers only make it faster: every run has its own seed."""
    if workers <= 1:
        return [fn(*j) for j in jobs]
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(workers) as pool:
        return list(pool.map(fn, *zip(*jobs), chunksize=max(1, len(jobs) // (workers * 6))))


def replay(grid, manifest: dict, risk=None):
    """Re-run any result from its manifest (one-click replay)."""
    w = World(grid, manifest["scenario"], manifest["strategy"], seed=manifest["seed"],
              steps=manifest["steps"], noise_sigma=manifest["noise_sigma"], risk=risk,
              ignition=tuple(manifest["ignition"])).run()
    return w


STRATS = ("no_intervention", "baseline", "optimised")


def compare(grid, seeds=10, scenarios=None, strategies=STRATS,
            risk=None, out_dir="reports", steps=72, workers=1):
    scenarios = scenarios or distinct_scenarios(grid)
    if grid.units and strategies == STRATS:
        strategies = (*STRATS, "nearest_front")
    rows = run_many(run_one, [(grid, sc, st, s, risk, steps) for sc in scenarios for s in range(seeds) for st in strategies], workers)
    df = pd.DataFrame(rows)
    out = Path(out_dir); out.mkdir(exist_ok=True, parents=True)
    df.to_csv(out / "comparison.csv", index=False)
    (out / "comparison.md").write_text(to_markdown(df, grid, seeds), encoding="utf-8")
    return df


def paired_rows(df, ref):
    """Table rows: optimised against `ref`, same seeds, per scenario and over all of them."""
    rows, groups = [], [*df.groupby("scenario"), *([("**all**", df)] if df.scenario.nunique() > 1 else [])]
    for sc, g in groups:
        b, o = (g[g.strategy == k].set_index(["scenario", "seed"]) for k in (ref, "optimised"))
        if b.empty or o.empty:
            continue
        diff = o.burned_ha - b.burned_ha
        lost = [int((~x["contained"].astype(bool)).sum()) for x in (b, o)]
        worse = [f"{i[1]} ({o.burned_ha[i]:.0f} vs {b.burned_ha[i]:.0f})" for i in diff[diff > 0].index]
        rows.append(f"| {sc} | {b.burned_ha.mean():.0f} → {o.burned_ha.mean():.0f} | {100 * diff.mean() / max(b.burned_ha.mean(), 1e-9):+.0f}% | "
                    f"{b.burned_ha.median():.0f} → {o.burned_ha.median():.0f} | {lost[0]} / {lost[1]} of {len(b)} | {(diff < 0).mean() * 100:.0f}% | "
                    + (f"{len(worse)} of {len(b)}" if sc == "**all**" else f"seeds {', '.join(worse)}" if worse else "none") + " |")
    return rows


def distinct_scenarios(grid):
    """Scenarios that start and develop differently. On the organisers' map `long_burn` is the same fire as `steady`
    (it only runs longer in the wind-shift test), so counting both would count the same runs twice."""
    seen, out = [], []
    for name in scenario_names(grid):
        sc = {k: v for k, v in scenario_for(grid, name).items() if k != "roster" or not grid.units}      # supplied units ignore the roster
        if sc not in seen:
            seen.append(sc); out.append(name)
    return out


def to_markdown(df, grid, seeds):
    L = ["# Baseline vs optimised: SIMULATED results", "",
         f"Grid `{grid.name}` (data hash `{grid.data_hash()}`), {seeds} seeds per scenario, "
         "identical initial conditions per seed (same grid, ignition, weather, roster and RNG seed).",
         *([f"Units leave {grid_delay(grid)} min after the fire starts (ASSUMED)."] if grid_delay(grid) else []), "",
         "## Mean ± std per scenario", ""]
    third = "cells_treated" if grid.units else "water_l"               # supplied units: capacity is counted in cells
    agg = df.groupby(["scenario", "strategy"])[[*METRICS[:6], "cells_treated"]].agg(["mean", "std"]).round(1)
    cols = ["burned_ha", "high_risk_burned_ha", "containment_min", third, "travel_km", "unit_active_h"]
    L.append("| scenario | strategy | " + " | ".join(cols) + " |")
    L.append("|---" * (len(cols) + 2) + "|")
    for (sc, st), r in agg.iterrows():
        L.append(f"| {sc} | {st} | " + " | ".join(f"{r[(c, 'mean')]} ± {r[(c, 'std')]}" for c in cols) + " |")
    L += ["", "## Optimised vs baseline (paired by seed)", "",
          "| scenario | mean burned ha (→ opt) | change | median ha (→ opt) | not contained (first / opt) | win rate | optimised worse in (its ha vs theirs) |",
          "|---|---|---|---|---|---|---|"]
    HEAD = L[-2:]
    L += paired_rows(df, "baseline")
    if "nearest_front" in set(df.strategy):
        L += ["", "## Optimised vs nearest_front, a stronger simple rule (paired by seed)", "",
              "nearest_front: every step each unit goes to the nearest cell the fire can still spread from, never two units to the same cell. "
              "It coordinates, but has no forecast, risk map or firebreaks. The baseline does not coordinate, so this is the harder comparison.", "",
              *HEAD, *paired_rows(df, "nearest_front")]
    L += ["", "A few fires that get away dominate a mean, so read the median and the \"not contained\" column with it.",
          "Containment time is NaN when the fire is not contained within the horizon.",
          "Label: SIMULATED result from a simplified model, not an operational forecast."]
    return "\n".join(L)


def grid_delay(grid):
    """Minutes before the units leave on this map (0 if its scenarios say nothing about it)."""
    return max([10 * s.get("dispatch_step", 0) for s in (grid.scenarios or {}).values()], default=0)


def run_delay(grid, scenario, strategy, seed, risk, delay_min):
    """One run whose units leave `delay_min` minutes after the fire starts."""
    w = World(grid, dict(scenario_for(grid, scenario), dispatch_step=delay_min // 10), strategy, seed=seed, risk=risk).run()
    return dict(scenario=scenario, strategy=strategy, seed=seed, delay_min=delay_min, burned_ha=w.burned_ha(), contained=w.contained_at is not None)


def delay_sweep(grid, seeds=10, delays=(0, 30, 60, 90, 120), risk=None, out_dir="reports", workers=1):
    """How much do the results depend on the assumed delay? Every scenario, three planners -> delay.md / delay.csv"""
    refs, scs = ("baseline", "nearest_front"), distinct_scenarios(grid)
    df = pd.DataFrame(run_many(run_delay, [(grid, sc, st, s, risk, d) for d in delays for sc in scs for s in range(seeds)
                                           for st in (*refs, "optimised")], workers))
    out = Path(out_dir)
    df.to_csv(out / "delay.csv", index=False)
    L = ["# How long before the units leave? (SIMULATED)", "",
         f"The delay is ASSUMED. Every other report uses {grid_delay(grid)} min, chosen after a first look without a delay (where the baseline often won) and before any run with one. {len(scs)} scenarios x {seeds} seeds, "
         "same start for all planners. `baseline`: nearest burning cell, no coordination. `nearest_front`: nearest spreading cell, one unit per cell.", "",
         "| delay (min) | mean ha: baseline / nearest_front / optimised | median ha | not contained | optimised worse than baseline | worse than nearest_front |",
         "|---|---|---|---|---|---|"]
    t = df.pivot_table(index=["delay_min", "scenario", "seed"], columns="strategy", values="burned_ha")
    c = df.pivot_table(index=["delay_min", "scenario", "seed"], columns="strategy", values="contained", aggfunc="first").astype(bool)
    trio = lambda x: " / ".join(f"{x[k]:.0f}" for k in (*refs, "optimised"))
    for d in delays:
        x = t.loc[d]
        L.append(f"| {d} | {trio(x.mean())} | {trio(x.median())} | {trio((~c.loc[d]).sum())} of {len(x)} | "
                 + " | ".join(f"{(x.optimised > x[r]).sum()} of {len(x)}" for r in refs) + " |")
    L += ["", "## Mean burned ha per scenario: baseline / nearest_front / optimised", "",
          "| scenario | " + " | ".join(f"{d} min" for d in delays) + " |", "|---" * (len(delays) + 1) + "|"]
    L += [f"| {sc} | " + " | ".join(trio(t.loc[d].loc[sc].mean()) for d in delays) + " |" for sc in scs]
    (out / "delay.md").write_text("\n".join(L), encoding="utf-8")
    return df


def ablation(grid, seeds=5, scenarios=("steady", "wind_shift"), risk=None, out_dir="reports", workers=1):
    """Which part of the optimiser matters? (risk priority, look-ahead)"""
    strategies = ("baseline", "nearest_front", "opt_no_lookahead", "opt_no_risk", "optimised")
    rows = run_many(run_one, [(grid, sc, st, s, risk) for sc in scenarios for s in range(seeds) for st in strategies], workers)
    df = pd.DataFrame(rows)
    t = df.groupby("strategy")[["burned_ha", "high_risk_burned_ha"]].mean().round(1).loc[list(strategies)]
    md = ["# Ablation (SIMULATED)", "", f"{seeds} seeds x {list(scenarios)}", "",
          "| strategy | burned ha | high-risk ha burned |", "|---|---|---|"]
    md += [f"| {k} | {r.burned_ha} | {r.high_risk_burned_ha} |" for k, r in t.iterrows()]
    Path(out_dir, "ablation.md").write_text("\n".join(md), encoding="utf-8")
    return t
