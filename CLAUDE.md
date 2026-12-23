# CLAUDE.md: Fireline (Ooty Hacks, Mission 01 "The Fireline")

Read this first, every session. Then read `docs/STATUS.md` and `docs/ROADMAP.md`.

## What this is
Offline, software-only wildfire **simulation and decision-support platform** on a 64 × 64 grid
(100 m cells, 10-minute steps). Simulation first; the dashboard only displays what the engine does.
Solo hackathon project by Lance. Brief: `docs/BRIEF.md`. 12th-hour challenge: `docs/specs/01_wind_shift_12th_hour.md`.

## Working rules (follow strictly)
1. **Plan before building.** For any task bigger than a small fix: write the plan in a few lines, then
   wait for Lance to say "build". Do not start large changes on your own.
2. **One task at a time, in `docs/ROADMAP.md` order.** Mark it done there when its acceptance checks pass.
3. **Tests must stay green**: `python -m pytest -q` (130 tests today). Add tests for every new rule.
4. **Commit after each finished task** with a clear message. Never commit `data/`, `models/`,
   `reports/`, `keys.env`, `.cdsapirc` (already in `.gitignore`).
5. **Never print, log or commit API keys.** Keys live only in `keys.env` (read via `fireline/keys.py`).
   Show a key only as `set (••••1a2b)`.
6. **Offline rule:** the simulation, UI and demo must run with Wi-Fi off. Network is allowed only in
   `scripts/fetch_*.py` and the Data setup "Fetch" button, and results are saved to disk.
7. **Honesty labels everywhere:** results are "SIMULATED"; layers are "REAL" or "ASSUMED" (the organisers' files:
   "SUPPLIED", what we fit on them: "FITTED"); CAP files
   use status "Exercise"; nothing is ever sent outside the app. Report losing cases, don't hide them.
8. Keep changes small and readable (Lance must explain every part to judges).

## Commands
```bash
pip install -r requirements.txt          # also: rasterio (open-data path)
python run_all.py            # default map (organisers' data): clean -> fit -> experiments -> reports/organisers/; --quick for fast
python run_all.py --map nilgiris         # the second map (open data) -> reports/nilgiris/
python run_blackout.py      # Blackout: score CAL01, write the blind predictions -> reports/organisers/ (≈90 s)
python run_all.py --build    # only clean the data and build both maps (≈20 s)
python -m streamlit run app.py   # UI (works offline; streamlit.exe is not on PATH on this laptop)
python -m pytest -q          # all tests
python scripts/fetch_open_data.py        # one-off downloads (needs internet + keys.env for FIRMS)
python scripts/fetch_firms.py --season   # FIRMS only (needs FIRMS_MAP_KEY)
python scripts/tune_scenarios.py         # per-grid scenario overrides -> configs/real_scenarios.json
python scripts/make_video.py             # backup demo video -> reports/video/ (≈3 min; local Chrome)
python scripts/look_trial.py             # one run as a single web page in the realistic view -> reports/look/
python scripts/fetch_look.py && python scripts/bake_look.py   # one-off: CC0 photos -> static/look/ (10 MB)
python scripts/fetch_satellite.py        # one-off: Sentinel-2 photo for the Realistic view (no key)
```

## Included data
`data/raw/organisers/` holds the organisers' files (`core_reference/` + the Blackout packets). **Read-only, gitignored,
never publish them** (or anything built from them) unless the organisers allow it. Tests must not contain their rows.
`data/raw/open/` holds 5 real datasets for box A (DEM, WorldCover, OSM, Open-Meteo weather, FIRMS) + `sources.json`,
and a Sentinel-2 photo (`satellite_*.jpg`) that is only drawn in the Realistic view, never simulated with.
They are gitignored (large): never commit them, never delete them. Study area: `configs/study_area.json`
(box A, Pykara–Pine Forest–Kadasholai, 11.455 N 76.655 E). The old box's files are in `data/raw/open/old_box_11.41_76.7/`.

## Two maps (`fireline/pipeline.py::MAPS`, map selector in the app's sidebar)
1. `organisers` (default): `data/raw/organisers/core_reference/` → `fireline/organisers.py`. Their 6 units and a spread
   rule fitted on their history (`FittedEngine`). The Nilgiris fire-risk model is never used here.
2. `nilgiris`: `data/raw/open/` → `data/raw/open_core/` by `fireline/opendata.py`. Our units, our physics (`Engine`).
Without either, `synthetic` stands in (`fireline/datagen.py`); the tests use it. Each map has its own
`data/processed/<map>/` and `reports/<map>/`; every layer's source is in its data quality report.

## Architecture (each layer only talks to the one below)
| Layer | Files | Key API |
|---|---|---|
| Data | `grid.py`, `geo.py`, `preprocess.py`, `organisers.py`, `opendata.py`, `datagen.py`, `keys.py` | `GridStack`, `run_pipeline(raw)`, `opendata.build()` |
| World (physics) | `sim.py` | `make_engine(grid)` → `Engine` or `FittedEngine`, `.step(state, weather, actions)`, `SimState.copy()`, `Engine.ignite()` |
| Agents | `agents.py` | `Unit.act(world)`, `travel()`, `UNIT_TYPES`, `roster_for(grid, scenario)` |
| Brain | `strategy.py`, `model.py` | `Baseline`, `Optimised`, `Robust` (`.plan(world)`), `predict_arrival()`, `train()` |
| Belief | `belief.py` | `FogWorld` (particle filter, active drone), `viewshed()` |
| Blackout | `packets.py`, `blackout.py`, `blackout_score.py`, `blackout_export.py` | `packets.prepare(…, scenario, cutoff)` (the only leakage gate: `visible()`), `blackout.forecast()`, `decide()`, `score()`, `export()`; spec 10 |
| Comms | `comms.py` | `Comms(world, relay)`, `.update()`, CAP export, after-action report |
| Disruption | `disrupt.py` | `Disruption`, `apply(world, d)`, `fork()`, `StaleStrategy`, `run_comparison()`, `compare_wind_shift()` |
| Loop | `world.py` | `World.tick()`, `.run(record)`, `.metrics()`, `.manifest()`, audit/pending/decide |
| Lab | `evaluate.py` | `compare()`, `delay_sweep()`, `ablation()`, `replay()`, `run_one()` |
| Window | `app.py`, `render.py`, `realistic.py` + `scene3d/` (`drone.js` draws, `drone_shaders.js` colours, `look_scene.js` buttons and tabs), `blackout_view.py`, `render3d.py` | Streamlit tabs: Simulation, Command (⚡ Disrupt now), Wind shift, Fog of war, Blackout, Results, Model, Data, Replay; views Realistic 3D / Realistic 2D (`scene_data()` → three.js) / 3D cells / 2D cells, colour layers, `PALETTE`, `animate_3d()` |
| Video | `scripts/make_video.py` | `storyboard()` → `page()` (same look_scene.js) → `render()` (Chrome frames → imageio MP4) |

## Conventions (easy bugs, keep them right)
- Grid: row 0 = north, col 0 = west, cell = 100 m = 1 ha, step = 10 min. `nb(a, dr, dc)` gives `a[r+dr, c+dc]`.
- Organisers' files: y grows to the NORTH, so `row = 63 - y_m / 100` (`organisers.cell_rc`; checked on CAL01, tested).
- Blackout: filter packets by `available_step`, never by `event_step`. Tune only on CAL01 cutoffs 18, 30, 42; never claim
  accuracy on BLIND01 or BLIND02.
- Supplied units (kind `team`): speed, capacity (cells) and cooldown are theirs; one cell per step is ASSUMED.
- Units wait until `dispatch_step` (organisers' scenarios: 6 steps = 60 min, ASSUMED, fixed before any run with a delay). Don't tune it; `delay.md` shows 0–120.
- Always report the stronger rule `nearest_front` next to the naive baseline, and medians next to means (a few lost fires dominate).
- **Wind: `wind_from` = direction the wind blows FROM**, clockwise from north. Fire moves to `wind_from + 180`. Tested.
- Burned area counts BURNING + BURNED + SUPPRESSED cells.
- Units never enter burning cells; one unit per target; cooldown units get no task; crews have shift capacity.
- Re-plan every step (tested: every 30 min was ~25% worse) and immediately on a weather event.
- A **fire** = one connected burnt area that still burns (A, B by start time); every fire threatening ≥ 5 value
  gets its best-placed unit. Failed units (`Unit.failed`) never move, act or get a task; `free` is False.
- The drone flies ≤ 40 cells per step (`belief.DRONE_CELLS`), also back to base. Nothing teleports (tested).
- **Graphics are frozen (Lance, 23 Dec): only fix bugs.** The realistic views only draw: `realistic.py` packs the simulation's
  frames, `scene3d/` shows them. All tabs share one engine (one graphics context); side-by-side maps share one quality level.
  No result may ever come from there. Flames, smoke, trees and vehicles are illustrative and the view says so. Land without data (hills around the organisers' map) is labelled as invented.
- Write text files with `encoding="utf-8"` (Windows default cp1252 breaks on → and ×).
- Fuel and unit parameters in `grid.FUELS` / `agents.UNIT_TYPES` are ASSUMED; say so in docs.

## Where things are written
`reports/<map>/` (comparison, wind_shift, ablation, fog_of_war, comms, data_quality_report; `spread_model` for the
organisers' map, `model_metrics` for the Nilgiris; `synthetic/` = kept for before/after), `reports/video/`, `models/`,
`data/processed/<map>/grid_stack.npz`, `configs/study_area.json`, `configs/real_scenario.json`,
`configs/real_scenarios.json` (per-grid scenario overrides from `tune_scenarios.py`, keyed by grid hash).
