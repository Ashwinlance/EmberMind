# Spec 10: Blackout (phase 2 of the organisers' data). BUILT 23 Dec 2026, without the brief

Sensor packets arrive late, broken and contradicting each other. At cutoffs 18, 30, 42, 54 and 66: where is the fire, and
which cells will it newly reach within 3 and 6 steps (30 and 60 minutes)?

| Step | File | In one sentence |
|---|---|---|
| 1 Clean | `fireline/packets.py` | one gate lets through only packets with `available_step <= cutoff`, before any cleaning |
| 2 Estimate and forecast | `fireline/blackout.py` | 200 simulated fires; the packets near each cell decide which fires to believe there |
| 3 Score | `fireline/blackout_score.py` | CAL01 only, tuned and held-out cutoffs apart, against simple baselines |
| 4 Export | `fireline/blackout_export.py` | the only file that knows the output format |

Run: `python run_blackout.py` (about 90 s) → `reports/organisers/blackout.md`, `blackout_scores.csv` and
`blackout_blind_predictions_PROVISIONAL.csv` (all gitignored).

## Results on CAL01 (SIMULATED fire supplied by the organisers, mean of 5 seeds)

| | Tuned cutoffs 18, 30, 42 | Held-out cutoffs 54, 66 |
|---|---|---|
| Burning now, F1 | 0.62 | 0.53 |
| Affected now, F1 | 0.88 | 0.94 (simulation without heat packets: 0.90) |
| New at +3, F1 / Brier | 0.35 / 0.0272 | 0.19 / 0.0499 |
| New at +6, F1 / Brier | 0.53 / 0.0448 | 0.40 / 0.0723 |
| No new spread, Brier at +3 / +6 | 0.0368 / 0.0739 | 0.0602 / 0.1068 |
| Growing ring, F1 at +3 / +6 | 0.29 / 0.51 | **0.22 / 0.41** |

- The chances (Brier) beat every baseline on held-out cutoffs, but as a yes/no map the simple growing ring is **slightly
  better** there. Naming the exact cells is weak: at +3 about four of five named cells are wrong.
- On the held-out cutoffs our higher chances are too confident: above about 30 % at +3 and above about 50 % at +6.
- Started from the real fire, the same forecast reaches F1 0.76 (+3) and 0.83 (+6): the weak point is knowing exactly where
  the front is, not the spread rule.
- Settings were committed (48c75ac) before the held-out cutoffs were scored and not changed afterwards. Still, it is one fire,
  and its truth file was looked at while planning. No held-out window contains a wind shift; two tuned ones do.
- **BLIND01 and BLIND02 have no truth: we claim no accuracy there.**

Tried on the tuning cutoffs and dropped: a chance-per-cell filter without particles (affected F1 0.68, it spreads too fast).
Drift removal helps only slightly; the difference is about as large as the noise between seeds.

## Assumptions, because the brief (PDF) is missing

**The task**
1. For every cell and cutoff we answer the four columns of `calibration_truth.csv`; horizons come from `checkpoints.csv`.
2. "Affected" = burning or burned out. "New" = not affected at the cutoff, affected by +3 or +6; +6 includes +3. The truth at
   the tuning cutoffs agrees with all of this.
3. A packet may be used if `available_step <= cutoff`, the cutoff step itself included.
4. Learning sensor reliability, burn time and settings from CAL01 for use on the blind fires is allowed.
5. Nobody fights these fires. The units in `resources.csv` play no part.
6. The scoring rule is unknown. We report Brier, F1, IoU, precision and recall, and chose the yes/no limits (chance of 0.35 burning,
   0.5 affected, 0.25 new at +3, 0.35 new at +6) for a good F1 on the tuning cutoffs. Another rule may need other limits.

**The fires**

7. The blind fires follow the same rules as CAL01: same terrain, fuel, spread rule, burn time (4 to 7 steps) and sensors.
8. Each fire starts at step 0 in the one cell named in `scenario_catalog.csv` and spreads only to neighbours: no second fire, no
   flying embers. (At the tuning cutoffs the real CAL01 fire is one connected area.)
9. Rock never burns. y grows to the north.
10. One wind for the whole map per step. After the cutoff the last wind holds; a later shift cannot be known.
11. Temperature and humidity in the packets are cleaned but not used: the supplied spread history has no such columns.

**The sensors**

12. `thermal_value` is heat from 0 to 1 (or 0 to 100 %). -0.35, 1.35, 1.90 and -999 are fault codes: dropped, not repaired.
13. Duplicate packets carry nothing new: the first is kept.
14. If one source reads warmer or cooler than the others in the same area for hours, that source is wrong.
15. `quality_hint` is ignored: at the tuning cutoffs wrong hot readings were as common at high as at low quality.
16. `cell_id` in a packet is right; there is no position error.

**The file**

17. Same columns, names, order and 0/1 values as `calibration_truth.csv`, then `p_burning_now`, `p_affected_now`,
    `p_new_affected_3`, `p_new_affected_6` (0 to 1, 4 decimals). One CSV for both blind scenarios, 40,960 rows, rock included.
