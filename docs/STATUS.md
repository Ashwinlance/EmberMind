# Status (updated 23 Dec 2026, phase 2 of the organisers' data)

Study area: **box A, Pykara–Pine Forest–Kadasholai** (centre 11.455 N, 76.655 E; 237 FIRMS fire cell-days,
95% burnable). Grid `processed_open_data`, hash `702cd385b21f8d36`. All numbers below are **SIMULATED** on
this real-terrain grid, 10 seeds, unless marked. The synthetic-grid reports are kept in `reports/synthetic/`.

**22 Dec: the organisers' data arrived and is now the default map** (phase 1 of 4, see `ROADMAP.md`). The results table
below is still the second map, Nilgiris open data; its reports moved to `reports/nilgiris/`.

**23 Dec: realistic look, trial only.** One burning moment as drone and satellite view (`python scripts/look_trial.py`). Drawing only:
36 of 36 old runs replay exactly. The app's tabs still use the old look until Lance says OK.

## Organisers' map (phase 1, done)
| What | Evidence |
|---|---|
| Terrain, weather, units and history cleaned and counted; every problem listed | `reports/organisers/data_quality_report.md` |
| Direction: y grows to the north, checked on CAL01 (log loss 0.097 against 0.160 if it were south) | `test_cal01_fire_and_wind_agree_only_if_y_points_north` |
| Spread rule fitted on 12,000 supplied pairs, split by scenario: ROC-AUC 0.832 / Brier 0.1164; wind only 0.680 / 0.1481 | `reports/organisers/spread_model.md` |
| The 6 supplied units with their speed, capacity and cooldown; one cell per step is ASSUMED | 17 tests in `tests/test_organisers.py` |
| Map selector in the app; caches, reports and risk model kept apart per map | app test; 36 old Nilgiris runs replay exactly |

**Known, for phase 3:** all 6 units leave at minute 0, so on this map both planners usually stop the fire within 60–100 min at
5–20 ha, and the optimised planner often burns a few ha MORE than the nearest-fire baseline (it cuts firebreaks for a fire
that is about to be put out). Now and then the baseline loses the fire completely (over 1,200 ha in one of 4 seeds in two
scenarios). First look only, 4 seeds. The scenarios need a realistic delay before the units leave.

## Blackout (phase 2, done without the brief)
Scored on CAL01 only, one fire, mean of 5 seeds (`reports/organisers/blackout.md`, `specs/10_blackout.md`):
- Held-out cutoffs 54 and 66: affected cells F1 0.94, burning cells 0.53, newly affected 0.19 at +3 and 0.40 at +6 steps.
- Our chances beat every baseline (Brier 0.0499 against 0.0602 for "no new spread" at +3, 0.0723 against 0.1068 at +6), but as
  a yes/no map the simple growing ring is slightly better (0.22 and 0.41).
- BLIND01 and BLIND02: predictions exported in a provisional format, **no accuracy known or claimed**.

## Nilgiris map: built and tested (122 tests passing in all)
| Feature | Files | Evidence (box A) |
|---|---|---|
| Physics fire engine (ROS: fuel × density × Rothermel moisture × wind × slope, time-correct progress, sub-steps) | `sim.py` | 9 behaviour tests; 24 h run < 0.1 s |
| Units: engines, crews, drone; terrain-cost Dijkstra; water/shift capacity; refill/rest cooldown; retreat; no double-booking | `agents.py` | constraint tests |
| Baseline (nearest fire) vs Optimised (3 h look-ahead, spread-tree value, Hungarian, reasons) | `strategy.py` | Burned less than the baseline in all 40 runs: 17–57% less on average, depending on the scenario (single runs 4–75%). Per scenario −57% steady, −39% wind_shift, −27% long_burn, −17% strong. Ties in real_day and upslope (both contained in 20–40 min) |
| Robust planner: 12 futures, confidence routing AUTO/FLAG/HOLD, HOLD → drone verification | `strategy.py::Robust` | synthetic grid only: under fog −4 to −9% burned vs Optimised, worse with perfect info; not re-measured on box A |
| Commander tab: approve/reject held firebreaks, expiry, audit log | `app.py`, `world.py` | test_commander_approval_flow |
| Fog of war: hidden truth, 30 particles, viewshed towers, active drone (goes where particles disagree) | `belief.py` | 4 seeds: learning vs not learning the hidden spread: 800 → 677–684 ha burned (−14 to −15%, 4/4 seeds), half the gap to perfect information (551); spread error 0.4 → 0.02–0.08 after 1 h. Active drone is **not** better than a patrol drone (2–2 seeds) |
| Comms: chain of command, escalations, SITREP, after-action report, radio dead zones (line of sight), drone relay, CAP 1.2 XML (status Exercise) | `comms.py` | relay: mean delay 25.6 → 2.0 min; offline 822.5 → 297.5 unit-min; radio covers 57% of the grid |
| Data: cleaning pipeline + quality report; open-data builder (DEM, WorldCover, OSM, Open-Meteo, FIRMS); keys.env; per-grid scenario tuning | `preprocess.py`, `opendata.py`, `keys.py`, `scripts/` | box A built from 5 real datasets; `scripts/tune_scenarios.py` → `configs/real_scenarios.json` |
| ML: relative fire-risk ranking (not an accurate probability), time split, baselines | `model.py` | trained on 232 real fire cell-days; 2026 test (36 fire cell-days): trees win on ROC-AUC (0.870 vs logistic 0.856, rule index 0.634); logistic regression wins on PR-AUC and Brier |
| Evaluation: multi-seed comparison, ablation, replay by run id | `evaluate.py` | `reports/` |
| **12th-hour Wind Shift**: disrupt the live run (wind reversal ×1.8, unit failure, second fire), no restart; reassessment, pull-backs, auto mode, immediate re-plan (43–65 ms); original vs adapted vs baseline from identical forks; ablation | `disrupt.py`, Wind shift tab, ⚡ Disrupt now (Command) | hour 2 (`steady`): adapted −10% vs original, 8/10 seeds (loses 1, 2); hour 12 (`long_burn`): tie, −0%, 6/10 (loses 1, 4, 8, 9). `reports/wind_shift.md` |
| Multi-fire triage: fires = connected burnt areas; every dangerous fire gets its best-placed unit | `strategy.py` | test; ablation in wind_shift.md |
| Weather-aware rule risk index (windward slopes × fire-danger factor) | `grid.py` | test |
| **Graphics**: 3D terrain (per-cell colours, units, trails, fires A/B, wind cone), camera presets, in-browser Play, colour layers (risk, predicted arrival, radio dead zones, newly at risk), one palette for 2D/3D/legend/video, light/dark templates, KPI header, fire-front outline, Results bars | `render.py`, `render3d.py`, `app.py` | `tests/test_render.py` (13); animation < 3 MB |
| **Realistic view** (default in Simulation, Command, Wind shift): Sentinel-2 photo of 22 Jan 2026 (10 m) on the 30 m DEM, sun and haze, lake from the 10 m land cover, animated flames, smoke drifting with the simulated wind, black burnt ground, blue-green suppressed ground, trees, vehicles, 1–3 runs side by side with own Play, time slider and cameras. Only drawn: fire, units, wind and numbers are the simulation's own frames. Flames, smoke, trees and vehicles are illustrative, not to scale | `realistic.py`, `scene3d/scene.js`, three.js 0.159 (MIT) | `tests/test_realistic.py` (11); ~600 kB per view |
| **Graphics upgrade** (23 Dec, both maps): close-up ground, trees by land cover and fuel density, sky and shadows, sparks, water drawn only where a unit works, Quality button (Auto / High / Fast), realistic 2D map with an "Exact cells" switch. The organisers' ground is painted (no photo); the hills around it are invented and labelled | `paint.py`, `scene3d/textures.js`, `shaders.js`, `scene.js` | `specs/09_graphics_upgrade.md` (speed, tests); `tests/test_paint.py` (9) |
| Backup video: 39 s MP4 of the long_burn run on box A in the Realistic view (fly-out from fire A, hours 0–12, disruption, original and adapted side by side, end card) | `scripts/make_video.py` | `reports/video/long_burn_wind_shift.mp4` + `poster.png`; `tests/test_video.py` |

## Not built
- Data setup tab and Comms tab (tasks 2 and 3): skipped. keys.env + scripts and `reports/comms.md` +
  `reports/comms_demo/` cover them; the radio dead-zone layer shows part of the Comms tab's map.
- Blackout forecasts from the sensor packets (phase 2) and the experiments on the organisers' map (phase 3).

## Final check (22 Dec, Wi-Fi off, unzipped package, clean Python environment)
- 34 of 34 UI checks passed: every tab, Realistic, 2D and 3D, every colour layer, Play, Disrupt now, Replay. The page
  and the Python server contacted nothing outside the laptop.
- Load times: 37 s from launch to ready (other programs were using 46% of the processor), so open the app before the
  demo. After that all the demo clicks together wait about 8 s; the longest are +1 hour (1.6 s) and Disrupt now (1.4 s).

## Known issues / honest notes
- Streamlit listens on every network interface by default: while the app runs, others on the same Wi-Fi can open it.
  `address = "localhost"` under `[server]` in `.streamlit/config.toml` would close that.
- **The real map changes the story.** With the same code on the synthetic grid, the wind-shift adaptation
  won clearly at both times (hour 2 −20%, 9/10; hour 12 −49%, 9/10). On box A it wins less at hour 2
  (−10%, 8/10) and ties at hour 12 (−0%, 6/10). Baseline vs optimised went the other way: the synthetic
  grid had losing seeds (long_burn −4% with 5 losses, upslope −10% with 4); box A has none.
- **Forecast-only beats the full adaptation.** In the ablation, "original + new forecast" burns the least
  (1228 ha at hour 2, 1187 at hour 12, vs adapted 1271 and 1268). Hour 12 is a tie on burned area between
  adapted and original; the benefit of the full adaptation there is a third fewer unit-minutes in danger than
  "original + new forecast" (77 vs 113). Triage and pull-backs trade some burned area for safety.
- **Adapted vs baseline at hour 12 is only −3%** (8/10, loses seeds 2 and 3): with 2 engines and 1 crew
  against two big fires, no plan does much.
- **Fog of war: the old "active drone ~3× better" claim does not hold on box A.** Both drones learn the
  hidden parameters within an hour; the active drone is no better than patrol on burned area or error.
- Ties in real_day and upslope: those fires are contained in 20–40 min by either planner.
- Risk priority shows little effect in the ablation (143 vs 141 ha); look-ahead + re-planning do the work
  (no look-ahead: 556 ha, worse than the baseline's 283).
- The model's PR-AUC is tiny (0.0005–0.0007) because fires are rare (36 test positives in 579,387
  cell-days) and FIRMS pixels (375 m) are larger than cells (100 m); importances are near zero. **Logistic
  regression, a baseline, wins on PR-AUC** (0.00065 vs the trees' 0.00053) **and Brier** (6.2126e-05 vs 6.2234e-05;
  always predicting the base rate scores 6.2133e-05, so its edge there is only 0.01% and the trees are worse).
  The trees, which the app uses, win on ROC-AUC (0.870 vs 0.856). The output is a relative fire-risk ranking,
  not an accurate probability, and a coarse one: on the dry-day map it takes only 5 distinct values and 82% of burnable cells (3131 of 3837) share the top one.
- Windows: run the UI with `python -m streamlit run app.py` (streamlit.exe is not on PATH here).
- ERA5/Open-Meteo wind is smooth; scripted strong-wind scenarios cover gusts.
- DEM is a surface model (includes canopy); fine for slope; listed as a limitation.
- Fuel/unit parameters are assumed; calibrate if burned-area data becomes available.

## Datasets (see docs/DATASETS.md)
DEM ✅ · WorldCover ✅ · OSM ✅ · Open-Meteo weather ✅ · FIRMS ✅ (11,124 detections, 237 cell-days in box A) ·
organisers' core data ✅ (default map) · Blackout packets: unpacked, not used yet
