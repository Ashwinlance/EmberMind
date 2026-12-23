# EmberMind

**Mission 01: The Fireline, Ooty Hacks**

**Working with Claude Code?** Start with `CLAUDE.md`, then `docs/STATUS.md` and `docs/ROADMAP.md`.
Brief: `docs/BRIEF.md` · Datasets: `docs/DATASETS.md` · Demo: `docs/DEMO.md` · Specs: `docs/specs/`.

Offline wildfire simulation and containment-intelligence platform: 64 × 64 grid, 100 m cells, 10-minute steps.
Simulation-first: one engine drives both the experiments and the interface. (`fireline` is the name of the Python package.)

**To see it on the real map, download the zip from the [v1.0 release](https://github.com/Ashwinlance/EmberMind/releases/tag/v1.0)**
(141 MB): code, data, trained model, reports and the demo video. This git repository holds the code only; without the
data the app and the tests run on a synthetic terrain.

```bash
pip install -r requirements.txt
python run_all.py          # data -> cleaning -> model -> experiments -> reports/<map>/ (a few minutes; --quick ≈45 s)
python -m streamlit run app.py   # interface (works with Wi-Fi off)
python -m pytest -q        # 122 behaviour, constraint, data, comms, blackout, wind-shift, graphics and video tests
python scripts/make_video.py    # backup demo video -> reports/video/ (≈3 min, needs kaleido + Chrome)
python scripts/fetch_satellite.py   # once, needs internet: the photo for the Realistic view (already in data/)
```

**Two maps**, chosen in the app's sidebar:
1. **Organisers' core data** (default). Unzip `PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip` into `data/raw/organisers/` (so that
   `data/raw/organisers/core_reference/terrain.csv` exists), then `python run_all.py --build`. The files are not in this
   repository or in the release. This map uses their terrain, weather and 6 units, and a fire-spread rule fitted on their
   history: on scenarios it never saw, ROC-AUC 0.832 against 0.680 for a wind-only rule (`reports/organisers/spread_model.md`).
2. **Nilgiris open data**: `python run_all.py --map nilgiris`.

The headline results and the v1.0 release are for the **Nilgiris** map. The experiments on the organisers' data come next.

**Nilgiris study area:** box A, Pykara–Pine Forest–Kadasholai (centre 11.455 N, 76.655 E), picked from the FIRMS fire
history: 237 fire cell-days, 95% burnable. `data/raw/open/` holds the DEM, WorldCover, OSM, Open-Meteo weather and
FIRMS files (see `docs/DATASETS.md`). Fuel moisture, fuel and unit parameters are ASSUMED.

*EmberMind learns how a fire behaves while fighting it, adapts when the wind turns, and keeps crews out of danger,
tested on real Nilgiris terrain.*

**Headline results (SIMULATED, Nilgiris map, box A, 10 seeds per scenario):** optimised vs nearest-fire baseline: Burned less than the baseline in all 40 runs: 17–57% less on average, depending on the scenario (single runs 4–75%).
The 40 runs are the four scenarios where the fire lasts; the two where any plan contains it in 20–40 min are ties.
12th-hour wind shift: adapted vs original −10% at hour 2 (8/10 seeds). Hour 12 is a tie on burned area; the
benefit there is a third fewer unit-minutes in danger than "original + new forecast" (77 vs 113). Fog of war
(4 seeds): learning the hidden spread rate burns 14% less than not learning (4/4). The fire model gives a relative
fire-risk ranking, not an accurate probability: on the 2026 test season (36 fire cell-days) its trees win on
ROC-AUC (0.870 vs 0.856), logistic regression wins on PR-AUC and Brier. Details and losing seeds: `docs/STATUS.md`.

| Path | What |
|---|---|
| `fireline/grid.py` | grid conventions, fuel table, synthetic test terrain, rule risk index |
| `fireline/preprocess.py` | G1–G3: cleaning, units, duplicates, imputation, alignment, quality report |
| `fireline/organisers.py` | the organisers' files: cleaning, map direction, their 6 units, spread rule fitted on their history |
| `fireline/model.py` | G8: relative fire-risk ranking (not an accurate probability), baselines, time split |
| `fireline/sim.py` | G4: physics-based spread engine (Nilgiris), fitted spread engine (organisers' map) |
| `fireline/agents.py` | G5: engines, crews, drone, pathing, capacity, cooldown, safety |
| `fireline/strategy.py` | G6: baseline and optimised (look-ahead, threat tree, Hungarian, reasons) |
| `fireline/world.py` | the shared simulation loop, scenarios, metrics, run manifest |
| `fireline/evaluate.py` | G7: multi-seed comparison, ablation, replay |
| `fireline/belief.py` | headline: fog of war, particle filter, active-sensing drone |
| `fireline/disrupt.py` | 12th-hour wind shift: disrupt the live run, adapt, original vs adapted under identical conditions |
| `fireline/comms.py` | chain of command, radio dead zones, drone relay, SITREP, CAP exercise files |
| `fireline/render.py` | shared palette, 2D map frames, legend, light/dark chart templates, KPI numbers |
| `fireline/realistic.py`, `fireline/scene3d/` | Realistic 3D (drone) and 2D (satellite) views: photo textures and tree models (CC0, stored in `static/look/`), flames, smoke, wet put-out ground, vehicles, forecast glow (three.js, stored in the project) |
| `fireline/blackout_view.py` | the Blackout tab's data: estimate at the cutoff, +3/+6 forecast, real fire for CAL01 only |
| `fireline/render3d.py` | plain 3D terrain view, camera presets, in-browser Play (Plotly frames) |
| `app.py` | G9/G10: interface with side-by-side runs, Realistic 3D/2D and plain cells views, Blackout forecast, colour layers, scripted wind shift, decision reasons |
| `scripts/make_video.py` | backup demo video (MP4 + poster) from the real-map long_burn run |
| `docs/methodology.md` | equations, assumptions, limitations |

## Licence
The code is under the [MIT licence](LICENSE), (c) 2026 Ashwin Lance. **MIT covers the code only, not the data.** The map,
weather, fire and photo data in the release zip belong to their owners and keep their own licences and credits: see
[DATA_LICENCES.md](DATA_LICENCES.md). The files made with OpenStreetMap data are offered under the ODbL.
`fireline/scene3d/three.min.js` is three.js, under its own MIT licence (`three.LICENSE.txt` in the same folder).

All outputs are SIMULATED results from a simplified model, not an operational forecast.
