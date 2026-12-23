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


# ---- step 3: scoring ----
from fireline import blackout_score as S  # noqa: E402


def test_tuned_and_held_out_cutoffs_do_not_overlap():
    assert S.TUNED == TUNE_CUTOFFS and not set(S.TUNED) & set(S.HELD_OUT) and sorted(S.CUTOFFS) == [18, 30, 42, 54, 66]


def test_scores_by_hand():
    real_ = np.array([True, True, False, False])
    r = S.rate(np.array([1.0, 0.5, 0.5, 0.0]), np.array([True, False, True, False]), real_)
    assert r["brier"] == pytest.approx(0.125) and r["f1"] == pytest.approx(0.5) and r["iou"] == pytest.approx(1 / 3)
    nothing = S.rate(np.zeros(4), np.zeros(4, bool), real_)
    assert nothing["f1"] == 0 and nothing["brier"] == pytest.approx(0.5)


def test_growing_ring_keeps_its_average_speed():
    rr, cc = np.mgrid[:H, :W]
    fire = np.hypot(rr - 32, cc - 32) <= 10
    ring = S.growing_ring(fire, 20, np.ones((H, W), bool))              # radius 10 after 20 steps: half a cell per step
    assert not (ring["new_affected_3"] & fire).any() and (ring["new_affected_3"] <= ring["new_affected_6"]).all()
    assert np.hypot(rr - 32, cc - 32)[ring["new_affected_6"]].max() == pytest.approx(13, abs=0.6)


def test_losing_cases_are_listed():
    rows = [dict(cutoff=54, target="new_affected_3", method=m, brier=b, f1=f)
            for m, b, f in ((S.OURS, .05, .2), ("growing ring", .08, .3), ("no new spread", .06, 0.), (S.REFERENCE, .01, .9))]
    L = S.losses(pd.DataFrame(rows))
    assert len(L) == 1 and "growing ring" in L[0] and "held out" in L[0] and "Brier" not in L[0]


@real
def test_only_the_calibration_fire_can_be_scored():
    """The truth file holds CAL01 only, and the report says that the blind fires are not scored."""
    assert set(pd.read_csv(RAW / "calibration_truth.csv")["scenario_id"]) == {"CAL01"}
    src = inspect.getsource(S)
    assert '"CAL01"' in src and "BLIND01 and BLIND02 have no truth" in src


# ---- step 4: the export file ----
from fireline import blackout_export as X  # noqa: E402


def fake_table(scenario="BLIND01", cutoff=18):
    rng, rock = np.random.default_rng(1), np.zeros((H, W), bool)
    rock[5, 7] = True
    chance = {k: np.where(rock, 0.0, rng.random((H, W))) for k in B.YES}
    return X.to_table(scenario, cutoff, chance, ~rock), chance


def test_export_rows_point_at_the_right_cells():
    t, chance = fake_table()
    X.check(t, ["BLIND01"], [18])
    assert t["cell_id"].tolist() == [f"C{i:04d}" for i in range(H * W)]
    south_west, rock = t.iloc[0], t[t["burnable"] == 0]                 # C0000 is x = 0, y = 0: the bottom left cell
    assert south_west["p_affected_now"] == pytest.approx(chance["affected_now"][H - 1, 0], abs=1e-4)
    assert rock["cell_id"].tolist() == [f"C{(H - 1 - 5) * W + 7:04d}"]


def test_a_contradicting_file_is_refused():
    t, _ = fake_table()
    i = t.index[(t["affected_now"] == 1) & (t["burnable"] == 1)][0]
    t.loc[i, "new_affected_6"] = 1
    with pytest.raises(AssertionError):
        X.check(t, ["BLIND01"], [18])


@real
def test_export_starts_with_the_columns_of_the_truth_file():
    truth = pd.read_csv(RAW / "calibration_truth.csv", nrows=1)
    assert X.COLUMNS[:len(truth.columns)] == list(truth.columns)
    assert X.COLUMNS[len(truth.columns):] == [f"p_{a}" for a in X.ANSWERS]
    assert "CAL01" not in X.BLIND
