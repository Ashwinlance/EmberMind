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
3. **Tests must stay green**: `python -m pytest -q` (68 tests today). Add tests for every new rule.
4. **Commit after each finished task** with a clear message. Never commit `data/`, `models/`,
   `reports/`, `keys.env`, `.cdsapirc` (already in `.gitignore`).
5. **Never print, log or commit API keys.** Keys live only in `keys.env` (read via `fireline/keys.py`).
   Show a key only as `set (••••1a2b)`.
6. **Offline rule:** the simulation, UI and demo must run with Wi-Fi off. Network is allowed only in
   `scripts/fetch_*.py` and the Data setup "Fetch" button, and results are saved to disk.
7. **Honesty labels everywhere:** results are "SIMULATED"; layers are "REAL" or "ASSUMED"; CAP files
   use status "Exercise"; nothing is ever sent outside the app. Report losing cases, don't hide them.
8. Keep changes small and readable (Lance must explain every part to judges).

## Commands
```bash
pip install -r requirements.txt          # also: rasterio (open-data path)
python run_all.py            # data -> clean -> model -> experiments -> reports (≈1-3 min); --quick for fast
python -m streamlit run app.py   # UI (works offline; streamlit.exe is not on PATH on this laptop)
python -m pytest -q          # all tests
python scripts/fetch_open_data.py        # one-off downloads (needs internet + keys.env for FIRMS)
python scripts/fetch_firms.py --season   # FIRMS only (needs FIRMS_MAP_KEY)
python scripts/tune_scenarios.py         # per-grid scenario overrides -> configs/real_scenarios.json
python scripts/make_video.py             # backup demo video -> reports/video/ (≈3 min; local Chrome)
python scripts/fetch_satellite.py        # one-off: Sentinel-2 photo for the Realistic view (no key)
```

## Included data
`data/raw/open/` holds 5 real datasets for box A (DEM, WorldCover, OSM, Open-Meteo weather, FIRMS) + `sources.json`,
and a Sentinel-2 photo (`satellite_*.jpg`) that is only drawn in the Realistic view, never simulated with.
They are gitignored (large): never commit them, never delete them. Study area: `configs/study_area.json`
(box A, Pykara–Pine Forest–Kadasholai, 11.455 N 76.655 E). The old box's files are in `data/raw/open/old_box_11.41_76.7/`.

## Data source priority (automatic, `fireline/pipeline.py::data_source`)
1. `data/raw/core/*.csv` from the organisers (mandatory per brief; not released yet)
2. `data/raw/open/` open datasets → built into `data/raw/open_core/` by `fireline/opendata.py`
3. synthetic stand-in (`fireline/datagen.py`, marked by `data/raw/core/SYNTHETIC`)
Every layer is recorded REAL/ASSUMED in `data/raw/open_core/open_manifest.json` and the data quality report.

## Architecture (each layer only talks to the one below)
| Layer | Files | Key API |
|---|---|---|
| Data | `grid.py`, `geo.py`, `preprocess.py`, `opendata.py`, `datagen.py`, `keys.py` | `GridStack`, `run_pipeline(raw)`, `opendata.build()` |
| World (physics) | `sim.py` | `Engine.step(state, weather, actions)`, `SimState.copy()`, `Engine.ignite()` |
| Agents | `agents.py` | `Unit.act(world)`, `travel()`, `UNIT_TYPES`, `default_roster()` |
| Brain | `strategy.py`, `model.py` | `Baseline`, `Optimised`, `Robust` (`.plan(world)`), `predict_arrival()`, `train()` |
| Belief | `belief.py` | `FogWorld` (particle filter, active drone), `viewshed()` |
| Comms | `comms.py` | `Comms(world, relay)`, `.update()`, CAP export, after-action report |
| Disruption | `disrupt.py` | `Disruption`, `apply(world, d)`, `fork()`, `StaleStrategy`, `run_comparison()`, `compare_wind_shift()` |
| Loop | `world.py` | `World.tick()`, `.run(record)`, `.metrics()`, `.manifest()`, audit/pending/decide |
| Lab | `evaluate.py` | `compare()`, `ablation()`, `replay()`, `run_one()` |
| Window | `app.py`, `render.py`, `realistic.py` + `scene3d/scene.js`, `render3d.py` | Streamlit tabs: Simulation, Command (⚡ Disrupt now), Wind shift, Fog of war, Results, Model, Data, Replay; views Realistic (default; `scene_data()` → three.js) / 3D / 2D, colour layers, `PALETTE`, `animate_3d()` |
| Video | `scripts/make_video.py` | `storyboard()` → `page()` (same scene.js) → `render()` (Chrome frames → imageio MP4) |

## Conventions (easy bugs, keep them right)
- Grid: row 0 = north, col 0 = west, cell = 100 m = 1 ha, step = 10 min. `nb(a, dr, dc)` gives `a[r+dr, c+dc]`.
- **Wind: `wind_from` = direction the wind blows FROM**, clockwise from north. Fire moves to `wind_from + 180`. Tested.
- Burned area counts BURNING + BURNED + SUPPRESSED cells.
- Units never enter burning cells; one unit per target; cooldown units get no task; crews have shift capacity.
- Re-plan every step (tested: every 30 min was ~25% worse) and immediately on a weather event.
- A **fire** = one connected burnt area that still burns (A, B by start time); every fire threatening ≥ 5 value
  gets its best-placed unit. Failed units (`Unit.failed`) never move, act or get a task; `free` is False.
- The drone flies ≤ 40 cells per step (`belief.DRONE_CELLS`), also back to base. Nothing teleports (tested).
- The Realistic view only draws: `realistic.py` packs the simulation's frames, `scene.js` shows them. No result may
  ever come from there. Flames, smoke, trees and vehicles are illustrative and the view says so.
- Write text files with `encoding="utf-8"` (Windows default cp1252 breaks on → and ×).
- Fuel and unit parameters in `grid.FUELS` / `agents.UNIT_TYPES` are ASSUMED; say so in docs.

## Where things are written
`reports/` (comparison, wind_shift, ablation, fog_of_war, comms, model_metrics, data_quality_report; `video/`;
`synthetic/` = the same reports on the synthetic grid, kept for before/after), `models/`,
`data/processed/grid_stack.npz`, `configs/study_area.json`, `configs/real_scenario.json`,
`configs/real_scenarios.json` (per-grid scenario overrides from `tune_scenarios.py`, keyed by grid hash).
