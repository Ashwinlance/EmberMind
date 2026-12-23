"""Blackout, step 4: write the forecasts for the blind scenarios to a CSV file.

THE FORMAT IS PROVISIONAL. The brief with the official one has not arrived, so the file mirrors calibration_truth.csv
and adds one chance column per answer. If the format changes, only this file changes: edit COLUMNS (names and order)
or to_table() (one row per cell). The forecaster knows nothing about it.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from . import blackout as B
from . import packets
from .grid import H, W
from .organisers import RAW, rc_cell

BLIND = ("BLIND01", "BLIND02")
SEED = 0
FILE = "blackout_blind_predictions_PROVISIONAL.csv"
ANSWERS = ["burning_now", "affected_now", "new_affected_3", "new_affected_6"]
COLUMNS = ["scenario_id", "cutoff_step", "cell_id", *ANSWERS, "burnable", *(f"p_{a}" for a in ANSWERS)]


def to_table(scenario, cutoff, chance, burnable):
    """One forecast -> one row per cell, sorted by cell_id like the truth file."""
    r, c = np.mgrid[:H, :W]
    d = pd.DataFrame(dict(scenario_id=scenario, cutoff_step=cutoff, cell_id=[rc_cell(a, b) for a, b in zip(r.ravel(), c.ravel())],
                          burnable=burnable.ravel().astype(int)))
    for k, yes in B.decide(chance).items():
        d[k] = yes.ravel().astype(int)
        d[f"p_{k}"] = chance[k].ravel().round(4)
    return d.sort_values("cell_id")[COLUMNS].reset_index(drop=True)


def check(table, scenarios, cutoffs):
    """Refuse to write a file that is incomplete or contradicts itself."""
    assert list(table.columns) == COLUMNS and not table.isna().any().any()
    assert len(table) == len(scenarios) * len(cutoffs) * H * W and not table.duplicated(["scenario_id", "cutoff_step", "cell_id"]).any()
    assert table[ANSWERS + ["burnable"]].isin([0, 1]).all().all() and table[[f"p_{a}" for a in ANSWERS]].stack().between(0, 1).all()
    assert not ((table["burning_now"] == 1) & (table["affected_now"] == 0)).any()
    assert not ((table["new_affected_6"] == 1) & (table["affected_now"] == 1)).any()
    assert not ((table["new_affected_3"] == 1) & (table["new_affected_6"] == 0)).any()
    assert not table.loc[table["burnable"] == 0, ANSWERS].any().any()


def one_forecast(job):
    from .pipeline import current_grid
    raw, scenario, cutoff, particles = job
    thermal, weather = packets.load(raw)
    grid = current_grid("organisers")
    tables, _ = B.calibrate(raw, thermal, weather)
    known = packets.prepare(thermal, weather, scenario, cutoff)
    out = B.forecast(grid, known, tables, B.start_cell(raw, scenario), SEED, particles)
    return to_table(scenario, cutoff, out["chance"], grid.burnable)


def export(raw=RAW, out="reports/organisers", scenarios=BLIND, particles=B.PARTICLES, workers=4):
    """Forecast every blind checkpoint in checkpoints.csv and write the file. Returns (table, path)."""
    cp = pd.read_csv(Path(raw, "checkpoints.csv"))
    cp = cp[cp["scenario_id"].isin(scenarios)]
    assert (cp["forecast_horizon_steps_1"] == B.HORIZONS[0]).all() and (cp["forecast_horizon_steps_2"] == B.HORIZONS[1]).all()
    jobs = [(raw, r.scenario_id, int(r.cutoff_step), particles) for r in cp.itertuples()]
    with ProcessPoolExecutor(workers) as ex:
        table = pd.concat(ex.map(one_forecast, jobs), ignore_index=True)
    check(table, scenarios, cp["cutoff_step"].unique())
    path = Path(out, FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(path, index=False)
    return table, path
