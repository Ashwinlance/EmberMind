# EmberMind

**Mission 01: The Fireline, Ooty Hacks**

[![Two planners fight the same simulated fire: on the left units go to the nearest fire, on the right EmberMind contains it](docs/demo/demo.gif)](docs/demo/demo.mp4)

**[Watch the demo video](docs/demo/demo.mp4)** (71 seconds, captions, no sound). SIMULATED fire on the Nilgiris map: 148 ha burned against 371 for the
nearest-fire baseline in this run, 160 against 373 on average over 10. It is the best of six scenarios; two are ties. Map data credits: [DATA_LICENCES.md](DATA_LICENCES.md).

**Working with Claude Code?** Start with `CLAUDE.md`, then `docs/STATUS.md` and `docs/ROADMAP.md`.
Brief: `docs/BRIEF.md` · Datasets: `docs/DATASETS.md` · Demo: `docs/DEMO.md` · Submission: `docs/SUBMISSION.md`, `docs/EmberMind_slides.pptx` · Specs: `docs/specs/`.

Offline wildfire simulation and containment-intelligence platform: 64 × 64 grid, 100 m cells, 10-minute steps.
Simulation-first: one engine drives both the experiments and the interface. (`fireline` is the name of the Python package.)

**To see it on the real Nilgiris map, download the zip from the [v1.1 release](https://github.com/Ashwinlance/EmberMind/releases/tag/v1.1)**
(152 MB): code, open data, trained model, the Nilgiris reports and a demo video. This git repository holds the code only; without
the data the app and the tests run on a synthetic terrain. Neither contains the organisers' files.

```bash
pip install -r requirements.txt
python run_all.py          # data -> cleaning -> model -> experiments -> reports/<map>/ (≈2 min; --quick ≈1 min)
python -m streamlit run app.py   # interface (works with Wi-Fi off)
python -m pytest -q        # 131 behaviour, constraint, data, comms, blackout, wind-shift, graphics and video tests
python scripts/make_video.py    # demo video of the default map -> reports/video/ (≈3 min, needs Chrome; --map nilgiris for the other)
python scripts/fetch_satellite.py   # once, needs internet: the photo for the Realistic view (already in data/)
```

**Two maps**, chosen in the app's sidebar:
1. **Organisers' core data** (default). Unzip `PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip` into `data/raw/organisers/` (so that
   `data/raw/organisers/core_reference/terrain.csv` exists), then `python run_all.py --build`. The files are not in this
   repository or in the release. This map uses their terrain, weather and 6 units, and a fire-spread rule fitted on their
   history: on scenarios it never saw, ROC-AUC 0.832 against 0.680 for a wind-only rule (`reports/organisers/spread_model.md`).
2. **Nilgiris open data**: `python run_all.py --map nilgiris`.

The results below are for the **organisers'** map. Their reports (`reports/organisers/`) are made on your own
computer once the files are in place. The v1.1 release holds the Nilgiris map only.

**Nilgiris study area:** box A, Pykara–Pine Forest–Kadasholai (centre 11.455 N, 76.655 E), picked from the FIRMS fire
history: 237 fire cell-days, 95% burnable. `data/raw/open/` holds the DEM, WorldCover, OSM, Open-Meteo weather and
FIRMS files (see `docs/DATASETS.md`). Fuel moisture, fuel and unit parameters are ASSUMED.

*"EmberMind tracks a fire from late, noisy signals, gets ahead of it before it runs away, and adapts when the wind turns."*

**Headline results (SIMULATED, organisers' map, 5 scenarios × 10 seeds; units leave after 60 min, ASSUMED):**

| | naive baseline (nearest fire) | stronger rule (nearest spreading cell, coordinated) | EmberMind |
|---|---|---|---|
| fires not contained within 12 h | 36 of 50 | 14 of 50 | **0 of 50** |
| burned area, median (mean) | 2092 ha (1827) | 92 ha (588) | **74 ha (69)** |

- **Where it loses:** the stronger rule burns less in 6 of 50 runs. If units could leave at minute 0, the naive baseline burns less in
  23 of 50 runs, by at most 6 ha (`delay.md`).
- **Wind shift at hour 2:** adapted 44 ha against 328 for the original plan on average, because it stops the fires that run away; in 5 of 10
  seeds the original is slightly better (median 30 vs 34 ha). At hour 12 it is a tie: the first fire is already out.
- **Fog of war:** learning a hidden, faster spread rate helps by only 3%; every fog mode loses this fire.
- **Blackout, CAL01 only, cutoffs never tuned on:** affected area F1 0.94, burning now 0.53, new cells 0.19 (+3 steps) and 0.40 (+6). A simple
  growing ring is slightly better on new cells (0.22 / 0.41). No accuracy is claimed for the blind scenarios.

**Second map (Nilgiris, 10 seeds, no delay):** Burned less than the baseline in all 40 runs: 17-57% less on average, depending on the scenario
(single runs 4-75%); two short scenarios are ties. Details and losing seeds for both maps: `docs/STATUS.md`, `docs/DEMO.md`.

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
