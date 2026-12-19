# 3-minute demo script + judge Q&A

Pitch line: *"Fireline acts under uncertainty, asks a human when unsure, keeps the chain of command
informed even through radio dead zones, adapts when the wind turns, and proves it with numbers."*

| Time | Show | Say |
|---|---|---|
| 0:00 | Data tab (REAL/ASSUMED table, quality report) | Real Nilgiris terrain, land cover, roads, 15 years of weather, fire history; every fix counted |
| 0:25 | Simulation tab: baseline vs optimised side by side, play | Same fire, same seed: look-ahead + Hungarian assignment; each decision has a reason |
| 0:55 | Results tab: comparison table + losing seeds | −23 % to −52 % burned area over 10 seeds; we show where we lose |
| 1:20 | ⚡ Trigger 12th-hour disruption | Wind reverses, a unit fails, a second fire starts. No restart. Re-plan in X ms. Newly at-risk zones in red. |
| 1:50 | Original vs adapted fork | Identical conditions after hour 12: adapted saves N ha, reaches the second fire M min sooner |
| 2:10 | Fog of war tab | The planner can't see everything; the drone goes where its guesses disagree; it learns the hidden spread rate |
| 2:35 | Comms tab: dead-zone map, FLASH feed, CAP file | Valleys cut radio; the drone relays; escalations reach the authority as standard CAP exercise alerts |
| 2:50 | Replay a run id | Any number on screen can be re-run and verified |

## Likely questions
- **Is the simulation realistic?** Physics terms (Rothermel moisture damping, exponential wind and slope),
  9 behaviour tests; coefficients assumed and documented; calibrate with burned-area data.
- **Why Hungarian?** Optimal one-to-one unit-task matching, milliseconds per re-plan.
- **What if the model is wrong?** Robust planning over 12 futures, confidence routing, drone verification,
  commander approval; fog-of-war filter learns the hidden parameters.
- **Did you use our datasets?** Core data has priority in the pipeline; open data is supplementary and labelled.
- **Can it run offline?** Yes, everything after the one-off download; demo with Wi-Fi off.
- **Limitations?** Simplified cellular model (no spotting/crowning), assumed fuel/unit parameters,
  ERA5 smooth wind, DEM includes canopy, synthetic parts labelled.
