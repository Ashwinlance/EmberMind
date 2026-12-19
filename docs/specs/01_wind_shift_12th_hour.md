# Spec 1: 12th-hour challenge "THE WIND SHIFT"

Goal: at hour 12 of a **running** simulation, inject a wind reversal + stronger wind, fail one unit and
start a second fire; Fireline adapts autonomously and proves it beats the original strategy under
identical disruption conditions. Brief: `docs/BRIEF.md`.

## New module `fireline/disrupt.py`
```python
@dataclass
class Disruption:
    at_step: int = 72                 # hour 12 (adjustable in UI)
    reverse_wind: bool = True         # wind_from += 180
    speed_factor: float = 1.8         # new speed = old * factor (cap 15 m/s)
    fail_unit: str | None = "auto"    # "auto" = the engine doing the most valuable task; or a unit id; None = no failure
    second_ignition: tuple | str | None = "auto"   # "auto" = highest-risk burnable cell >= 15 cells from any burning cell
    seed: int = 0

def apply(world, d: Disruption) -> dict   # mutate the LIVE world; returns an event record
def fork(world) -> World                  # deep copy of world (state, units, strategy, weather, logs)
def run_comparison(grid, scenario, seed, d, steps=144, risk=None) -> dict
def compare_wind_shift(grid, seeds=5, scenarios=("steady", "wind_shift"), risk=None,
                       out="reports/wind_shift.md") -> DataFrame
```

### `apply(world, d)` must
1. **Weather:** rewrite `world.weather[k]` for every `k >= world.state.step`: `wind_from = (old + 180) % 360`
   if reverse, `wind_speed = min(15, old * speed_factor)`. Never touch past steps.
2. **Unit failure:** set `unit.failed = True`, `unit.task = None`, `unit.path = []`. It stays where it is.
   Keep its partial firebreak work and its logged consumption. Never reassigned (see Agents changes).
3. **Secondary ignition:** `world.engine.ignite(state, [r], [c], state.t_min, ros)` at the chosen cell.
4. **Predictive reassessment:** recompute `world.risk` with the new weather. If `models/ignition_model.pkl`
   exists use `model.ignition_prob_map` with `wind_max` = new speed, else `grid.rule_risk_index`.
   Recompute the arrival map (`strategy.predict_arrival`) and store
   `world.newly_at_risk = (arrival_after <= 180) & ~(arrival_before <= 180)` ("safe regions now vulnerable").
5. **Proactive safety:** any unit standing in a cell with predicted arrival < `safety_min` moves out first
   (log `retreats`, audit actor "system").
6. **Autonomy:** if strategy is `Robust(commander="manual")`, switch to `"auto"` from this step (log it).
7. **Force an immediate re-plan** (`strategy.last_weather = None`; Robust: also `_cache_step = -99`).
8. Log to `world.audit` (actor "system", decision "DISRUPTION: …") and, if `world.comms`, FLASH messages
   (wind reversal, unit failure, new ignition) Commander → Higher Authority + CAP files.
9. Return `dict(step, wind_before, wind_after, failed_unit, ignition, newly_at_risk_ha, replan_ms)`.

### Original vs adapted (identical conditions)
`run_comparison`: run world with `Optimised` to `d.at_step` → `fork` twice:
- **original:** strategy wrapped by `StaleStrategy`: keeps planning with the **pre-disruption weather**
  (stale forecast), only learns of the new fire through its normal look-ahead of *known* fire (pass the
  pre-disruption burning mask), and does not react to the failed unit until a unit becomes free.
  (Still obeys every unit constraint; it is the same planner without adaptation.)
- **adapted:** `apply()` + normal Optimised/Robust (adapts).
- Also report the **baseline** (nearest fire) after the same disruption.
Both forks get the same `apply()` physics (same wind, same failure, same ignition, same RNG state).

Metrics after the disruption (`steps` from `at_step` to end):
| Brief parameter | Metric |
|---|---|
| Adaptability | spread direction change verified; re-plan within 1 step |
| Replanning efficiency | `replan_ms` (wall time of first plan after disruption) + steps until all live units have a task |
| Containment effectiveness | **additional burned ha after disruption** (main number) |
| Resource efficiency | active unit-hours share, water L, km after disruption |
| Coordination | number of fronts (`scipy.ndimage.label` on burning, 8-connectivity); minutes until first unit at the second fire; units per front over time |
| System resilience | continuity checks pass (below) |
| Autonomous intelligence | manual actions after disruption = 0 |

### Multi-fire management (in `Optimised.plan`)
Label fronts each plan; for every front with protected value above a threshold, guarantee at least one
candidate task gets a coverage bonus so the Hungarian solver does not leave a dangerous front empty.
Add the triage reason to the decision text ("front B: 12 ha/h, 40 value at risk → 2 units").

## Agents / loop changes
- `Unit.failed` (default False). If failed: `act()` returns `[]`, no movement, excluded from every
  strategy's unit list, comms marks "UNIT DOWN".
- **Fix teleport:** `FogWorld` drone must move at most `UNIT_TYPES["drone"]` speed per step
  (60 km/h → max 100 cells / 10 min; use 40 cells as in comms relay). Add the same check to tests.
- `World.events` list for the timeline (disruption step, ignition cell).

## UI (Simulation/Command tab)
Button **"⚡ Trigger 12th-hour disruption"** with options: time (default now / hour 12), reverse wind,
speed factor, failed unit (auto/pick), second ignition (auto / row-col). Then show:
wind arrow flips · new ignition marker · failed unit grey ✕ · "newly at risk" overlay · fronts labelled
A/B · side-by-side **Original vs Adapted** from the fork with burned-area curves after the disruption and
a metrics table matching the brief's evaluation parameters.

## Tests (`tests/test_disrupt.py`)
1. Simulation not restarted: `state.step` continues, `t_ignite` of old cells unchanged.
2. Burned cells never decrease across the disruption.
3. Consumption preserved: sum of unit logs at the disruption step is ≤ the value after.
4. Failed unit never moves or gets a task afterwards; roster size unchanged (no new units).
5. No teleport: every unit moves ≤ its max cells per step, every step (including drone).
6. Wind reversal: fire spread direction changes (downwind side grows) after the shift.
7. Re-plan happens at the disruption step (`replans` increases).
8. Second fire gets a unit within N steps in the adapted run.
9. Adapted ≤ original additional burned area on a fixed seed (and report losses over seeds).

## Report `reports/wind_shift.md`
Seeds × scenarios: additional burned ha (original vs adapted vs baseline, paired), win rate, losing
seeds, replan ms, time to second fire, newly-at-risk ha. Label SIMULATED.

## As built (20 Dec 2026): differences from this spec, agreed with Lance
- **Timing, both:** `Disruption.at_step` defaults to **12 (hour 2)** while fire 1 is still burning (with the
  optimised planner every scenario's fire was out by hour 4–9.5, so hour 12 hit a dead fire). New scenario
  **`long_burn`** (remote NE fire, 2 engines + 2 crews) keeps fire 1 active at **hour 12** (6/6 seeds,
  tested on 3). The report covers both cases. UI: Wind shift tab (any step) + "⚡ Disrupt now" in Command.
- **Fair original strategy:** it **sees the real fire** (including fire B). It keeps the pre-disruption
  forecast and risk map, treats the failed unit's target as covered until the next 30-min SITREP, and has
  no multi-fire triage (`disrupt.StaleStrategy`). All three forks get identical `apply()` world changes.
- **Multi-fire triage:** a "fire" is one connected **burnt** area that still burns (pieces of fire 1 split by
  suppression stay one fire; counting pieces as fires scattered the units and burned more). Every fire
  threatening ≥ 5 value in 3 h gets its best-placed unit pinned, the rest is re-solved
  (`strategy.assign_covering_fronts`).
- **Predictive reassessment without a model:** `rule_risk_index(grid, weather)` is weather-aware (windward
  slopes × fire-danger factor), so the risk map changes with the wind shift.
- **Proactive safety** uses a `retreat` task at normal speed (no teleport).
- **Drone:** fixed both jumps (to its target and back to base); ≤ 40 cells/step, returns while it still
  has the charge to get home.
- **Extra metrics:** forced retreats and unit-minutes inside the true 20-min danger zone (the original
  planner sometimes "wins" by sending units where the reversed fire is about to arrive), plus an ablation
  table (which part of the adaptation matters).
