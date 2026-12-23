"""Units only leave after the fire was seen and they were called out; the reports show every delay, wins and losses."""
import numpy as np

from fireline.belief import FogWorld
from fireline.evaluate import compare, delay_sweep, distinct_scenarios, grid_delay, run_many, run_one
from fireline.grid import synthetic_nilgiris
from fireline.organisers import DISPATCH_STEP, scenarios
from fireline.world import SCENARIOS, World

GRID = synthetic_nilgiris()
LATE = dict(SCENARIOS["steady"], dispatch_step=6)


def test_nobody_moves_or_acts_before_the_call():
    for strategy in ("baseline", "optimised"):
        w = World(GRID, LATE, strategy, seed=0, steps=12)
        start = [u.pos for u in w.units]
        for _ in range(6):
            assert w.waiting
            w.tick()
        assert [u.pos for u in w.units] == start and not w.decisions and w.metrics()["water_l"] == 0 and w.metrics()["travel_km"] == 0
        w.tick()
        assert not w.waiting and any(u.pos != p for u, p in zip(w.units, start)) and (w.decisions or strategy == "baseline")      # the baseline logs no reasons


def test_until_the_call_the_fire_is_the_same_as_without_units():
    a, b = World(GRID, LATE, "optimised", seed=3), World(GRID, "steady", "no_intervention", seed=3)
    for _ in range(6):
        a.tick(); b.tick()
    assert np.array_equal(a.state.fire, b.state.fire)


def test_without_a_delay_nothing_changes():
    a, b = (World(GRID, sc, "optimised", seed=1, steps=24) for sc in ("steady", dict(SCENARIOS["steady"], dispatch_step=0)))
    b.sc_name = "steady"
    assert np.array_equal(a.run().state.fire, b.run().state.fire) and a.manifest() == b.manifest()
    late = World(GRID, LATE, "optimised", seed=1, steps=24)
    late.sc_name = "steady"
    assert late.manifest()["run_id"] != a.manifest()["run_id"]            # a different delay is a different run


def test_drone_and_units_wait_in_the_fog_too():
    w = FogWorld(GRID, LATE, "fog_active", seed=0, steps=12, n_particles=6)
    start = [u.pos for u in w.units]
    for _ in range(6):
        w.tick()
    assert [u.pos for u in w.units] == start and w.drone.pos == tuple(GRID.base) and w.drone.log["dist_m"] == 0
    w.tick()
    assert w.drone.log["dist_m"] > 0


def test_every_supplied_scenario_has_the_same_assumed_delay():
    import pandas as pd
    hours = pd.DataFrame(dict(wind_speed=[4.0, 6.0] * 72, wind_from=[70.0, 80.0] * 72, temp_c=25.0, rh_pct=40.0))
    sc = scenarios(GRID, hours, [32, 32])
    assert {v["dispatch_step"] for v in sc.values()} == {DISPATCH_STEP} == {6} and len(sc) == 6


def test_sweep_and_parallel_runs(tmp_path):
    g = synthetic_nilgiris()
    g.scenarios = dict(steady=LATE)
    assert grid_delay(g) == 60 and grid_delay(GRID) == 0
    df = delay_sweep(g, seeds=2, delays=(0, 60), out_dir=tmp_path)
    md = (tmp_path / "delay.md").read_text(encoding="utf-8")
    assert len(df) == 12 and "nearest_front" in md and "worse" in md and "ASSUMED" in md and "SIMULATED" in md
    text = compare(g, seeds=2, out_dir=tmp_path) is not None and (tmp_path / "comparison.md").read_text(encoding="utf-8")
    assert "Units leave 60 min" in text and "not contained" in text and "median" in text
    jobs = [(g, "steady", "baseline", s, None, 12) for s in range(2)]
    drop = lambda rows: [{k: v for k, v in r.items() if k != "runtime_s"} for r in rows]
    assert str(drop(run_many(run_one, jobs, workers=2))) == str(drop(run_many(run_one, jobs)))      # text, because nan != nan


def test_nearest_front_is_coordinated_and_only_attacks_the_front():
    w = World(GRID, "steady", "nearest_front", seed=0, steps=24)
    for _ in range(24):
        front = w.engine.active_front(w.state).copy()
        w.strategy.plan(w)
        cells = [(u.task["r"], u.task["c"]) for u in w.units if u.task and u.task["type"] == "attack"]
        assert len(cells) == len(set(cells)) and all(front[c] for c in cells)      # one unit per cell, never a cell that cannot spread
        w.tick()


def test_a_repeated_scenario_is_counted_once():
    g = synthetic_nilgiris()
    g.scenarios = dict(steady=LATE, long_burn=dict(LATE), strong=dict(LATE, wind_speed=9.0))
    g.units = [dict(id="U1", speed=80.0, capacity=8, cooldown=2, pos=[0, 0])]
    assert distinct_scenarios(g) == ["steady", "strong"]
