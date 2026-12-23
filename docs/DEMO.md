# EmberMind: 3-minute demo script + judge Q&A

Mission 01: The Fireline, Ooty Hacks

All numbers are **SIMULATED** on the **organisers' data** (their terrain, weather, 6 units, and a spread rule fitted on their
history; grid hash `2dffc722ad4ea02e`), 10 seeds per case, from `reports/organisers/`. ASSUMED: units leave 60 minutes after the
fire starts, and one unit treats one cell per 10 minutes. Only claims those reports support are in this script.

Pitch line: *"EmberMind tracks a fire from late, noisy signals, gets ahead of it before it runs away, and adapts when the wind turns."*

Start the app a minute early (first load is slow), map "Organisers' core data", scenario `supplied_day`, seed 0.

| Time | Show | Say |
|---|---|---|
| 0:00 | Data tab (what is supplied, fitted, assumed) | *Pitch line, then:* This is your data: terrain, weather, six units. We fitted the spread rule on your 12,000 history rows and tested it on scenarios it never saw: ROC-AUC 0.83, against 0.68 for wind alone. Everything you see is a simulation |
| 0:25 | Simulation tab: baseline vs optimised, press Medium; it plays by itself | Same fire, same units, same luck. For the first hour nobody knows about the fire. Then six units race it. The nearest-fire baseline falls just behind and never catches up: 2511 hectares. Our planner gets just ahead: 41 |
| 0:50 | Results tab: comparison tables | The baseline is naive, so we also built a stronger one: nearest spreading cell, one unit per cell. In 50 runs it loses control of 14 fires, the baseline of 36, ours of none. In the runs where it copes it is nearly as good, and in 6 of 50 it beats us. If units could leave at minute zero, the baseline would beat us in 23 of 50, by a few hectares |
| 1:15 | Wind shift tab, steady @ hour 2: original vs adapted | The wind reverses and strengthens, a unit fails, a second fire starts. No restart, no new units. On average 44 more hectares burn with the adapted plan, 328 with the original. In 5 of 10 seeds the original is slightly better; adapting pays because it stops the fires that run away |
| 1:40 | Command tab: ⚡ Disrupt now | The same event live: re-planned in about 25 milliseconds, and every order has a reason |
| 1:55 | Blackout tab, CAL01, cutoff 54, "Show real fire" | Contact is lost and only late, noisy packets arrive. We estimate where the fire is: F1 0.94 for the affected area at cutoffs we never tuned on. Pink and blue are the forecast for 30 and 60 minutes. New cells are much harder: 0.19 and 0.40, and a simple growing ring scores slightly higher there. For the blind scenarios we claim no accuracy |
| 2:30 | Fog of war tab | Where we lose: when the fire secretly spreads 1.4 times faster and the planner cannot see it, all our modes lose the fire. Learning the spread rate helps by only 3% here |
| 2:45 | Replay a run id | Any run in the comparison can be replayed and checked |

**Backup video** (if the laptop or projector fails): `reports/video/steady_wind_shift.mp4`. Rebuild with
`python scripts/make_video.py`. It shows the wind shift at hour 2 on the organisers' map, seed 0, original and adapted side by
side; the end card gives the result over all 10 seeds, including the 5 the adapted plan loses. **It is made from the organisers'
data: don't publish it without their permission.** The one that may be published shows the Nilgiris map:
`long_burn_wind_shift.mp4` (`python scripts/make_video.py --map nilgiris`), wind shift at hour 12, a tie on burned area over 10 seeds. It is in the v1.1 release.

## Numbers behind the script (organisers' map, SIMULATED)
| claim | number | source |
|---|---|---|
| optimised vs baseline, 5 scenarios × 10 seeds | mean 1827 → 69 ha, median 2092 → 74; not contained within 12 h: 36 / 0 of 50; optimised worse in 0 of 50 (5 ties) | `comparison.md` |
| optimised vs `nearest_front` | mean 588 → 69 ha, median 92 → 74; not contained 14 / 0 of 50; **optimised worse in 6 of 50**, by at most 11 ha | `comparison.md` |
| other delays | 0 min: **optimised worse than the baseline in 23 of 50** (by at most 6 ha), better than `nearest_front` or equal in all 50. 30 min: worse than `nearest_front` in 15 of 50. 120 min: 250 ha, still 0 of 50 lost | `delay.md` |
| what matters in the planner | without look-ahead and firebreaks 74 ha, without risk 65, full 66: on this map choosing the right cells does most of the work, and the risk map adds nothing | `ablation.md` |
| wind shift, hour 2 | adapted vs original 328 → 44 ha (median 30 → 34); wins 4, ties 1, **loses 5 of 10** (seeds 2, 3, 4, 6, 8, by at most 36 ha); fire B reached after 21 vs 32 min; 27 vs 97 unit-minutes in danger | `wind_shift.md` |
| which part of the adaptation | the new forecast alone gives 50 ha, forecast + risk 34 (better than the full adaptation's 44) | `wind_shift.md` |
| wind shift, hour 12 | a tie, 3 vs 3 ha: fire 1 is already out in 10 of 10 seeds, only the new fire burns | `wind_shift.md` |
| fog of war (steady, 8 h) | no learning 2571 ha, patrol drone 2492, active drone 2483 (−3%); perfect information 233. The spread error falls 0.40 → 0.23 in the first hour, then drifts back to 0.47–0.51 | `fog_of_war.md` |
| radio (4 seeds) | 65% of the map has line of sight; the relay drone cuts mean message delay 5.3 → 2.4 min; burned area is the same | `comms.md` |
| Blackout (CAL01 only, held-out cutoffs 54 and 66) | affected F1 0.94, burning 0.53, new +3 0.19, new +6 0.40; growing ring 0.22 / 0.41; our Brier is best (0.0499 / 0.0723) | `blackout.md` |

## Likely questions
- **Isn't −96% too good to be true?** It is mostly the baseline falling over. After an hour the fire grows about as fast as six
  units can treat cells, so a small lead decides between about 70 and 2000 ha. That is why we show medians, the number of fires
  that got away, and a stronger rule. Against that rule the typical (median) fire is 74 vs 92 ha.
- **Why 60 minutes?** ASSUMED. We had seen that without a delay the baseline often wins, because every plan puts the fire out at once; we then fixed 60 minutes from published figures, before any run with a delay. The Forest Survey of India says it needs 60–90 minutes just to turn
  a satellite pass into an alert. `delay.md` shows 0 to 120 minutes.
- **What decides the result most?** The assumption that one unit treats one cell per 10 minutes. The files don't say. If units
  worked slower, more fires would get away under every plan; we have not measured how many.
- **Is the simulation realistic?** The spread rule reproduces your history (calibrated on scenarios it never saw), but the history
  itself is supplied, and unit behaviour is assumed. Not validated against real fires.
- **Is that real footage?** No. The ground is a real satellite photo (Sentinel-2, 22 January 2026) on real heights,
  drawn 1.6 times taller. Where it burns, the wind, the units and the numbers come from the simulation, on 100 m
  cells. Flames, smoke, trees and vehicles are drawn on top and are not to scale. The organisers' map has no photo: its ground is drawn
  from their land cover. The button "Exact cells" shows the squares the simulation computes.
- **Why Hungarian?** Optimal one-to-one unit-task matching, milliseconds per re-plan.
- **Does it learn the fire?** It tracks the fire's pace from packets in the Blackout task, where it works on CAL01. In the fog test on
  this map it does not learn the hidden spread rate well enough to save the fire. On our second map it did: −14% (4 seeds).
- **What if the model is wrong?** The planner re-plans every 10 min on the fire it sees. The Command tab's robust planner checks
  firebreaks against 12 futures and holds low-confidence ones for the commander; its benefit is not measured on this map.
- **Second map?** Nilgiris open data for box A above Pykara (choose it in the sidebar): real terrain, land cover, roads and weather, our own
  units and physics, no delay. Burned less than the baseline in all 40 runs: 17-57% less on average, depending on the scenario
  (single runs 4-75%); the other two scenarios are ties. Wind shift: −10% at hour 2 (8 of 10 seeds), a tie at hour 12.
- **How good is the fire model?** It gives a relative fire-risk ranking, not an accurate probability. On a season
  it never saw, the trees rank cells at ROC-AUC 0.87 (logistic regression 0.86, rule index 0.63). Logistic
  regression, a baseline, wins on PR-AUC (0.00065 vs 0.00053) and Brier, and the trees' Brier is slightly worse
  than always predicting the base rate. Fires are rare (36 test fire cell-days) and a FIRMS pixel covers about
  4 × 4 cells, so precision is tiny for every model. The ranking is coarse:
  on the dry-day map 82% of cells share the top value. Most fire cell-days are from 2024–2026.
- **Can it run offline?** It is built to: no network calls outside `scripts/fetch_*`, no map tiles or CDN.
- **Limitations?** Simplified cellular model (no spotting or crowning), assumed unit work rate and delay, no water, roads or
  villages in the supplied files, one calibration fire for the Blackout scores.
