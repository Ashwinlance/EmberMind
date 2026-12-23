"""Blackout, step 3: score the estimates and forecasts on CAL01, the only scenario with a truth file.

Tuned cutoffs (18, 30, 42) were used to choose settings and to learn the sensors, so their scores flatter us.
Held-out cutoffs (54, 66) were not. Both come from the same single fire: this is not a test on a new fire.
BLIND01 and BLIND02 have no truth and are never scored here.

Compared methods
  EmberMind             the particle filter of blackout.py (mean of 5 seeds)
  hot packets only      now: cells with a reading of 0.6 or more, fires joined up; no simulation
  no new spread         forecast: nothing new catches fire
  growing ring          forecast: our estimate of the fire now, widened evenly at its average speed so far
  simulation, no heat   the same simulated fires and wind, but without the thermal packets
  true fire known       NOT a competitor: our forecast started from the real fire. Shows how much is plain chance
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.ndimage import binary_closing, binary_fill_holes, distance_transform_edt

from . import blackout as B
from . import packets
from .organisers import RAW, TUNE_CUTOFFS, load_truth
from .sim import BURNED, BURNING

TUNED, HELD_OUT = TUNE_CUTOFFS, (54, 66)
CUTOFFS = TUNED + HELD_OUT
SEEDS = 5
NOW, NEW = ("burning_now", "affected_now"), ("new_affected_3", "new_affected_6")
OURS, REFERENCE = "EmberMind", "true fire known (reference)"
NAMES = dict(burning_now="burning now", affected_now="affected now", new_affected_3="newly affected, +3 steps",
             new_affected_6="newly affected, +6 steps")


# ---- baselines --------------------------------------------------------------------------------------------
def hot_packets(known):
    """Now, from the packets alone. Burning: hot in the last 6 steps. Affected: ever hot, gaps closed and filled."""
    h = known["heat"]
    h = h[h["heat"] >= packets.COOL]
    m = {k: np.zeros((B.H, B.W), bool) for k in NOW}
    late = h[h["event_step"] > known["cutoff"] - packets.WINDOW]
    m["burning_now"][late["r"], late["c"]] = True
    m["affected_now"][h["r"], h["c"]] = True
    m["affected_now"] = binary_fill_holes(binary_closing(m["affected_now"], np.ones((3, 3))) | m["affected_now"])
    return m


def growing_ring(affected, cutoff, burnable):
    """The fire keeps widening at its average speed so far: radius of a circle of the same area / steps burned."""
    speed = np.sqrt(affected.sum() / np.pi) / cutoff
    dist = distance_transform_edt(~affected) if affected.any() else np.full(affected.shape, np.inf)
    return {f"new_affected_{h}": (dist > 0) & (dist <= speed * h) & burnable for h in B.HORIZONS}


def from_true_fire(grid, truth, wind, seed):
    f = B.Fires(grid, None, B.PARTICLES, seed)
    f.pace[:] = 1.0
    f.fire[:, truth["affected_now"]] = BURNED
    f.fire[:, truth["burning_now"]] = BURNING
    on = f.fire == BURNING
    f.left[on] = f.rng.integers(1, f.hi, int(on.sum()))
    return B.look_ahead(f, wind)


# ---- scores -----------------------------------------------------------------------------------------------
def rate(chance, yes, real):
    """Brier: mean squared error of the chances (lower is better). The rest judges the yes / no map (higher is better)."""
    both = (yes & real).sum()
    return dict(brier=float(((chance - real) ** 2).mean()), f1=2 * both / max(yes.sum() + real.sum(), 1),
                iou=both / max((yes | real).sum(), 1), precision=both / max(yes.sum(), 1), recall=both / max(real.sum(), 1),
                cells=int(yes.sum()), real_cells=int(real.sum()))


@lru_cache(maxsize=1)
def setup(raw):
    """What every run needs; read once per process."""
    from .pipeline import current_grid
    thermal, weather = packets.load(raw)
    return thermal, weather, current_grid("organisers"), B.calibrate(raw, thermal, weather)[0], B.start_cell(raw, "CAL01")


def one_run(job):
    """All methods at one cutoff with one seed. Returns (score rows, (chance, real) of our forecasts for the honesty table)."""
    raw, cutoff, seed = job
    thermal, weather, grid, tables, start = setup(raw)
    known = packets.prepare(thermal, weather, "CAL01", cutoff)
    chance = {OURS: B.forecast(grid, known, tables, start, seed)["chance"],
              "simulation, no heat": B.forecast(grid, known, tables, start, seed, use_heat=False)["chance"]}
    yes = {k: B.decide(v) for k, v in chance.items()}
    # the truth is opened only here, after every forecast is finished
    truth = load_truth(raw, (cutoff,))[cutoff]
    yes["hot packets only"] = hot_packets(known)
    yes["growing ring"] = growing_ring(yes[OURS]["affected_now"], cutoff, grid.burnable)
    yes["no new spread"] = {k: np.zeros_like(grid.burnable) for k in NEW}
    chance[REFERENCE] = from_true_fire(grid, truth, known["wind"][-1], seed)
    yes[REFERENCE] = {k: chance[REFERENCE][k] >= B.YES[k] for k in NEW}
    m = truth["burnable"]
    rows = [dict(cutoff=cutoff, seed=seed, method=name, target=k,
                 **rate(chance.get(name, y)[k][m].astype(float), y[k][m], truth[k][m])) for name, y in yes.items() for k in y]
    return rows, {k: (chance[OURS][k][m], truth[k][m]) for k in B.YES}


def score(raw=RAW, seeds=SEEDS, workers=None):
    jobs = [(raw, k, s) for k in CUTOFFS[::-1] for s in range(seeds)]
    with ProcessPoolExecutor(workers or min(4, os.cpu_count() or 1)) as ex:
        out = list(ex.map(one_run, jobs))
    return pd.DataFrame([r for rows, _ in out for r in rows]), {(j[1], j[2]): c for j, (_, c) in zip(jobs, out)}


def honesty(pairs, cutoffs, target):
    """Of the cells given a chance of about x %, how many were really affected?"""
    p, y = (np.concatenate([v[target][i] for (k, _), v in pairs.items() if k in cutoffs]) for i in (0, 1))
    bins = pd.cut(p, [-1, .02, .1, .2, .3, .4, .5, .7, 1.01])
    seeds = len({s for _, s in pairs})
    t = pd.DataFrame(dict(p=p, y=y)).groupby(bins, observed=True).agg(said=("p", "mean"), real=("y", "mean"), n=("y", "size"))
    return t.assign(n=(t["n"] / seeds).round().astype(int))


# ---- report -----------------------------------------------------------------------------------------------
ORDER = {**{k: [OURS, "hot packets only", "simulation, no heat"] for k in NOW},
         **{k: [OURS, "no new spread", "growing ring", "simulation, no heat", REFERENCE] for k in NEW}}


def table(df, cutoffs):
    d = df[df["cutoff"].isin(cutoffs)].groupby(["target", "method"])[["brier", "f1", "iou", "precision", "recall"]].mean()
    L = ["| what | method | Brier (lower is better) | F1 | IoU | precision | recall |", "|---|---|---|---|---|---|---|"]
    for k, names in ORDER.items():
        for n in names:
            r = d.loc[(k, n)]
            b = "**" if n == OURS else ""
            L.append(f"| {NAMES[k]} | {b}{n}{b} | {r.brier:.4f} | {r.f1:.2f} | {r.iou:.2f} | {r.precision:.2f} | {r.recall:.2f} |")
    return L


def losses(df):
    """Every cutoff where a real competitor scores at least as well as we do."""
    d = df[df["method"] != REFERENCE].groupby(["cutoff", "target", "method"])[["brier", "f1"]].mean()
    L = []
    for (k, t), g in d.groupby(level=[0, 1]):
        g = g.droplevel([0, 1])
        for n in g.index.drop(OURS):
            bad = [f"{lab} {g.loc[n, m]:.{q}f} against our {g.loc[OURS, m]:.{q}f}" for m, lab, q, s in (("brier", "Brier", 4, 1), ("f1", "F1", 2, -1))
                   if s * g.loc[n, m] <= s * g.loc[OURS, m]]
            if bad:
                L.append(f"- cutoff {k} ({'tuned' if k in TUNED else 'held out'}), {NAMES[t]}: \"{n}\" is as good or better: {', '.join(bad)}")
    return L or ["- none at any of the five cutoffs"]


def report(df, pairs, sensors, turns, path):
    ours = df[df["method"] == OURS]
    L = ["# Blackout: scores on CAL01 (SIMULATED fire supplied by the organisers)", "",
         f"Mean of {df['seed'].nunique()} random seeds. Scored on burnable cells (rock is left out). "
         "Only packets with `available_step <= cutoff` are used.", "",
         "**Read this first**", "",
         f"- Settings and sensor reliability were chosen on cutoffs {', '.join(map(str, TUNED))}. Those scores flatter us.",
         f"- Cutoffs {' and '.join(map(str, HELD_OUT))} were held out: all settings were committed to git before they were scored, and not "
         "changed afterwards. But they are not fully unseen: the truth file and the packets of all steps were looked at while planning.",
         "- All five cutoffs are moments of ONE fire. A good score here does not prove the same on another fire.",
         f"- Wind shifts found in the packets: steps {' and '.join(map(str, turns))}. The first falls inside the +6 window of cutoff 18, the second "
         "inside that of cutoff 42. No shift falls inside a held-out window, so the held-out forecasts are the easier ones in that respect.",
         "- BLIND01 and BLIND02 have no truth. Nothing here says how good those forecasts are.", ""]
    L += [f"## Held-out cutoffs ({', '.join(map(str, HELD_OUT))})", "", *table(df, HELD_OUT), "",
          f"## Tuned cutoffs ({', '.join(map(str, TUNED))})", "", *table(df, TUNED), "",
          "`no new spread` has F1 0 by definition: it never names a cell. Its Brier score is the share of cells that caught fire. "
          "`growing ring` starts from our own estimate of the fire, so it is a stronger baseline than it would be alone. "
          "Methods that only say yes or no are punished by the Brier score for every miss, so compare them on F1 too. "
          "`hot packets only` is weak at naming burning cells because most cells are not measured in any hour.", "",
          "`true fire known` is not a competitor: it starts from the real fire. Its misses are mostly chance and "
          "wind changes after the cutoff; the gap between us and it is roughly the price of not knowing exactly where the fire is.", "",
          "## Where we lose or draw", "", *losses(df), "",
          "## Every cutoff (EmberMind, mean and range over the seeds)", "",
          "| cutoff | what | cells we name | real cells | F1 | Brier |", "|---|---|---|---|---|---|"]
    for (k, t), g in ours.groupby(["cutoff", "target"]):
        L.append(f"| {k} {'(tuned)' if k in TUNED else '(held out)'} | {NAMES[t]} | {g['cells'].mean():.0f} | {g['real_cells'].iloc[0]} | "
                 f"{g['f1'].mean():.2f} ({g['f1'].min():.2f}-{g['f1'].max():.2f}) | {g['brier'].mean():.4f} |")
    for t in NEW:
        L += ["", f"## Are the chances honest? {NAMES[t]}, held-out cutoffs", "", "| chance we gave | really affected | cells |", "|---|---|---|"]
        L += [f"| {100 * r.said:.0f}% | {100 * r.real:.0f}% | {r.n} |" for r in honesty(pairs, HELD_OUT, t).itertuples()]
    L += ["", "## How far each source can be trusted", "",
          f"Learned on CAL01 from truth at cutoffs {', '.join(map(str, TUNED))} and packets that arrived by step {B.CALIB_STEP}. Hot = 0.65 or more after drift removal.", "",
          "| source | readings with a known answer | of burning cells | hot when burning | hot when clear | hot when burned out |", "|---|---|---|---|---|---|"]
    L += [f"| {r.source} | {r.readings} | {r.on_fire} | {100 * r.hot_when_burning:.0f}% | {100 * r.hot_when_clear:.0f}% | {100 * r.hot_when_burned:.0f}% |"
          for r in sensors.itertuples()]
    L += ["", "Few readings hit a cell that was certainly burning, so the \"hot when burning\" column is rough."]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(L), encoding="utf-8")


def build(raw=RAW, out="reports/organisers", seeds=SEEDS):
    df, pairs = score(raw, seeds)
    thermal, weather = packets.load(raw)
    _, sensors = B.calibrate(raw, thermal, weather)
    turns = packets.prepare(thermal, weather, "CAL01", max(CUTOFFS))["turns"]
    report(df, pairs, sensors, turns, Path(out, "blackout.md"))
    df.to_csv(Path(out, "blackout_scores.csv"), index=False)
    return df
