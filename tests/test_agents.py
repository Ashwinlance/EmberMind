import numpy as np

from fireline.belief import FogWorld
from fireline.grid import synthetic_nilgiris
from fireline.sim import BURNING
from fireline.world import World

G = synthetic_nilgiris()


def run_checked(strategy, scenario="strong", seed=0, steps=48):
    w = World(G, scenario, strategy, seed=seed, steps=steps)
    caps = {u.id: u.p["capacity"] for u in w.units}
    while not w.done():
        busy_before = {u.id: (u.cooldown > 0) for u in w.units}
        tasks_before = {u.id: u.task for u in w.units}
        w.tick()
        for u in w.units:
            assert u.load >= 0, "capacity never negative"
            assert u.load <= caps[u.id]
            assert w.state.fire[u.pos] != BURNING or u.log["retreats"] > 0, "never stays in a burning cell"
            if busy_before[u.id] and u.cooldown > 0:
                assert u.task is None, "cooling-down units get no task"
        targets = [(u.task["type"], u.task.get("r"), u.task.get("c")) for u in w.units
                   if u.task and u.task["type"] in ("attack", "break")]
        if strategy == "optimised":
            # no double booking among units assigned in the same plan
            assert len(targets) == len(set(targets))
    return w


def test_units_respect_constraints_baseline():
    run_checked("baseline")


def test_units_respect_constraints_optimised():
    w = run_checked("optimised")
    assert any(u.log["refills"] > 0 for u in w.units if u.kind == "engine"), "engines refill"
    assert all(u.log["dist_m"] > 0 for u in w.units), "units move"


def test_speed_limit():
    w = World(G, "steady", "optimised", seed=0, steps=12)
    prev = {u.id: u.pos for u in w.units}
    while not w.done():
        w.tick()
        for u in w.units:
            d = np.hypot(u.pos[0] - prev[u.id][0], u.pos[1] - prev[u.id][1])
            max_cells = u.p["road_kmh"] * 1000 / 6 / 100 + 2      # km/h -> cells per 10 min (+ carry/retreat)
            assert d <= max_cells
            prev[u.id] = u.pos


def test_optimised_beats_baseline_on_sample():
    b = World(G, "steady", "baseline", seed=1).run().metrics()["burned_ha"]
    o = World(G, "steady", "optimised", seed=1).run().metrics()["burned_ha"]
    assert o <= b


def test_wind_shift_triggers_replan():
    w = World(G, "wind_shift", "optimised", seed=0, steps=20)
    n_before = None
    while not w.done():
        if w.state.step == 12:
            n_before = w.strategy.replans
        w.tick()
        if w.state.step == 13:
            assert w.strategy.replans > n_before, "re-plan within one step of the wind shift"


def test_replay_identical():
    a = World(G, "wind_shift", "optimised", seed=4).run()
    b = World(G, "wind_shift", "optimised", seed=4).run()
    assert a.manifest()["run_id"] == b.manifest()["run_id"]
    assert (a.state.fire == b.state.fire).all()


def test_particle_filter_learns():
    w = FogWorld(G, "steady", "fog_active", seed=0, steps=36).run()
    est = w.estimate()
    assert abs(est["ros_mult"] - w.hidden["ros_mult"]) < 0.3


def test_commander_approval_flow():
    from fireline.strategy import Robust
    w = World(G, "steady", Robust(commander="manual"), seed=0, steps=12)
    while not w.done() and not w.pending:
        w.tick()
    assert w.pending, "manual mode holds some firebreaks for the commander"
    key, p = next(iter(w.pending.items()))
    unit = next(u for u in w.units if u.id == p["unit"])
    assert w.decide(key, True)
    assert unit.task is None or unit.task.get("route") == "APPROVED" or not unit.free
    assert any(a["actor"] == "commander" and a["decision"] == "approved" for a in w.audit)
    w.run()
    assert all(set(a) >= {"step", "actor", "unit", "decision"} for a in w.audit)
