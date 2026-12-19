import time

import numpy as np

from fireline.grid import GRASS, GridStack, H, W, slope_aspect, synthetic_nilgiris
from fireline.sim import BURNING, BURNED, NONBURN, UNBURNED, Engine


def flat_grid(moist=7.0, density=0.8, elev=None):
    e = np.full((H, W), 2000.0) if elev is None else elev
    s, a = slope_aspect(e)
    return GridStack(e, s, a, np.full((H, W), GRASS, np.int8), np.full((H, W), density),
                     np.full((H, W), moist), np.zeros((H, W), bool), np.zeros((H, W), bool), (0, 0))


def burned(st):
    return int(((st.fire == BURNING) | (st.fire == BURNED)).sum())


def run(grid, weather, steps=12, ign=((32, 32),), seed=0, sigma=0.0):
    eng = Engine(grid, noise_sigma=sigma)
    st = eng.init_state(list(ign), seed=seed)
    for _ in range(steps):
        eng.step(st, weather)
    return eng, st


def extent(st, axis_slice):
    b = (st.fire == BURNING) | (st.fire == BURNED)
    return b[axis_slice].sum()


def test_wind_from_west_pushes_fire_east():
    _, st = run(flat_grid(), dict(wind_speed=8, wind_from=270))
    east = extent(st, (slice(None), slice(33, W)))
    west = extent(st, (slice(None), slice(0, 32)))
    assert east > 2 * west


def test_wind_from_north_pushes_fire_south():
    _, st = run(flat_grid(), dict(wind_speed=8, wind_from=0))
    south = extent(st, (slice(33, H), slice(None)))
    north = extent(st, (slice(0, 32), slice(None)))
    assert south > 2 * north


def test_uphill_faster_than_downhill():
    rr, _ = np.mgrid[0:H, 0:W]
    elev = 2000.0 + (H - rr) * 20.0          # rises toward the north (row 0)
    _, st = run(flat_grid(elev=elev), dict(wind_speed=0, wind_from=0))
    north = extent(st, (slice(0, 32), slice(None)))
    south = extent(st, (slice(33, H), slice(None)))
    assert north > south


def test_wet_slower_than_dry():
    _, dry = run(flat_grid(moist=5), dict(wind_speed=3, wind_from=270))
    _, wet = run(flat_grid(moist=12), dict(wind_speed=3, wind_from=270))
    assert burned(dry) > burned(wet)


def test_no_spread_at_extinction_or_zero_fuel():
    _, st = run(flat_grid(moist=20), dict(wind_speed=8, wind_from=270))
    assert burned(st) == 1
    g = flat_grid()
    g.density[:] = 0.0
    g.density[32, 32] = 0.8
    _, st = run(g, dict(wind_speed=8, wind_from=270))
    assert burned(st) == 1


def test_never_enters_non_burnable():
    g = flat_grid()
    g.water[:, 40] = True
    _, st = run(g, dict(wind_speed=10, wind_from=270), steps=40)
    assert (st.fire[:, 40] == NONBURN).all()
    assert extent(st, (slice(None), slice(41, W))) == 0


def test_same_seed_same_result_and_cells_conserved():
    g = synthetic_nilgiris()
    _, a = run(g, dict(wind_speed=6, wind_from=250), steps=30, ign=((30, 20),), seed=3, sigma=0.3)
    _, b = run(g, dict(wind_speed=6, wind_from=250), steps=30, ign=((30, 20),), seed=3, sigma=0.3)
    assert (a.fire == b.fire).all()
    counts = np.bincount(a.fire.ravel(), minlength=6)
    assert counts.sum() == H * W


def test_slow_fire_still_advances_across_steps():
    # ~2 m/min fire needs several steps per cell; progress must carry over
    _, st = run(flat_grid(moist=11, density=0.3), dict(wind_speed=0, wind_from=0), steps=30)
    assert burned(st) > 1


def test_24h_run_under_one_second():
    g = synthetic_nilgiris()
    t = time.perf_counter()
    run(g, dict(wind_speed=6, wind_from=250), steps=144, ign=((30, 20),))
    assert time.perf_counter() - t < 1.0
