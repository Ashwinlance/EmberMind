# Fireline: methodology, assumptions and limitations

**Status:** working prototype. Every result is a **SIMULATED result from a simplified model, not an operational forecast.**
There are two maps. The **organisers' core data** is the default (section "The organisers' map" below). The **second map**,
which every result number in this file comes from until the experiments are rerun, is built from **open data** for box A, Pykara–Pine
Forest–Kadasholai (centre 11.455 N, 76.655 E): Copernicus DEM, ESA WorldCover, OpenStreetMap, Open-Meteo weather
and NASA FIRMS fire detections (all REAL); fuel moisture, fuel and unit parameters are ASSUMED. The box was picked
from the FIRMS history (237 fire cell-days, 95% burnable). The tests still use the synthetic stand-in
(`fireline/datagen.py`, `grid.synthetic_nilgiris`); its reports are kept in `reports/synthetic/` for comparison.

## Brief → code

| Gap | Brief requirement | Where | Evidence |
|---|---|---|---|
| G1 | Use the core datasets | `data/raw/organisers/core_reference/` → `fireline/organisers.py` | `data/processed/organisers/manifest.json` (source hashes), `tests/test_organisers.py` |
| G2 | Missing values, duplicates, inconsistent units, mixed formats, features | `organisers.py`, `preprocess.py`, `model.py` (features) | `reports/<map>/data_quality_report.md` |
| G3 | 64 × 64 grid, 100 m, 10-min steps | `grid.py`, `preprocess.py` | alignment checks in the quality report |
| G4 | Physics-based simulation | `sim.py` | `tests/test_sim.py` (9 behaviour tests) |
| G5 | Multi-agent units | `agents.py` | `tests/test_agents.py` |
| G6 | Resource optimisation | `strategy.py` (`Optimised`) | decisions with reasons in the UI |
| G7 | Baseline vs optimised | `evaluate.py` | `reports/<map>/comparison.md`, `ablation.md` |
| G8 | Predictive AI | `organisers.py` (fitted spread), `model.py` (Nilgiris fire risk) | `reports/organisers/spread_model.md`, `reports/nilgiris/model_metrics.md`, Model tab |
| G9 | Interactive visualisation | `app.py` | `streamlit run app.py` |
| G10 | Changing conditions | scripted wind shift / rain, re-plan on event | `wind_shift` and `upslope` (rain) scenarios, test |
| Headline | Fog of war + learning + active sensing | `belief.py` | `reports/<map>/fog_of_war.md`, Fog of war tab |
| 12th hour | Wind shift: adapt without restart, original vs adapted | `disrupt.py` | `reports/<map>/wind_shift.md`, Wind shift tab, `tests/test_disrupt.py` |

## Grid conventions
64 × 64 cells, 100 m (1 ha each), row 0 = north, col 0 = west. One step = 10 minutes.
`wind_from` = direction the wind blows **from**, clockwise from north; fire is pushed toward `wind_from + 180` (tested both ways).

## The organisers' map (`organisers.py`, `sim.FittedEngine`)
**Cleaning.** Duplicates dropped, feet → m, km/h → m/s, −999 → missing. A wind direction over 360°, a wind over 40 m/s or a
humidity over 100% is a sensor fault: it is dropped, never "corrected" (400° is not 40°). The supplied core files contain
none of these three; the Blackout packets do. Missing fuel values take the median of the same land cover. Wind is averaged
as a vector.

**Spread rule.** Logistic regression on the 12,000 supplied neighbour pairs. Chance that one burning neighbour lights a cell
within 10 minutes = 1 / (1 + exp(−z)), z = −2.04 + 3.12 · density − 5.17 · moisture + 0.0456 · slope° + 0.1224 · wind toward
the cell (m/s) − 0.37 if diagonal. Several neighbours act independently. Tested on scenarios the model never saw (5 folds
by `scenario_id`): ROC-AUC 0.832, PR-AUC 0.576, Brier 0.1164; wind-only rule 0.680 / 0.314 / 0.1481; always the average
0.500 / 0.197 / 0.1580; boosted trees 0.827 / 0.570 / 0.1174, no better, so the simpler rule is used.

**Burn time.** Not in the history. ESTIMATED from CAL01 (one fire, cutoffs 18, 30, 42): 4 to 7 steps, equally likely.

**Planner forecast.** The planner needs an arrival time, not a chance, so each chance is turned into an equivalent speed.
One factor (`PACE = 2.0`) was set so that a 1-hour forecast covers as many new cells as the average simulated fire
(ratio 0.98). It is calibrated on our own simulation, not on real fires.

**Units.** The 6 supplied units with their own speed, capacity (in cells) and cooldown. ASSUMED: one cell attacked or cut
per 10-minute step, their speed is the same on every slope and land cover (they
give one speed per unit), and a unit rests where it stands.

**Risk.** The files hold no past ignitions, so the rule-based index is used, never the model trained on the Nilgiris.

## Fire spread on the Nilgiris map (`sim.py`)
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
Output: a **relative fire-risk ranking** of the cells, not an accurate probability. Target: ignition recorded in a cell on a day. Features: terrain, vegetation, moisture, distance to road, daily weather, dryness, days since rain. Time-based split (train early seasons, calibrate the next, test the last). Baselines: prevalence, rule index, logistic regression; main: gradient-boosted trees with isotonic calibration. Reported: ROC-AUC, PR-AUC, Brier, permutation importance. Accuracy is not reported because positives are about 0.006% of cell-days.
**Box A (real FIRMS labels):** fire-season days (January–May) 2012–2026, 232 fire cell-days. Split: train ≤ 2024
(141), calibrate 2025 (55), test 2026 (36 positives in 579,387 cell-days). Test ROC-AUC: prevalence 0.500, rule
index 0.634, logistic regression 0.856, calibrated trees 0.870. **Logistic regression wins on PR-AUC and
Brier.** PR-AUC is tiny for every model: logistic 0.00065, trees 0.00053, rule index 0.00008, prevalence 0.00006.
Brier (lower is better): logistic 6.2126e-05, prevalence 6.2133e-05, trees 6.2234e-05, so logistic beats always
predicting the base rate by only 0.01% and the trees do not beat it. The app keeps the trees, which win on
ROC-AUC: they rank cells better than chance, but the values are not accurate probabilities. A FIRMS pixel (375 m) covers about 4 × 4 cells, so cell-level
labels are noisy and the scores are pessimistic. Permutation importances are near zero.
On the synthetic stand-in, logistic regression slightly beats the trees (0.863 vs 0.857) because the generator is
itself logistic. That proves the pipeline, not the model.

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

**Timing:** the default disruption is at hour 2 (`steady`, fire 1 still burning). Scenario `long_burn` keeps fire 1
active at hour 12. Scenarios are tuned per grid by `scripts/tune_scenarios.py` (written to
`configs/real_scenarios.json`, keyed by the grid hash): on box A, long_burn is a grassland fire at row 18, col 33,
3.3 km from the base, wind 6 m/s from 272°, 2 engines + 1 crew; fire 1 is burning at hour 12 in 10/10 seeds.
Both cases are reported.

**Metrics after the disruption:** additional burned ha (main number), containment time, minutes until the first unit reaches fire B, % of fire-steps with a unit within 300 m, water / km / unit-hours, forced retreats, unit-minutes inside the true 20-min danger zone, re-plan ms, manual actions. An ablation switches single parts of the adaptation back on.

**Result (box A, 10 seeds, SIMULATED):**

| case | adapted vs original (additional burned ha) | adapted wins | losing seeds | adapted vs baseline |
|---|---|---|---|---|
| steady, hour 2 | 1416 → 1271 (−10%) | 8/10 | 1, 2 | −28%, 10/10 |
| long_burn, hour 12 | 1273 → 1268 (−0%, a tie) | 6/10 | 1, 4, 8, 9 | −3%, 8/10 (loses 2, 3) |

At hour 2 the adapted planner also reaches fire B sooner (97 vs 124 min), uses 10% less water and spends fewer
unit-minutes in the danger zone (173 vs 198). At hour 12, with two large fires and only 2 engines and 1 crew,
neither plan changes much. The ablation finds the **new forecast alone** best in both cases (1228 and 1187 ha);
hour 12 is a tie on burned area, and there the full adaptation's benefit is a third fewer unit-minutes in danger
than "original + new forecast" (77 vs 113), so triage and pull-backs trade a little burned area for safety. Re-planning at the disruption takes 43–65 ms.

**Before / after the move to real terrain** (same code): on the synthetic grid the adaptation won at both times
(hour 2 −20%, 9/10; hour 12 −49%, 9/10). Baseline vs optimised changed the other way: synthetic −4% to −52%
with losing seeds in long_burn (5) and upslope (4); on box A: Burned less than the baseline in all 40 runs: 17–57% less on average, depending on the scenario (single runs 4–75%).
The 40 runs are the four scenarios where the fire lasts; the two where it is contained in 20–40 min are ties.

## Results on the organisers' map (phase 3)
**Delay.** Units and drone stay at their start cells until `dispatch_step` (60 min, ASSUMED). It was chosen after a first look without a delay, in which the baseline often won, and fixed before any run with one; the Forest Survey of India
states 60–90 min just to process a satellite pass into an alert (fsiforestfire.gov.in, FAQ). `delay.md` repeats everything at 0–120 min.

**References.** `baseline` sends each unit to its nearest burning cell without coordination. `nearest_front` sends units to the nearest cells that can
still spread, one unit per cell, every step; it has no forecast, risk map or firebreaks. `long_burn` starts exactly like `steady`
on this map, so it is left out of the averages.

**Tipping point.** After an hour the fire gains roughly as many cells per step as six units can treat (at most six). A plan that is slightly better gets
ahead and holds the fire near 70 ha; a slightly worse one falls behind and loses 2000 ha or more. Means are therefore dominated by lost fires, so
we report medians and the number of fires not contained as well. The size of the gap depends on the ASSUMED work rate.

| | baseline | nearest_front | optimised |
|---|---|---|---|
| not contained (of 50) | 36 | 14 | 0 |
| median / mean ha | 2092 / 1827 | 92 / 588 | 74 / 69 |

**Ablation** (steady, wind_shift; 5 seeds): baseline 2176 ha, `nearest_front` 723, no look-ahead or firebreaks 74, no risk 65, full 66. The value-weighted
choice of cells does most of the work here; the risk map does not help.

## Graphics (`realistic.py`, `render.py`, `render3d.py`)
**Realistic views.** The simulation's frames are drawn on the map's own heights (× 1.6): from a drone camera (3D) or straight
from above (2D). The Nilgiris ground uses a Sentinel-2 photo (22 January 2026, 10 m); the organisers' map has no photo, so its
ground is drawn from their land cover, fuel density and moisture and the view says so. Close-up ground, trees and sky are CC0
photos and models (Poly Haven) and do not show the real place. Python sends one byte per cell per step (the state, or the
intensity bin while burning), the unit positions, the wind and the burned area; the browser only draws them. Flames stand on
burning cells only and are taller where the cell is more intense; smoke rises from burning cells and drifts with the simulated
wind; burnt cells turn black with ash; **put-out cells are wet, dark blue-grey ground with light steam**; firebreaks are bare
earth. Edges are softened by less than one cell. Between two 10-minute steps the picture blends; nothing is computed in between.
Smoke has no effect on the simulation, is drawn thinner in close shots and has an on/off button. Flames, smoke, steam, trees and
vehicles are illustrative. Land outside the white line is the map's own hills mirrored outward and is labelled as invented.
Water and digging are drawn only in steps where the simulation treated a cell with that unit. "Exact cells" shows the plain
squares in both views. Side-by-side maps share one camera and one quality level, so both always look equally good.

**Blackout glow.** Pink = chance of new fire within 3 steps, blue = within 6 steps, stronger = more likely, only outside the
area already estimated as burned. For CAL01 a switch draws the outline of the real fire: white at the cutoff, pink after 3
steps, blue after 6. The outline is read after the forecast is finished; the blind scenarios have no truth and no switch.

**2D cells and 3D cells.**
One palette drives the exact 2D maps, the 3D view, the legend and the video. Burning cells are coloured by intensity (4
bins of the water still needed, dark orange → yellow); burned is near-black, suppressed turquoise (never water
blue), firebreaks light grey. Overlays (risk, predicted arrival, radio dead zones, newly at risk) use a purple ramp
so they never look like fire. The 3D view is a mesh with one colour per cell (no blending between neighbours),
heights exaggerated ×2.5 by default. In-browser Play sends Plotly frames that carry only the cell codes (uint8) and
markers; the frame stride keeps the page under 3 MB. Everything is drawn from Streamlit's bundled Plotly: no map
tiles, no CDN, so it runs offline.

## Limitations
- Simplified cellular model; no spotting, crowning, smoke effects (the drawn smoke is decoration), or fuel-moisture diurnal cycle.
- Fuel and unit parameters are assumed until real data replaces them.
- "Protects up to X" is an upper bound: fire can route around a single firebreak cell.
- Synthetic data proves the pipeline, not real-world skill. The real-terrain results use assumed fuel and unit
  parameters, so they are not validated against real fire perimeters either.
- Fog-of-war results (4 seeds only): on box A the filter learns the hidden parameters within an hour with either
  drone (spread error 0.4 → 0.02–0.08), and learning cuts burned area by 14–15% against not learning (4/4 seeds).
  The active drone is no better than a patrol drone (684 vs 677 ha, 2–2 seeds). The earlier
  synthetic-grid finding ("~3× better estimates after 1 h") does not hold on the real map.
- The model gives a relative fire-risk ranking, not an accurate probability: the trees' Brier is slightly worse
  than always predicting the base rate, and logistic regression wins on PR-AUC and Brier. The ranking is also
  coarse: on the dry-day map the trees give only 5 distinct values and 82% of burnable cells (3131 of 3837) share the top one.
- Wind shift: the original planner's "wrong" forecast sometimes pays off by attacking the real head of the fire, which is unsafe. The simulation has no cost for that beyond a forced retreat, so we report danger exposure next to burned area.
- Multi-fire triage pins one unit per dangerous fire; on the hour-2 case this costs a few ha on average.
