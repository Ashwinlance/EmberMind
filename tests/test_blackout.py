"""Blackout steps 2-4: the fire tracker, its forecast, the scores and the export file."""
import inspect

import numpy as np
import pandas as pd
import pytest

from fireline import blackout as B
from fireline import packets as P
from fireline.grid import H, W, synthetic_nilgiris
from fireline.organisers import RAW, TUNE_CUTOFFS
from fireline.sim import BURNED, BURNING, UNBURNED

real = pytest.mark.skipif(not (RAW / "thermal_packets.csv").exists(), reason="organisers' packets not here")
SPREAD = dict(intercept=-2.0, fuel_density=3.0, moisture=-5.0, slope_deg=0.045, wind_toward_target_ms=0.12, diagonal=-0.4,
              moisture_median=0.25, burn_steps=[4, 7])
# a simple sensor: hot (last class) when burning, cool (first class) otherwise, wrong once in ten
CLEAR = np.full(10, 0.1 / 9); CLEAR[0] = 0.9
HOT = np.full(10, 0.1 / 9); HOT[9] = 0.9
SENSOR = {"DRONE_A": np.array([CLEAR, HOT, CLEAR])}
START = (32, 32)


@pytest.fixture(scope="module")
def grid():
    g = synthetic_nilgiris()
    g.spread = SPREAD
    return g


def known(steps, readings=(), frm=270.0):
    heat = pd.DataFrame(list(readings), columns=["source_id", "event_step", "r", "c", "x"]).astype(dict(event_step=int, r=int, c=int, x=float))
    return dict(cutoff=steps, wind=[dict(wind_speed=8.0, wind_from=frm)] * (steps + 1), heat=heat)


def test_fires_move_like_the_simulator(grid):
    """The array version must follow sim.FittedEngine: same mean size after 12 steps."""
    from fireline.sim import FittedEngine
    wind, eng = dict(wind_speed=6.0, wind_from=270.0), FittedEngine(grid)
    sizes = []
    for s in range(60):
        st = eng.init_state([START], seed=s)
        for _ in range(12):
            eng.step(st, wind)
        sizes.append(((st.fire == BURNING) | (st.fire == BURNED)).sum())
    f = B.Fires(grid, START, 300, seed=1)
    f.pace[:] = 1.0
    for _ in range(12):
        f.step(wind)
    mine = (f.fire != UNBURNED).sum((1, 2))
    assert abs(mine.mean() - np.mean(sizes)) < 4 * np.hypot(np.std(sizes) / 60 ** .5, mine.std() / 300 ** .5)
    assert not (f.fire[:, ~grid.burnable] != UNBURNED).any()


def test_packets_pull_the_estimate_toward_what_they_saw(grid):
    """Where the fire may or may not have arrived, hot readings must raise the chance and cool ones must lower it."""
    now = lambda rows=(): B.forecast(grid, known(8, rows), SENSOR, START, particles=80)["chance"]["burning_now"]
    prior = now()
    r, c = np.unravel_index(np.abs(prior - 0.5).argmin(), prior.shape)
    saw = lambda x: now([("DRONE_A", s, r, c, x) for s in (7, 8) for _ in range(3)])[r, c]
    assert saw(.95) > prior[r, c] + 0.15 and saw(.0) < prior[r, c] - 0.15


def test_forecast_goes_with_the_wind_and_adds_up(grid):
    out = B.forecast(grid, known(8, frm=270.0), SENSOR, START, particles=80)["chance"]      # from west: moves east
    assert out["new_affected_6"][:, 33:].sum() > out["new_affected_6"][:, :32].sum()
    assert (out["new_affected_3"] <= out["new_affected_6"] + 1e-9).all()
    assert (out["burning_now"] <= out["affected_now"] + 1e-9).all()
    assert all((p >= 0).all() and (p <= 1).all() and not p[~grid.burnable].any() for p in out.values())


def test_yes_no_answers_do_not_contradict_each_other():
    rng = np.random.default_rng(0)
    yes = B.decide({k: rng.random((H, W)) for k in B.YES})
    assert not (yes["burning_now"] & ~yes["affected_now"]).any()
    assert not (yes["new_affected_6"] & yes["affected_now"]).any()
    assert not (yes["new_affected_3"] & ~yes["new_affected_6"]).any()


def test_the_forecaster_cannot_be_given_the_truth():
    assert not any("truth" in p for f in (B.forecast, B.look_ahead, P.prepare) for p in inspect.signature(f).parameters)


@real
def test_late_packets_do_not_change_the_forecast():
    """End to end: with every late packet removed or turned into nonsense, the forecast is the same to the last digit."""
    from fireline.pipeline import current_grid
    g = current_grid("organisers")
    th, we = P.load()
    tables = B.calibrate(RAW, th, we)[0]
    start = B.start_cell(RAW, "BLIND01")
    want = B.forecast(g, P.prepare(th, we, "BLIND01", 18), tables, start, particles=30)["chance"]
    bad = th.copy()
    bad.loc[bad["available_step"] > 18, "thermal_value"] = 0.99
    for t2, w2 in ((bad, we), (th[th["available_step"] <= 18], we[we["available_step"] <= 18])):
        got = B.forecast(g, P.prepare(t2, w2, "BLIND01", 18), tables, start, particles=30)["chance"]
        assert all(np.array_equal(got[k], want[k]) for k in want)


@real
def test_sensor_reliability_never_saw_the_held_out_cutoffs(monkeypatch):
    """Only truth at 18, 30 and 42 and packets that arrived by step 48 are used, and the hot readings make sense."""
    assert TUNE_CUTOFFS == (18, 30, 42) and B.CALIB_STEP == 48
    seen = {}
    real_prepare, real_truth = P.prepare, B.load_truth
    monkeypatch.setattr(P, "prepare", lambda t, w, s, k: seen.update(scenario=s, cutoff=k) or real_prepare(t, w, s, k))
    monkeypatch.setattr(B, "load_truth", lambda raw: seen.update(truth=sorted(real_truth(raw))) or real_truth(raw))
    tables, info = B.calibrate()
    assert seen == dict(scenario="CAL01", cutoff=48, truth=[18, 30, 42])
    assert set(tables) == set(P.SOURCES) and all(np.allclose(t.sum(1), 1) for t in tables.values())
    assert (info["hot_when_burning"] > 5 * info["hot_when_clear"]).all()
