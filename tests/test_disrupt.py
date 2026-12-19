"""12th-hour challenge "THE WIND SHIFT": no restart, constraints kept, original vs adapted."""
import math

import numpy as np
import pytest

from fireline.agents import UNIT_TYPES
from fireline.belief import DRONE_CELLS, FogWorld
from fireline.disrupt import Disruption, StaleStrategy, apply, fork, run_comparison
from fireline.grid import DT_MIN, rule_risk_index, synthetic_nilgiris
from fireline.sim import BURNED, BURNING, SUPPRESSED
from fireline.strategy import assign_covering_fronts
from fireline.world import World

G = synthetic_nilgiris()


def burnt(st):
    return np.isin(st.fire, (BURNING, BURNED, SUPPRESSED))


def max_cells(u):
    """Largest legal move in one step: road speed for 10 min plus at most 10 min carried over, plus one
    cell of emergency retreat. The drone flies at most DRONE_CELLS."""
    if u.kind == "drone":
        return DRONE_CELLS
    return UNIT_TYPES[u.kind]["road_kmh"] * (2 * DT_MIN) / 60 * 10 + 1.5


@pytest.fixture(scope="module")
def live():
    """A running world disrupted at hour 2 (adapted response), then stepped to the end."""
    w = World(G, "steady", "optimised", seed=0, steps=144)
    while w.state.step < 12:
        w.tick()
    before = dict(step=w.state.step, t_ignite=w.state.t_ignite.copy(), burnt=burnt(w.state),
                  logs={u.id: dict(u.log) for u in w.units}, ids=[u.id for u in w.units],
                  replans=w.strategy.replans)
    ev = apply(w, Disruption(at_step=12))
    replans_after = w.strategy.replans
    failed = next(u for u in w.units if u.id == ev["failed_unit"])
    failed_pos = failed.pos
    trace = []
    while not w.done():
        pos = {u.id: u.pos for u in w.units}
        was = burnt(w.state)
        w.tick()
        trace.append(dict(moved={u.id: math.dist(pos[u.id], u.pos) for u in w.units},
                          lost=int((was & ~burnt(w.state)).sum()), failed=(failed.pos, failed.task)))
    return dict(w=w, ev=ev, before=before, replans_after=replans_after, trace=trace, failed_pos=failed_pos)


@pytest.fixture(scope="module")
def comparison():
    return run_comparison(G, "steady", 0, Disruption(at_step=12))


def test_simulation_not_restarted(live):
    w, b = live["w"], live["before"]
    assert live["ev"]["step"] == b["step"] == 12
    assert w.state.step > b["step"]
    old = b["burnt"]
    assert np.array_equal(w.state.t_ignite[old], b["t_ignite"][old]), "past ignition times untouched"


def test_burned_cells_never_decrease(live):
    assert (live["before"]["burnt"] <= burnt(live["w"].state)).all()
    assert all(t["lost"] == 0 for t in live["trace"])


def test_consumption_preserved(live):
    for u in live["w"].units:
        for k, v in live["before"]["logs"][u.id].items():
            assert u.log[k] >= v, f"{u.id} {k} went down"


def test_failed_unit_never_reused_and_no_new_units(live):
    assert live["ev"]["failed_unit"] is not None
    assert all(t["failed"] == (live["failed_pos"], None) for t in live["trace"])
    assert [u.id for u in live["w"].units] == live["before"]["ids"]


def test_units_never_teleport(live):
    units = {u.id: u for u in live["w"].units}
    for t in live["trace"]:
        for uid, dist in t["moved"].items():
            assert dist <= max_cells(units[uid]), f"{uid} moved {dist:.1f} cells in one step"


def test_drone_never_teleports_including_return_to_base():
    w = FogWorld(G, "strong", "fog_active", seed=0, steps=40, n_particles=8)
    landed = 0
    while not w.done():
        p = w.drone.pos
        cool = w.drone.cooldown
        w.tick()
        assert math.dist(p, w.drone.pos) <= DRONE_CELLS, f"drone jumped {math.dist(p, w.drone.pos):.1f} cells"
        if w.drone.cooldown > 0 and cool == 0:
            landed += 1
            assert w.drone.pos == tuple(G.base), "recharging starts only at the base"
    assert landed >= 1, "the run should include at least one return to base"


def test_wind_reversal_turns_the_spread():
    w = World(G, "steady", "no_intervention", seed=0, steps=40, noise_sigma=0.0)
    while w.state.step < 6:
        w.tick()
    start = burnt(w.state)
    keep, rev = fork(w), fork(w)
    apply(rev, Disruption(at_step=6, speed_factor=1.0, fail_unit=None, second_ignition=None), adapt=False)
    for x in (keep, rev):
        for _ in range(8):
            x.tick()
    col = {}
    for name, x in (("keep", keep), ("rev", rev)):
        new = np.argwhere(burnt(x.state) & ~start)
        assert len(new), name
        col[name] = new[:, 1].mean()
    # wind from 260 pushes fire east (higher columns); reversed (from 80) pushes it west
    assert col["rev"] < col["keep"] - 1


def test_replan_happens_at_the_disruption_step(live):
    assert live["replans_after"] > live["before"]["replans"]
    assert live["ev"]["replan_ms"] is not None and live["ev"]["replan_ms"] < 2000


def test_second_fire_gets_a_unit(comparison):
    m = comparison["runs"]["adapted"]["metrics"]
    assert m["first_unit_at_fire_b_min"] <= 180


def test_adapted_beats_original_on_a_fixed_seed(comparison):
    # one fixed seed; reports/wind_shift.md lists the seeds where adapted loses
    a = comparison["runs"]["adapted"]["metrics"]["additional_burned_ha"]
    o = comparison["runs"]["original"]["metrics"]["additional_burned_ha"]
    assert a <= o


def test_original_keeps_the_old_forecast_and_identical_conditions(comparison):
    o, a = comparison["runs"]["original"], comparison["runs"]["adapted"]
    assert isinstance(o["world"].strategy, StaleStrategy)
    assert o["world"].strategy.last_weather["wind_from"] == 260.0
    assert o["event"]["wind_after"] == a["event"]["wind_after"] == (9.0, 80)
    assert o["event"]["ignition"] == a["event"]["ignition"]
    assert o["event"]["failed_unit"] == a["event"]["failed_unit"]


def test_long_burn_fire_is_still_active_at_hour_12():
    for seed in range(3):
        w = World(G, "long_burn", "optimised", seed=seed, steps=144)
        while w.state.step < 72:
            w.tick()
        assert w.engine.active_front(w.state).any(), f"seed {seed}: fire out before hour 12"


def test_fallback_risk_reacts_to_weather():
    static = rule_risk_index(G)
    assert static.min() >= 0 and static.max() <= 1
    west = rule_risk_index(G, dict(wind_from=260.0, wind_speed=5.0, temp_c=24, rh_pct=35))
    east = rule_risk_index(G, dict(wind_from=80.0, wind_speed=5.0, temp_c=24, rh_pct=35))
    strong = rule_risk_index(G, dict(wind_from=80.0, wind_speed=9.0, temp_c=24, rh_pct=35))
    b = G.burnable
    assert np.corrcoef(west[b], east[b])[0, 1] < 0.99, "wind reversal changes the vulnerable regions"
    assert strong[b].mean() > east[b].mean(), "stronger wind raises the risk"


def test_every_dangerous_fire_gets_a_unit():
    # two units; fire 1's tasks score much higher, so plain Hungarian would send both units to fire 1
    S = np.array([[10.0, 9.0, 1.0],
                  [9.0, 10.0, 0.5]])
    tasks = [dict(front=1), dict(front=1), dict(front=2)]
    fronts = [dict(label=1, value_at_risk=50.0), dict(label=2, value_at_risk=20.0)]
    ri, ci, pinned = assign_covering_fronts(S, tasks, fronts)
    assert {tasks[j]["front"] for j in ci} == {1, 2}
    assert len(pinned) == 1
