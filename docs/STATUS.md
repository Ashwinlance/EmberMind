# Status (updated 20 Dec 2026, ~04:45 IST, hour ~13 of 24)

## Built and tested (35 tests passing)
| Feature | Files | Evidence |
|---|---|---|
| Physics fire engine (ROS: fuel × density × Rothermel moisture × wind × slope, time-correct progress, sub-steps) | `sim.py` | 9 behaviour tests; 24 h run < 0.1 s |
| Units: engines, crews, drone; terrain-cost Dijkstra; water/shift capacity; refill/rest cooldown; retreat; no double-booking | `agents.py` | constraint tests |
| Baseline (nearest fire) vs Optimised (3 h look-ahead, spread-tree value, Hungarian, reasons) | `strategy.py` | synthetic grid: −23% to −52% burned area over 10 seeds |
| Robust planner: 12 futures, confidence routing AUTO/FLAG/HOLD, HOLD → drone verification | `strategy.py::Robust` | under fog −4 to −9% burned vs Optimised; worse with perfect info (report honestly) |
| Commander tab: approve/reject held firebreaks, expiry, audit log | `app.py`, `world.py` | test_commander_approval_flow |
| Fog of war: hidden truth, 30 particles, viewshed towers, active drone (goes where particles disagree) | `belief.py` | ~3× better parameter estimates after 1 h vs patrol drone |
| Comms: before/during/after, chain of command, escalations, SITREP, after-action report, radio dead zones (line of sight), drone relay, CAP 1.2 XML (status Exercise) | `comms.py` | relay: mean delay 27 → 2 min; offline 760 → 270 unit-min; 4 tests |
| Data: cleaning pipeline with quality report; open-data builder (DEM, WorldCover, OSM, Open-Meteo, FIRMS); keys.env; real-fire-day scenario | `preprocess.py`, `opendata.py`, `keys.py`, `scripts/` | tested on real WorldCover + OSM; fake weather/FIRMS end-to-end |
| ML: ignition probability, time split, baselines, calibration, safe fallback if too few fires | `model.py` | works; real-fire training pending FIRMS |
| Evaluation: multi-seed comparison, ablation, replay by run id | `evaluate.py` | reports/ |
| **12th-hour Wind Shift**: disrupt the live run (wind reversal ×1.8, unit failure, second fire), no restart; predictive reassessment, pull-backs, auto mode, immediate re-plan (~12 ms); original vs adapted vs baseline from identical forks; ablation | `disrupt.py`, Wind shift tab, ⚡ Disrupt now (Command) | 14 tests; hour 12 (`long_burn`): adapted −26% additional burned vs original, 9/10 seeds; hour 2 (`steady`): tie (+2%, 4/10). `reports/wind_shift.md` |
| Multi-fire triage: fires = connected burnt areas; every dangerous fire gets its best-placed unit | `strategy.py` | test; ablation in wind_shift.md |
| Weather-aware rule risk index (windward slopes × fire-danger factor) | `grid.py` | test |

## Not built yet (see ROADMAP.md, order 5 → 4 → 6, then 2 and 3)
Real-data run · run_all update (wind-shift + relay reports; comparison.md changes because of triage) ·
freeze · Data setup tab + FIRMS automation · Comms tab in UI.

## Known issues / honest notes
- Fog-of-war drone teleport: **fixed** (≤ 40 cells/step to its target and back to base; tested). Re-measured:
  active drone still ~3× better parameter estimates after 1 h than patrol; burned area the same.
- Wind shift at hour 2 is a tie: with a small fire under direct attack the new forecast barely matters and
  triage costs a little (see ablation). The original planner sometimes "wins" by attacking where the
  reversed fire is about to arrive; we report unit-minutes in the danger zone next to burned area.
- Windows: run the UI with `python -m streamlit run app.py` (streamlit.exe is not on PATH here).
- `reports/comparison.md` is from before the triage change: regenerate with `run_all.py` (task 4).
- Ooty town box is urban (dense roads/buildings): fires get contained almost instantly. Use FIRMS `--pick-box`.
- Risk priority shows little effect in the ablation; look-ahead + re-planning do the work.
- ERA5 wind is smooth (max ~6 m/s at Ooty); scripted strong-wind scenarios cover gusts.
- DEM is a surface model (includes canopy); fine for slope; listed as a limitation.
- Fuel/unit parameters are assumed; calibrate if burned-area data becomes available.

## Datasets (see docs/DATASETS.md)
DEM ✅ · WorldCover ✅ · OSM ✅ · Open-Meteo weather ✅ · FIRMS ❌ (key ready) · organisers' core data ⏳
