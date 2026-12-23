"""Phase 1: the organisers' core data. Direction, cleaning, units, spread rule, second map.
Tests on the real files are skipped where they are not present (they are not in the repository)."""
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fireline import organisers as O
from fireline import pipeline
from fireline.agents import roster_for
from fireline.grid import GRASS, H, NONE, SHOLA, W, rule_risk_index, synthetic_nilgiris
from fireline.preprocess import Report, load_grid_stack, save_map
from fireline.sim import BREAK, BURNED, BURNING, SUPPRESSED, UNBURNED, Engine, FittedEngine, make_engine
from fireline.strategy import predict_arrival
from fireline.world import World, scenario_for, scenario_names

ROOT = Path(__file__).resolve().parents[1]
real = pytest.mark.skipif(not (O.available() and (O.RAW / "calibration_truth.csv").exists()),
                          reason="organisers' data not on this computer")
FLAT = dict(intercept=-2.0, fuel_density=3.0, moisture=-5.0, slope_deg=0.045, wind_toward_target_ms=0.12, diagonal=-0.4,
            moisture_median=0.25, burn_steps=[4, 7])


def raw_folder(tmp_path):
    """Small made-up files in the organisers' format, with every kind of error we were told to expect."""
    core = tmp_path / "raw" / "core_reference"
    core.mkdir(parents=True)
    n = np.arange(H * W)
    t = pd.DataFrame(dict(cell_id=[f"C{i:04d}" for i in n], x_m=n % W * 100, y_m=n // W * 100, elevation=1500.0 + n // W,
                          elevation_unit="m", fuel_density=0.5, fuel_moisture=0.2, land_cover="grass"))
    t.loc[5, ["elevation", "elevation_unit"]] = [1505 / 0.3048, "ft"]
    t.loc[6, "fuel_density"] = -999.0
    t.loc[7, "fuel_moisture"] = np.nan
    t.loc[8, "land_cover"] = "rock"
    pd.concat([t, t.iloc[[10]]]).sample(frac=1, random_state=0).to_csv(core / "terrain.csv", index=False)
    w = pd.DataFrame([dict(station_id=f"S{s}", hour=h, x_m=0, y_m=0, wind_speed=5.0, speed_unit="m/s", wind_from_deg=90.0,
                           temp_c=25.0, humidity_pct=40.0) for h in range(24) for s in range(5)])
    w.loc[0, ["wind_speed", "speed_unit"]] = [18.0, "km/h"]           # = 5 m/s
    w.loc[1, "wind_speed"] = 95.0                                     # fault code
    w.loc[2, "wind_from_deg"] = 400.0                                 # fault code, NOT 40 degrees
    w.loc[3, "humidity_pct"] = 145.0
    w.loc[4, "temp_c"] = -999.0
    pd.concat([w, w.iloc[[9]]]).to_csv(core / "weather.csv", index=False)
    pd.DataFrame(dict(unit_id=["U1", "U2"], start_cell=["C0000", "C4095"], speed_m_per_min=[90, 50], capacity_cells=[2, 3],
                      cooldown_min=[25, 40])).to_csv(core / "resources.csv", index=False)
    rng = np.random.default_rng(0)
    m = 3000
    h = pd.DataFrame(dict(scenario_id=rng.integers(0, 30, m), fuel_density=rng.random(m), moisture=rng.random(m) / 2,
                          slope_deg=rng.uniform(-30, 30, m), wind_toward_target_ms=rng.uniform(-12, 12, m),
                          distance_m=rng.choice([100.0, 141.42], m), ignited_next_step=0))
    h["diagonal"] = (h.distance_m > 120) * 1.0
    h["ignited_next_step"] = (rng.random(m) < O.spread_p(FLAT, h)).astype(int)
    h.drop(columns="diagonal").to_csv(core / "historical_transitions.csv", index=False)
    return tmp_path / "raw"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("org")
    g, weather, rep = O.build(raw_folder(tmp), tmp / "out", tmp / "reports")
    return dict(g=g, weather=weather, rep={(i["layer"], i["issue"].split(" (")[0]): i["count"] for i in rep.items}, tmp=tmp)


# ---- direction ---------------------------------------------------------------------------------------------
def test_cell_ids_count_from_the_south_west_corner():
    assert O.cell_rc("C0000") == (63, 0)            # x = 0, y = 0: south-west = our last row
    assert O.cell_rc("C0063") == (63, 63) and O.cell_rc("C4032") == (0, 0) and O.cell_rc("C4095") == (0, 63)
    assert O.cell_rc("C2015") == (32, 31)
    assert all(O.rc_cell(*O.cell_rc(f"C{i:04d}")) == f"C{i:04d}" for i in range(H * W))
    r, c = O.cell_rc(pd.Series(["C0064", "C2015"]))
    assert list(r) == [62, 32] and list(c) == [0, 31]


def test_terrain_lands_on_the_right_rows(built):
    z = built["g"].elevation
    assert z[63, 0] == 1500 and z[0, 0] == 1563     # y grows to the north, so the made-up slope rises to row 0
    assert z[63, 5] == pytest.approx(1505)          # the one cell given in feet


@real
def test_cal01_fire_and_wind_agree_only_if_y_points_north(tmp_path):
    g = O.build(out=tmp_path / "out", reports=tmp_path / "reports")[0]
    assert np.array_equal(O.load_truth()[18]["burnable"], g.burnable)       # rock lies exactly where the truth says
    t = O.orientation_check(g, runs=12)
    assert t["y = north"].mean() < 0.75 * t["y = south"].mean()
    assert (t["y = north"] < t["y = south"]).loc[[30, 42]].all()            # after the wind has turned it is clear every time


# ---- cleaning ----------------------------------------------------------------------------------------------
def test_every_planted_error_is_found_and_counted(built):
    rep, g = built["rep"], built["g"]
    assert rep["terrain", "exact duplicate rows"] == 1 and rep["terrain", "elevation in feet"] == 1
    assert rep["terrain", "missing fuel density"] == 1 and rep["terrain", "missing fuel moisture"] == 1
    assert g.density[O.cell_rc("C0006")] == 0.5 and g.moisture[O.cell_rc("C0007")] == 20.0      # median, in %
    assert g.veg[O.cell_rc("C0008")] == NONE and not g.burnable[O.cell_rc("C0008")] and not g.water.any()
    assert rep["weather", "exact duplicate rows"] == 1 and rep["weather", "wind speed in km/h"] == 1
    assert rep["weather", "wind outside 0-40 m/s"] == 1 and rep["weather", "wind direction outside 0-360"] == 1
    assert rep["weather", "humidity outside 0-100 %"] == 1 and rep["weather", "values coded as -999"] == 1


def test_faults_are_dropped_not_converted(built):
    w = built["weather"]
    assert len(w) == 144 and np.allclose(w.wind_speed, 5.0) and np.allclose(w.wind_from, 90.0)   # 400 deg is not 40 deg
    assert np.allclose(w.rh_pct, 40.0) and np.allclose(w.temp_c, 25.0)


def test_wind_is_averaged_as_a_vector():
    df = pd.DataFrame(dict(wind_speed=[5.0, 5.0], speed_unit="m/s", wind_from_deg=[350.0, 10.0], temp_c=20.0, humidity_pct=50.0))
    d = O.clean_readings(df, Report(), "x")
    speed, frm = O.wind_from_parts(d.east.mean(), d.north.mean())
    assert min(frm, 360 - frm) < 1e-6 and speed == pytest.approx(5 * np.cos(np.radians(10)))      # north, not south


# ---- spread rule and engine --------------------------------------------------------------------------------
def test_fit_recovers_the_rule_and_never_mixes_scenarios(built):
    c = built["g"].spread
    for k, tol in (("fuel_density", 0.6), ("moisture", 1.0), ("slope_deg", 0.01), ("wind_toward_target_ms", 0.03)):
        assert c[k] == pytest.approx(FLAT[k], abs=tol)
    h = O.clean_history(built["tmp"] / "raw/core_reference/historical_transitions.csv", Report())
    scores, oof = O.compare_spread_models(h)          # asserts inside that no scenario is in both parts
    used = scores.loc["logistic regression (used)"]
    assert used.log_loss < scores.loc["wind only"].log_loss < scores.loc["always the average"].log_loss
    assert abs(oof.mean() - h.ignited_next_step.mean()) < 0.01


def fire_after(g, steps, seed=0, **weather):
    eng = make_engine(g)
    st = eng.init_state([(32, 32)], seed=seed)
    for _ in range(steps):
        eng.step(st, weather)
    return st, eng


def test_fitted_engine_follows_wind_and_burns_4_to_7_steps(built):
    g = built["g"]
    assert isinstance(make_engine(g), FittedEngine) and type(make_engine(synthetic_nilgiris())) is Engine
    st, _ = fire_after(g, 25, wind_speed=9.0, wind_from=270.0)
    cells = np.argwhere(np.isin(st.fire, (BURNING, BURNED)))
    assert cells[:, 1].mean() > 34 and len(cells) > 60                       # west wind pushes the fire east
    lit = np.isfinite(st.t_ignite)
    lasts = (st.t_out[lit] - st.t_ignite[lit]) / 10
    assert set(np.unique(lasts)) == {4, 5, 6, 7}
    assert ((st.fire == BURNING) == (lit & (st.t_out > st.t_min))).all()     # states match the clock exactly
    assert (st.fire[~g.burnable] >= SUPPRESSED).all()                        # rock never burns
    again, _ = fire_after(g, 25, wind_speed=9.0, wind_from=270.0)
    assert np.array_equal(st.fire, again.fire)                               # same seed, same fire


def test_one_step_chance_is_the_fitted_chance(built):
    g, eng = built["g"], make_engine(built["g"])
    st = eng.init_state([(32, 32)], seed=1)
    p = 1 - np.exp(-eng.rate(st, dict(wind_speed=6.0, wind_from=270.0))[2, 32, 32])          # toward the east
    c = g.spread
    z = c["intercept"] + c["fuel_density"] * 0.5 + c["moisture"] * 0.2 + c["wind_toward_target_ms"] * 6.0
    assert p == pytest.approx(1 / (1 + np.exp(-z)), rel=1e-6)
    hits = sum(fire_after(g, 1, seed=s, wind_speed=6.0, wind_from=270.0)[0].fire[32, 33] == BURNING for s in range(600))
    assert hits / 600 == pytest.approx(p, abs=0.07)


def test_planner_forecast_keeps_pace_with_simulated_fires(built):
    g, eng = built["g"], make_engine(built["g"])
    wx = dict(wind_speed=6.5, wind_from=90.0)
    st, _ = fire_after(g, 18, seed=2, **wx)
    ahead = (np.isfinite(a := predict_arrival(eng, st, wx, 60)[0]) & (a > 0)).sum()
    n = []
    for r in range(15):
        p = st.copy()
        p.rng = np.random.default_rng(r)
        for _ in range(6):
            eng.step(p, wx)
        n.append((st.fire == UNBURNED).sum() - (p.fire == UNBURNED).sum())
    assert 0.6 < ahead / np.mean(n) < 1.6


# ---- supplied units ----------------------------------------------------------------------------------------
def test_supplied_units_replace_ours_with_their_own_numbers(built):
    g = built["g"]
    us = roster_for(g, dict(roster=dict(n_engines=2, n_crews=2)))            # a scenario cannot add our units back
    assert [(u.id, u.kind, u.pos, u.p["speed"], u.p["capacity"], u.p["cooldown"]) for u in us] == \
        [("U1", "team", (63, 0), 90.0, 2, 3), ("U2", "team", (0, 63), 50.0, 3, 4)]
    w = World(g, "steady", "optimised", seed=0, steps=40)
    before = {u.id: u.pos for u in w.units}
    w.tick()
    for u in w.units:                                                        # 10 min at 90 / 50 m per minute
        assert np.hypot(u.pos[0] - before[u.id][0], u.pos[1] - before[u.id][1]) * 100 <= 10 * u.p["speed"] + 1e-6


def test_capacity_counts_cells_and_cooldown_is_kept(built):
    w = World(built["g"], "steady", "baseline", seed=0, steps=40)
    u = w.units[0]
    w.state.fire[50, 3:8] = BURNING
    w.state.t_out[50, 3:8] = 1e9
    u.pos = (51, 4)
    done, waits = 0, []
    for _ in range(8):
        u.task = u.task or (dict(type="attack", r=50, c=3 + done) if u.free else None)
        acts = u.act(w)
        w.engine.apply_actions(w.state, acts)
        done += len(acts)
        waits.append(u.cooldown)
    assert waits[:5] == [0, 3, 2, 1, 0] and done == 4 and u.log["cells"] == 4 and u.log["refills"] == 2   # 2 cells, 30 min off, 2 cells
    assert (w.state.fire[50, 3:7] == SUPPRESSED).all()                       # one cell per step
    w.engine.apply_actions(w.state, [dict(type="break", r=40, c=40, amount=1.0)])
    assert w.state.fire[40, 40] == BREAK                                     # also one step per firebreak cell


# ---- two maps ----------------------------------------------------------------------------------------------
def test_map_survives_saving_and_brings_its_own_scenarios(built):
    g = built["g"]
    g2 = load_grid_stack(built["tmp"] / "out" / "grid_stack.npz")
    assert g2.data_hash() == g.data_hash() and g2.units == g.units and g2.spread == g.spread
    assert scenario_names(g2)[0] == "supplied_day" and "real_day" not in scenario_names(g2)
    sc = scenario_for(g2, "supplied_day", "none.json")
    assert len(sc["events"]) == 24 and len(World(g2, "supplied_day", steps=144).weather) == 144
    g2.veg[30:35, 29:34] = SHOLA                                             # forest around the supplied start cell
    assert World(g2, "supplied_day").ignition == (32, 32) == tuple(sc["ignition"])      # not moved to the nearest grass
    assert "supplied_day" not in scenario_names(synthetic_nilgiris())
    with pytest.raises(KeyError):
        scenario_for(synthetic_nilgiris(), "supplied_day")
    assert g2.veg_names[SHOLA] == "forest" and g2.veg_names[GRASS] == "grass"
    m = json.loads((built["tmp"] / "out" / "manifest.json").read_text(encoding="utf-8"))
    assert "ASSUMED" in m["layers"]["units"] and "MISSING" in m["layers"]["roads, water, villages, past ignitions"]


def test_the_nilgiris_risk_model_is_never_used_on_the_organisers_map(built):
    risk, pack = pipeline.risk_map(built["g"])
    assert pack is None and np.array_equal(risk, rule_risk_index(built["g"]))
    assert risk.max() == pytest.approx(1) and risk[built["g"].veg == NONE].max() == 0


def test_organisers_map_is_the_default(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert pipeline.built_maps() == ["synthetic"] and pipeline.current_grid().name.startswith("synthetic")
    for m in ("nilgiris", "organisers"):
        pipeline.grid_path(m).parent.mkdir(parents=True)
        pipeline.grid_path(m).touch()
    assert pipeline.built_maps() == ["organisers", "nilgiris"]


def test_app_switches_maps_without_mixing_them(built, monkeypatch, tmp_path):
    from streamlit.testing.v1 import AppTest
    monkeypatch.chdir(tmp_path)                                              # no real data needed
    pipeline.grid_path("organisers").parent.parent.mkdir(parents=True)
    shutil.copytree(built["tmp"] / "out", pipeline.grid_path("organisers").parent)
    g = synthetic_nilgiris()
    flags = {k: np.zeros((H, W), np.uint8) for k in ("elevation", "moisture")}
    save_map(g, built["weather"], Report(), "none", pipeline.grid_path("synthetic").parent, "reports/synthetic", flags, {})
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=120).run()
    assert not at.exception and at.selectbox(key="map").value == "organisers"
    first = [m.value for m in at.metric]
    assert any(m.label == "Cells treated" for m in at.metric) and not any(m.label == "Water L" for m in at.metric)
    at.selectbox(key="map").set_value("synthetic").run()
    assert not at.exception and any(m.label == "Water L" for m in at.metric)
    assert [m.value for m in at.metric] != first
    at.selectbox(key="map").set_value("organisers").run()
    assert not at.exception and [m.value for m in at.metric] == first
    check_exact_cells_switch(at)


def check_exact_cells_switch(at):
    """The realistic 2D map and its switch to plain squares (called above: the app is already running there)."""
    def baseline_map():
        figs = [json.loads(p.proto.spec) for p in at.get("plotly_chart")]
        return next(f["data"] for f in figs if f["layout"].get("title", {}).get("text", "").startswith("BASELINE (nearest"))
    numbers = [m.value for m in at.metric]
    at.radio(key="sim_view").set_value("2D").run()
    painted = baseline_map()
    assert not at.exception and painted[0]["source"].startswith("data:image/jpeg") and "fire front" not in [t.get("name") for t in painted]
    assert any("illustrative" in c.value and "no photo" in c.value for c in at.caption)
    at.toggle(key="sim_exact").set_value(True).run()
    exact = baseline_map()
    assert not at.exception and not exact[0]["source"].startswith("data:image/jpeg") and "fire front" in [t.get("name") for t in exact]
    assert [m.value for m in at.metric] == numbers                           # the view never changes a number


def test_organisers_files_stay_out_of_git():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    assert {"data/", "reports/", "models/"} <= set(ignored)
