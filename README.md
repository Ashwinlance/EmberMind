# Fireline: Mission 01 prototype

**Working with Claude Code?** Start with `CLAUDE.md`, then `docs/STATUS.md` and `docs/ROADMAP.md`.
Brief: `docs/BRIEF.md` · Datasets: `docs/DATASETS.md` · Demo: `docs/DEMO.md` · Specs: `docs/specs/`.

Offline wildfire simulation and containment-intelligence platform: 64 × 64 grid, 100 m cells, 10-minute steps.
Simulation-first: one engine drives both the experiments and the interface.

```bash
pip install -r requirements.txt
python run_all.py          # data -> cleaning -> model -> experiments -> reports (≈3 min; --quick ≈40 s)
python -m streamlit run app.py   # interface (works with Wi-Fi off)
python -m pytest -q        # 35 behaviour, constraint, comms and wind-shift tests
```

**Included data:** `data/raw/open/` already holds the DEM, WorldCover, OSM and weather files (see `docs/DATASETS.md`); just run `python run_all.py`.

**Using the organisers' datasets:** delete `data/`, put the organisers' core files in `data/raw/core/`, adapt column names in `fireline/preprocess.py` (and `model.py` for the historical ignitions), then rerun `run_all.py`. Until then, the data is a clearly labelled synthetic Nilgiris-style stand-in.

| Path | What |
|---|---|
| `fireline/grid.py` | grid conventions, fuel table, synthetic test terrain, rule risk index |
| `fireline/preprocess.py` | G1–G3: cleaning, units, duplicates, imputation, alignment, quality report |
| `fireline/model.py` | G8: ignition probability, baselines, time split, calibration |
| `fireline/sim.py` | G4: physics-based spread engine |
| `fireline/agents.py` | G5: engines, crews, drone, pathing, capacity, cooldown, safety |
| `fireline/strategy.py` | G6: baseline and optimised (look-ahead, threat tree, Hungarian, reasons) |
| `fireline/world.py` | the shared simulation loop, scenarios, metrics, run manifest |
| `fireline/evaluate.py` | G7: multi-seed comparison, ablation, replay |
| `fireline/belief.py` | headline: fog of war, particle filter, active-sensing drone |
| `fireline/disrupt.py` | 12th-hour wind shift: disrupt the live run, adapt, original vs adapted under identical conditions |
| `app.py` | G9/G10: interface with side-by-side runs, scripted wind shift, decision reasons |
| `docs/methodology.md` | equations, assumptions, limitations |

All outputs are SIMULATED results from a simplified model, not an operational forecast.
