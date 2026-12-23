# EmberMind: 3-minute demo script + judge Q&A

Mission 01: The Fireline, Ooty Hacks

All numbers are **SIMULATED** on box A (Pykara–Pine Forest–Kadasholai, real terrain, land cover, roads, weather
and fire history; fuel and unit parameters assumed), 10 seeds per case, from `reports/` (grid hash
`702cd385b21f8d36`). Only claims those reports support are in this script.

Pitch line: *"EmberMind learns how a fire behaves while fighting it, adapts when the wind turns, and keeps crews
out of danger, tested on real Nilgiris terrain."*

Order: the baseline result, Disrupt now, learning under fog, the wind-shift result, crew safety, the fire model.
Speech is about 2:10 at 150 words a minute (pitch line included), which leaves about 50 s for clicks and loading.

| Time | Show | Say |
|---|---|---|
| 0:00 | Data tab (REAL/ASSUMED table) | *Pitch line, then:* Box A above Pykara: real terrain, land cover, roads, weather and 237 satellite fire cell-days. Fuel and unit parameters are assumed, and labelled so. Everything you see is a simulation |
| 0:25 | Simulation tab: baseline vs optimised side by side on the satellite photo; it plays by itself (Medium = fire and units, Unit = close-up) | Same fire, same seed, same units. The optimised planner looks 3 h ahead and assigns units with the Hungarian method; every decision has a reason. Here: 148 ha vs 371 ha |
| 0:45 | Results tab: comparison table and box plot | Burned less than the baseline in all 40 runs: 17–57% less on average, depending on the scenario (single runs 4–75%). Those are the four scenarios where the fire lasts; the other two are ties. Without the look-ahead the planner is worse than the baseline, so the look-ahead does the work |
| 1:10 | Command tab: ⚡ Disrupt now | Wind reverses and strengthens, an engine fails, a second fire starts. No restart: same run, nothing reset, no new units. Re-planned at once (the banner shows the ms). Purple = predicted fire path |
| 1:30 | Fog of war tab: truth vs belief, "Learning the hidden spread rate" | Under fog the planner can't see the whole fire or its true spread rate. Learning that rate burns 14% less than not learning: 4 seeds, better in all 4 |
| 1:45 | Wind shift tab, steady @ hour 2: original vs adapted | Identical conditions for both copies. Adapted burns 10% less, wins 8 of 10 seeds and reaches fire B 27 min sooner. It loses seeds 1 and 2, and we show them |
| 2:00 | Results tab: wind-shift bars, long_burn @ hour 12 | At hour 12 burned area is a tie. The benefit is crew safety: a third fewer unit-minutes in danger than "original + new forecast" (77 vs 113). That variant burns 6% less, and we show it |
| 2:20 | Model tab | This is a relative fire-risk ranking, not an accurate probability, trained on real satellite fire detections. On the unseen 2026 season, 36 fire cell-days, our trees win on ROC-AUC, 0.87; plain logistic regression wins on PR-AUC and Brier |
| 2:45 | Replay a run id | Any run in the comparison can be replayed and checked |

**Backup video** (if the laptop or projector fails): `reports/video/long_burn_wind_shift.mp4`, 39 s, 1280 × 720,
with `reports/video/poster.png`. Rebuild with `python scripts/make_video.py` (≈3 min). It is the long_burn run
on box A, seed 0, in the Realistic view: fly-out from fire A, hours 0–12, the disruption, the original and the
adapted strategy side by side, and an end card. The card shows seed 0 (adapted 32 ha better) and says that over 10 seeds it is a tie, 6 better and 4 worse.
Every frame says SIMULATED and lists what is REAL and what is ASSUMED.

## Numbers behind the script (box A, SIMULATED, 10 seeds)
| claim | number | source |
|---|---|---|
| optimised vs baseline | steady 373 → 160 ha (−57%), wind_shift 206 → 125 (−39%), long_burn 608 → 444 (−27%), strong 629 → 522 (−17%); 10 wins / 0 ties / 0 losses each; single runs −4% to −75%. real_day 1 → 1, upslope 2 → 2: 10 ties each | `reports/comparison.md` |
| look-ahead matters, risk weighting barely | no look-ahead 556 ha vs baseline 283, optimised 141; without risk 143 (5 seeds × steady, wind_shift) | `reports/ablation.md` |
| hour 2 (steady) | adapted vs original −10%, 8/10 (loses 1, 2); fire B reached 97 vs 124 min; water −10%; danger 173 vs 198 unit-min; vs baseline −28%, 10/10 | `reports/wind_shift.md` |
| hour 12 (long_burn) | adapted vs original −0%, 6/10 (loses 1, 4, 8, 9); vs baseline −3%, 8/10 (loses 2, 3); forecast-only 1187 ha with 113 danger unit-min vs adapted 1268 ha with 77 | `reports/wind_shift.md` |
| re-plan time at the disruption | 43–65 ms mean (max 75 ms) | `reports/wind_shift.md` |
| fog of war (steady, 4 seeds, 8 h) | no learning 799.5 ha; learning with patrol drone 676.5 (−15%, 4/4 seeds), active drone 684.3 (−14%, 4/4); perfect information 551. Active vs patrol 2–2. Spread error after 1 h: 0.4 → 0.02 / 0.08 | `reports/fog_of_war.md`; per-seed rerun 22 Dec |
| relative fire-risk ranking, 2026 test season | ROC-AUC: **trees 0.870 win**, logistic 0.856, rule index 0.634, prevalence 0.500. PR-AUC: **logistic 0.00065 wins**, trees 0.00053, rule index 0.00008, prevalence 0.00006. Brier (lower is better): **logistic 6.2126e-05 wins**, prevalence 6.2133e-05, trees 6.2234e-05. 36 fire cell-days in 579,387 | `reports/model_metrics.md` |

## Likely questions
- **Is the simulation realistic?** Physics terms (Rothermel moisture damping, exponential wind and slope),
  9 behaviour tests; real terrain, land cover and weather; fuel and unit coefficients assumed and documented.
  Not validated against real fire perimeters.
- **Is that real footage?** No. The ground is a real satellite photo (Sentinel-2, 22 January 2026) on real heights,
  drawn 1.6 times taller. Where it burns, the wind, the units and the numbers come from the simulation, on 100 m
  cells. Flames, smoke, trees and vehicles are drawn on top and are not to scale. The organisers' map has no photo: its ground is drawn
  from their land cover. The button "Exact cells" shows the squares the simulation computes.
- **Why Hungarian?** Optimal one-to-one unit-task matching, milliseconds per re-plan.
- **Why does the adaptation not win at hour 12?** It doesn't: it's a tie on burned area. Two large fires against
  2 engines and 1 crew, so no plan changes much (even vs the baseline only −3%). What the full adaptation buys
  is a third fewer unit-minutes in danger than "original + new forecast" (77 vs 113), for 7% more burned area.
- **How good is the fire model?** It gives a relative fire-risk ranking, not an accurate probability. On a season
  it never saw, the trees rank cells at ROC-AUC 0.87 (logistic regression 0.86, rule index 0.63). Logistic
  regression, a baseline, wins on PR-AUC (0.00065 vs 0.00053) and Brier, and the trees' Brier is slightly worse
  than always predicting the base rate. Fires are rare (36 test fire cell-days) and a FIRMS pixel covers about
  4 × 4 cells, so precision is tiny for every model. The ranking is coarse:
  on the dry-day map 82% of cells share the top value. Most fire cell-days are from 2024–2026.
- **What if the model is wrong?** The planner re-plans every 10 min on the fire it sees. The Command tab's
  robust planner checks firebreaks against 12 futures and holds low-confidence ones for the commander; we have
  not measured its benefit on box A, so we make no claim for it.
- **Fog of war?** The planner sees only towers, units and the drone, and does not know the true spread rate.
  Learning it from what it sees cuts burned area by 14% against not learning (4 seeds, better in all 4:
  800 → 684 ha), about half the gap to perfect information (551 ha). Steering the drone to where the guesses
  disagree is no better than a patrol route (2–2 seeds). Only 4 seeds, one scenario (steady, 8 h).
- **Radio?** 43% of the box has no radio line of sight; the drone relay cuts mean message delay from 26 to
  2 min (4 seeds). Burned area is the same: units act on their last order.
- **Did you use our datasets?** Yes: they are the app's default map (terrain, weather, the 6 units, and a spread rule fitted
  on the history, ROC-AUC 0.832 on scenarios it never saw). The result numbers in this file are still from the second
  map, open data for box A in the Nilgiris. **Choose "Nilgiris open data" in the sidebar to follow this script.**
- **Can it run offline?** It is built to: no network calls outside `scripts/fetch_*`, no map tiles or CDN.
- **Limitations?** Simplified cellular model (no spotting/crowning), assumed fuel/unit parameters,
  smooth reanalysis wind, DEM includes canopy, FIRMS pixels larger than cells, synthetic parts labelled.
