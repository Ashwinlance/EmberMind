# 3-minute demo script + judge Q&A

All numbers are **SIMULATED** on box A (Pykara–Pine Forest–Kadasholai, real terrain, land cover, roads, weather
and fire history; fuel and unit parameters assumed), 10 seeds per case, from `reports/` (grid hash
`702cd385b21f8d36`). Only claims those reports support are in this script.

Pitch line: *"Fireline learns how a fire behaves while fighting it, adapts when the wind turns, and keeps crews
out of danger, tested on real Nilgiris terrain."*

Opening numbers, in this order: optimised vs baseline (Results tab); the hour-2 wind-shift win; the hour-12
safety trade-off; the real-fire model.

| Time | Show | Say |
|---|---|---|
| 0:00 | Data tab (REAL/ASSUMED table) | Box A above Pykara: real terrain, land cover, roads, weather and 237 satellite fire cell-days. Fuel and unit parameters are assumed, and labelled so. Everything you see is a simulation |
| 0:20 | Simulation tab: KPI header, baseline vs optimised side by side, 3D, Play | Same fire, same seed, same units. The optimised planner looks 3 h ahead and assigns units with the Hungarian method; every decision has a reason. Here: 148 ha vs 371 ha |
| 0:50 | Results tab: comparison table and box plot | Burned less than the baseline in all 40 runs: 17–57% less on average, depending on the scenario (single runs 4–75%). Per scenario: −57% steady, −39% wind shift, −27% long burn, −17% strong wind, no losing seed. The 40 runs are the four scenarios where the fire lasts; the other two are ties, as any plan contains those fires in 20–40 min. Without the look-ahead the planner is worse than the baseline (556 vs 283 ha), so the look-ahead does the work |
| 1:20 | Command tab: ⚡ Disrupt now | Wind reverses and strengthens, an engine fails, a second fire starts. No restart: same run, nothing reset, no new units. Re-planned at once (the banner shows the ms). Purple = newly at risk |
| 1:40 | Wind shift tab, steady @ hour 2: original vs adapted | Both copies get identical conditions. Adapted burns 10% less (1416 → 1271 ha), wins 8/10 seeds and reaches fire B 27 min sooner. It loses seeds 1 and 2, and we show them. Against the baseline: −28%, 10/10 |
| 2:05 | Results tab: wind-shift bars, long_burn @ hour 12 | At hour 12 it is a tie on burned area (1273 → 1268 ha; adapted better in 6 seeds, worse in 4). The benefit is safety: a third fewer unit-minutes in danger than "original + new forecast" (77 vs 113). That variant burns 6% less (1187 vs 1268 ha), and we show it |
| 2:30 | Model tab | The risk map is trained on real FIRMS fire detections in this box. On the unseen 2026 season it ranks fire cells at ROC-AUC 0.87 vs 0.63 for the rule index. It ranks cells; its probabilities are no sharper than the base rate, so we don't use them as probabilities |
| 2:50 | Replay a run id | Any number on screen can be re-run from its manifest and checked |

**Backup video** (if the laptop or projector fails): `reports/video/long_burn_wind_shift.mp4`, 39 s, 1280 × 720,
with `reports/video/poster.png`. Rebuild with `python scripts/make_video.py` (≈5 min). It is the long_burn run
on box A, seed 0: orbit, hours 0–12, the disruption, the adapted response next to the original's numbers, and an
end card. The card shows seed 0 (adapted 32 ha better) and says that over 10 seeds it is a tie, 6 better and 4 worse.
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
| ignition model, 2026 test season | ROC-AUC: trees 0.870, logistic 0.856, rule index 0.634, prevalence 0.500. PR-AUC: logistic 0.00065 (best: a baseline wins), trees 0.00053, rule index 0.00008, prevalence 0.00006. Brier: the trees (6.223e-05) are slightly worse than always predicting the base rate (6.213e-05); logistic is level with it. 36 fire cell-days in 579,387 | `reports/model_metrics.md` |

## Likely questions
- **Is the simulation realistic?** Physics terms (Rothermel moisture damping, exponential wind and slope),
  9 behaviour tests; real terrain, land cover and weather; fuel and unit coefficients assumed and documented.
  Not validated against real fire perimeters.
- **Why Hungarian?** Optimal one-to-one unit-task matching, milliseconds per re-plan.
- **Why does the adaptation not win at hour 12?** It doesn't: it's a tie on burned area. Two large fires against
  2 engines and 1 crew, so no plan changes much (even vs the baseline only −3%). What the full adaptation buys
  is a third fewer unit-minutes in danger than "original + new forecast" (77 vs 113), for 7% more burned area.
- **How good is the fire model?** It ranks cells well on a season it never saw (0.87 vs 0.63 for the rule
  index), but fires are rare (36 test cell-days) and a FIRMS pixel covers about 4 × 4 cells, so precision is
  tiny and the probabilities are not calibrated beyond the base rate. Most fire cell-days are from 2024–2026.
- **What if the model is wrong?** The planner re-plans every 10 min on the fire it sees. The Command tab's
  robust planner checks firebreaks against 12 futures and holds low-confidence ones for the commander; we have
  not measured its benefit on box A, so we make no claim for it.
- **Fog of war?** The planner sees only towers, units and the drone, and does not know the true spread rate.
  Learning it from what it sees cuts burned area by 14% against not learning (4 seeds, better in all 4:
  800 → 684 ha), about half the gap to perfect information (551 ha). Steering the drone to where the guesses
  disagree is no better than a patrol route (2–2 seeds). Only 4 seeds, one scenario (steady, 8 h).
- **Radio?** 43% of the box has no radio line of sight; the drone relay cuts mean message delay from 26 to
  2 min (4 seeds). Burned area is the same: units act on their last order.
- **Did you use our datasets?** Core data has priority in the pipeline; open data is supplementary and labelled.
- **Can it run offline?** It is built to: no network calls outside `scripts/fetch_*`, no map tiles or CDN.
  The Wi-Fi-off run of the whole UI is the final-pass check (task 6).
- **Limitations?** Simplified cellular model (no spotting/crowning), assumed fuel/unit parameters,
  smooth reanalysis wind, DEM includes canopy, FIRMS pixels larger than cells, synthetic parts labelled.
