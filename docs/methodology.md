# Fireline: methodology, assumptions and limitations

**Status:** working prototype. Every result is a **SIMULATED result from a simplified model, not an operational forecast.**
Until the organisers' core datasets are loaded, all data is a **SYNTHETIC Nilgiris-style stand-in** (`fireline/datagen.py`).

## Brief → code

| Gap | Brief requirement | Where | Evidence |
|---|---|---|---|
| G1 | Use the core datasets | `data/raw/core/` → `fireline/preprocess.py` | `data/processed/manifest.json` (source hashes) |
| G2 | Missing values, duplicates, inconsistent units, mixed formats, features | `preprocess.py`, `model.py` (features) | `reports/data_quality_report.md` |
| G3 | 64 × 64 grid, 100 m, 10-min steps | `grid.py`, `preprocess.py` | alignment checks in the quality report |
| G4 | Physics-based simulation | `sim.py` | `tests/test_sim.py` (9 behaviour tests) |
| G5 | Multi-agent units | `agents.py` | `tests/test_agents.py` |
| G6 | Resource optimisation | `strategy.py` (`Optimised`) | decisions with reasons in the UI |
| G7 | Baseline vs optimised | `evaluate.py` | `reports/comparison.md`, `reports/ablation.md` |
| G8 | Predictive AI | `model.py` | `reports/model_metrics.md`, Model tab |
| G9 | Interactive visualisation | `app.py` | `streamlit run app.py` |
| G10 | Changing conditions | scripted wind shift / rain, re-plan on event | `wind_shift` and `upslope` (rain) scenarios, test |
| Headline | Fog of war + learning + active sensing | `belief.py` | `reports/fog_of_war.md`, Fog of war tab |
| 12th hour | Wind shift: adapt without restart, original vs adapted | `disrupt.py` | `reports/wind_shift.md`, Wind shift tab, `tests/test_disrupt.py` |

## Grid conventions
64 × 64 cells, 100 m (1 ha each), row 0 = north, col 0 = west. One step = 10 minutes.
`wind_from` = direction the wind blows **from**, clockwise from north; fire is pushed toward `wind_from + 180` (tested both ways).

## Fire spread (`sim.py`)
Rate of spread from cell *i* into neighbour *j* (8 neighbours):

ROS = ROS0(fuel_j) · √density_j · η(m_j / mx_j) · exp(0.12 · V · cos θ) · exp(0.05 · slope°) · noise

- η: Rothermel moisture damping 1 − 2.59r + 5.11r² − 3.52r³, zero at the moisture of extinction.
- Wind term: exponential in wind speed × cosine of the angle between spread direction and wind-to direction (Alexandridis-style).
- Slope term: exponential in the slope angle along the spread direction, clipped to ±30°.
- Noise: seeded log-normal (σ = 0.2 in experiments) for ensembles; σ = 0 for deterministic tests.
- Time-correct: each burning cell accumulates metres of progress toward each neighbour (100 m or 141.4 m). Progress carries over between steps; a step is split into sub-steps so fast fires cross several cells.
- A cell burns for its residence time plus the time its head fire needs to cross it, then burns out.
- Water needed to suppress a burning cell ∝ fuel load × √density.

Assumed fuel table (`grid.FUELS`): grassland is fast and light, shola forest slow and heavy (fire-resistant, high value), plantation in between. **These are assumed values** to be tuned against historical perimeters if the datasets include them.

## Units (`agents.py`)
Engines: fast on roads, slow off-road, blocked above 25° slope, 2,000 L, 400 L per step, 2-step refill at base.
Crews: walk, 8-hour shift then 2-hour rest, cut firebreaks, direct-attack only low-intensity cells.
Paths: terrain-cost Dijkstra. Units never path through burning cells and retreat if fire reaches them. No two units hold the same target. **Roster is assumed** until the dataset provides one.

## Strategies (`strategy.py`)
- **Baseline:** each free unit goes to its nearest burning cell.
- **Optimised:** every 10-min step (tested: re-planning every 30 min burned ~25% more): predict fire arrival times for 3 h with the same physics → shortest-path spread tree → for each cell, the value of everything the fire would reach through it → candidate tasks (attack front cells, firebreaks the crew can finish before the fire arrives with a 20-min safety margin, refills) → Hungarian assignment on protected value ÷ travel time. Each assignment logs its reason.
- Value = vegetation value × (0.5 + risk); risk comes from the ML model (or the rule index until it is trained).
- **Multi-fire triage:** a fire is one 8-connected burnt area (burning + burned + suppressed) that still burns, named A, B, … by start time. Each fire gets its own candidate tasks. After the Hungarian assignment, every fire that threatens at least 5 value within 3 h gets its best-placed unit pinned, and the rest is re-solved. Counting the pieces of one fire as separate fires scattered the units and burned more (tested), so pieces stay one fire.

**Rule risk index (no model yet).** Static: ROS0 × √density × dryness × (1 + slope/30), scaled 0–1. Given the current weather it also changes with the day: × exp(0.12 · wind speed · cos(aspect − wind_from) · slope/30), which is higher on windward slopes where wind blows uphill, then saturated with 1 − exp(−1.5x) and multiplied by a 0.3–1.0 fire-danger factor from temperature, humidity, wind and rain.

## Prediction (`model.py`)
Target: ignition recorded in a cell on a day. Features: terrain, vegetation, moisture, distance to road, daily weather, dryness, days since rain. Time-based split (train early seasons, calibrate the next, test the last). Baselines: prevalence, rule index, logistic regression; main: gradient-boosted trees with isotonic calibration. Reported: ROC-AUC, PR-AUC, Brier, permutation importance. Accuracy is not reported because positives are ~0.03% of cell-days.
On the synthetic stand-in data, logistic regression slightly beats the trees, because the synthetic generator is itself logistic. That proves the pipeline, not the model.

## Fog of war (`belief.py`)
Hidden truth: spread ×1.4 and wind bias +25°. Fireline keeps 30 particles (fire grid + parameter guess), sees only watchtower viewsheds (line of sight over the DEM), 2-cell unit radius and a 3-cell drone footprint, with 90% detection and 2% false alarms. Each step: advance particles, weight by observation likelihood (tempered), resample with parameter jitter when the effective sample size falls below half. The drone flies toward the 7×7 window with the most disagreement, weighted by value, at most 40 cells (4 km) per step. It heads back to base while it still has the charge to get there, and recharges only once it arrives (no teleporting, tested). The planner plans on the most likely particle.
Tested and rejected: nudging every particle toward observed fire every step. It erased the learning signal (estimates collapsed to the prior's lower bound), so it is off.

## Evaluation (`evaluate.py`)
Same grid, ignition, weather, roster and RNG seed for every strategy (run manifest + hash). Metrics: burned ha (including cells burned before suppression), high-risk ha burned, containment time, water, travel km, unit-hours, refills, retreats, compute time. Paired by seed, with win rate and a list of seeds the optimiser loses.

## 12th-hour challenge: the wind shift (`disrupt.py`)
**Disruption** (applied to the running world at one step; nothing in the past is changed): wind_from + 180° and wind speed × 1.8 (max 15 m/s) for every later step; the engine on the most valuable task fails (it stays put, keeps its logged use, never acts or gets a task again); a second fire starts at the highest-risk cell at least 15 cells from fire 1, in continuous fuel, at least 5 cells from the grid edge.

**Adapted response:** the risk map is re-assessed for the new weather (model, or the weather-aware rule index); the arrival map is recomputed and "newly at risk" = predicted arrival ≤ 3 h now but not before; units standing where fire is now predicted within 20 min pull back at normal speed; commander-approval mode switches to automatic; the planner re-plans immediately (timed); FLASH messages and a CAP file go up the chain if comms are attached.

**Identical conditions:** one run goes to the disruption step, then three deep copies get the same world changes (same weather, failed unit, second fire, RNG state). Only the planner differs:
- *adapted*: as above;
- *original*: same planner and unit rules, and it sees the real fire, but it keeps the forecast and risk map from before the disruption, treats the failed unit's target as covered until the next 30-min SITREP, and has no multi-fire triage. Both re-plan every 10 min;
- *baseline*: nearest-fire dispatch.

**Timing:** the default disruption is at hour 2 (`steady`, fire 1 still burning). Scenario `long_burn` (remote north-east fire, 2 engines + 2 crews) keeps fire 1 active at hour 12. Both cases are reported.

**Metrics after the disruption:** additional burned ha (main number), containment time, minutes until the first unit reaches fire B, % of fire-steps with a unit within 300 m, water / km / unit-hours, forced retreats, unit-minutes inside the true 20-min danger zone, re-plan ms, manual actions. An ablation switches single parts of the adaptation back on.

**Result (synthetic grid, 10 seeds, SIMULATED):** at hour 12 (`long_burn`), adapted burns 26% less than original (544 vs 734 ha) and wins 9/10 seeds. It contains both fires in 9/10 seeds (original 2/10), uses 35% less water, and spends 36% fewer unit-minutes in the danger zone. At hour 2 (`steady`) it is a tie (205 vs 202 ha, +2%, spread ±80 ha, wins 4/10). With a small fire under direct attack the new forecast barely matters, and triage costs a little. The ablation shows the new forecast is the main gain, and triage helps only when the fires are large.

## Limitations
- Simplified cellular model; no spotting, crowning, smoke, or fuel-moisture diurnal cycle.
- Fuel and unit parameters are assumed until real data replaces them.
- "Protects up to X" is an upper bound: fire can route around a single firebreak cell.
- Synthetic data proves the pipeline, not real-world skill.
- Fog-of-war results: the active drone learns the hidden parameters faster in the first hour; its effect on final burned area versus a patrol drone is mixed across seeds.
- Wind shift: the original planner's "wrong" forecast sometimes pays off by attacking the real head of the fire, which is unsafe. The simulation has no cost for that beyond a forced retreat, so we report danger exposure next to burned area.
- Multi-fire triage pins one unit per dangerous fire; on the hour-2 case this costs a few ha on average.
