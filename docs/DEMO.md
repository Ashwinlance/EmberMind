# 3-minute demo script + judge Q&A

Pitch line: *"Fireline acts under uncertainty, asks a human when unsure, keeps the chain of command
informed even through radio dead zones, adapts when the wind turns, and proves it with numbers."*

| Time | Show | Say |
|---|---|---|
| 0:00 | Data tab (REAL/ASSUMED table, quality report) | Box A above Pykara: real terrain, land cover, roads, 15 years of weather, 11,124 satellite fire detections; fuel and unit parameters assumed, and labelled so |
| 0:25 | Simulation tab: KPI header, baseline vs optimised side by side, 3D view, Play | Same fire, same seed: look-ahead + Hungarian assignment; each decision has a reason |
| 0:55 | Results tab: comparison table, box plot, wind-shift bars | −17 % to −57 % burned area, 10/10 seeds, where the fire lasts; ties where it is out in 20–40 min |
| 1:20 | Command tab: ⚡ Disrupt now | Wind reverses, a unit fails, a second fire starts. No restart. Re-planned in ~50 ms. Purple = newly at risk |
| 1:50 | Wind shift tab: original vs adapted, 3D | Identical conditions: at hour 2 adapted burns 10% less (8/10 seeds; we show the 2 it loses). At hour 12 it is a tie, and the ablation says the new forecast alone does as well |
| 2:10 | Fog of war tab | The planner can't see everything; the filter learns the hidden spread rate within an hour |
| 2:35 | Command tab: radio dead-zone layer; `reports/comms_demo/` CAP file | 43% of the box has no radio line of sight; the drone relay cuts message delay from 26 to 2 min |
| 2:50 | Replay a run id | Any number on screen can be re-run and verified |

**Backup video** (if the laptop or projector fails): `reports/video/long_burn_wind_shift.mp4`, 39 s, 1280 × 720,
with `reports/video/poster.png`. Rebuild with `python scripts/make_video.py` (≈5 min). It is the long_burn
run on box A: orbit, hours 0–12, the disruption, the adapted response next to the original's numbers, end card.
Every frame says SIMULATED and lists what is REAL and what is ASSUMED.

## Likely questions
- **Is the simulation realistic?** Physics terms (Rothermel moisture damping, exponential wind and slope),
  9 behaviour tests; coefficients assumed and documented; calibrate with burned-area data.
- **Why Hungarian?** Optimal one-to-one unit-task matching, milliseconds per re-plan.
- **What if the model is wrong?** Robust planning over 12 futures, confidence routing, drone verification,
  commander approval; fog-of-war filter learns the hidden parameters.
- **Did you use our datasets?** Core data has priority in the pipeline; open data is supplementary and labelled.
- **Can it run offline?** Yes, everything after the one-off download; demo with Wi-Fi off.
- **Why does the adaptation not win at hour 12?** Two big fires, 2 engines and 1 crew: little a plan can
  change (even vs the baseline only −3%). The ablation shows the new forecast is what helps; triage and
  pull-backs trade a few ha for less time in the danger zone.
- **Is the drone smart?** It learns the hidden fire behaviour, but on box A going where the guesses disagree
  is no better than a patrol route. We report that.
- **Limitations?** Simplified cellular model (no spotting/crowning), assumed fuel/unit parameters,
  smooth reanalysis wind, DEM includes canopy, FIRMS pixels larger than cells, synthetic parts labelled.
