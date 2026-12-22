"""Re-pick scenario ignitions for the REAL grid, so each fire is still burning when the disruption hits.

The built-in scenario cells were chosen on the synthetic map. On a real map they may land in a town,
or the fire may burn out before the 12th-hour disruption. Offline; run after run_all.py has built
data/processed/nilgiris/grid_stack.npz:
    python scripts/tune_scenarios.py
Checks with the optimised planner on seeds 0-5 (a fire "burns" = at least 3 burning cells):
    steady (also strong, wind_shift)  still burning at step 12  (hour 2: default disruption)
    long_burn                         still burning at step 72  (hour 12)
The built-in values are kept when they already pass. Writes configs/real_scenarios.json, which
world.scenario_for() applies to this exact grid only (data hash). The synthetic grid is never changed.
"""
import json
import math
import os
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import numpy as np  # noqa: E402
from scipy.ndimage import uniform_filter  # noqa: E402

from fireline.grid import GRASS  # noqa: E402
from fireline.pipeline import current_grid, current_risk  # noqa: E402
from fireline.sim import BURNING  # noqa: E402
from fireline.world import REAL_SCENARIOS, SCENARIOS, World, nearest_burnable  # noqa: E402

SEEDS = range(6)
MIN_BURNING = 3


def burning_seeds(grid, sc, step, risk):
    """Seeds (of 6) in which the fire still burns at `step`. Stops at the first seed that fails."""
    k = 0
    for s in SEEDS:
        w = World(grid, sc, "optimised", seed=s, steps=step, risk=risk)
        while not w.done():
            w.tick()
        if (w.state.fire == BURNING).sum() < MIN_BURNING:
            break
        k += 1
    return k


def wind_away_from_base(grid, rc):
    """wind_from that pushes the fire away from the base (fire moves to wind_from + 180)."""
    dr, dc = grid.base[0] - rc[0], grid.base[1] - rc[1]          # vector fire -> base
    return round(math.degrees(math.atan2(dc, -dr)) % 360)


def candidates(grid, near=None, far_from=None, min_dist=0, n=25):
    """Burnable cells in big continuous fuel, away from the edges, on a 3-cell lattice."""
    rr, cc = np.mgrid[0:64, 0:64]
    b = grid.burnable.astype(float)
    ok = grid.burnable & (uniform_filter(b, 7, mode="constant") >= 0.7)
    ok &= (rr >= 6) & (rr < 58) & (cc >= 6) & (cc < 58) & (rr % 3 == 0) & (cc % 3 == 0)
    if far_from is not None:
        ok &= np.hypot(rr - far_from[0], cc - far_from[1]) >= min_dist
    cells = [tuple(int(x) for x in rc) for rc in np.argwhere(ok)]
    if near is not None:                                          # closest to the original placement first
        cells.sort(key=lambda rc: (rc[0] - near[0]) ** 2 + (rc[1] - near[1]) ** 2)
    else:                                                         # most surrounding fuel (grass spreads fastest)
        score = uniform_filter(b, 15, mode="constant") + 0.3 * (grid.veg == GRASS)
        cells.sort(key=lambda rc: -score[rc])
    return cells[:n]


def tune(grid, risk, name, step, tries):
    base_sc = dict(SCENARIOS[name])
    snapped = nearest_burnable(grid, base_sc["ignition"])
    k = burning_seeds(grid, dict(base_sc, ignition=snapped), step, risk)
    print(f"{name}: built-in (snapped to {snapped}) burning at step {step} in {k}/6 seeds")
    if k == len(SEEDS):
        return dict(ignition=list(snapped)), k
    best = (k, dict(ignition=list(snapped)))
    for over in tries:
        k = burning_seeds(grid, dict(base_sc, **over), step, risk)
        print(f"   try {over}: {k}/6")
        if k > best[0]:
            best = (k, dict(over, ignition=list(over["ignition"])))
        if k == len(SEEDS):
            break
    return best[1], best[0]


def main():
    grid = current_grid("nilgiris")
    if grid.name.startswith("synthetic"):
        sys.exit("Only the synthetic grid is loaded (run: python run_all.py --map nilgiris --build): nothing to tune.")
    risk, _ = current_risk(grid)
    out = dict(grid=grid.name, grid_hash=grid.data_hash(), tuned=date.today().isoformat(), scenarios={}, checks={})

    # hour-2 cases: keep the built-in wind, move the ignition (nearest to the original cell first)
    ign0 = SCENARIOS["steady"]["ignition"]
    tries = [dict(ignition=rc) for rc in candidates(grid, near=ign0)]
    tries += [dict(ignition=rc, wind_from=wind_away_from_base(grid, rc)) for rc in candidates(grid)]
    over, k = tune(grid, risk, "steady", 12, tries)
    out["checks"]["steady"] = f"{k}/6 seeds burning at step 12"
    for name in ("steady", "strong", "wind_shift"):               # these share one ignition cell
        out["scenarios"][name] = dict(over)

    # hour-12 case: remote fire, wind pushing it away from the base, limited units
    tries = []
    for rc in candidates(grid, far_from=grid.base, min_dist=20):
        for ws, ro in ((5.0, dict(n_engines=2, n_crews=2)), (6.0, dict(n_engines=2, n_crews=2)),
                       (6.0, dict(n_engines=2, n_crews=1))):
            tries.append(dict(ignition=rc, wind_from=float(wind_away_from_base(grid, rc)), wind_speed=ws, roster=ro))
    over, k = tune(grid, risk, "long_burn", 72, tries[:45])
    out["scenarios"]["long_burn"] = over
    out["checks"]["long_burn"] = f"{k}/6 seeds burning at step 72"

    Path(REAL_SCENARIOS).parent.mkdir(exist_ok=True)
    Path(REAL_SCENARIOS).write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"saved {REAL_SCENARIOS}: " + json.dumps(out["checks"]))
    if any(not v.startswith("6/6") for v in out["checks"].values()):
        print("WARNING: not every case keeps fire 1 burning in all 6 seeds; the report shows the real count.")


if __name__ == "__main__":
    main()
