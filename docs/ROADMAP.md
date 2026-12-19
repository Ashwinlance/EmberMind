# Roadmap (do in this order; plan first, build only when Lance says "build")

Order agreed 20 Dec 2026: 1 → 5 → 4 → 6, then 2 and 3 only if time is left.

| # | Task | Spec | Est. | Done |
|---|---|---|---|---|
| 1 | 12th-hour **Wind Shift** disruption + original-vs-adapted comparison | `specs/01_wind_shift_12th_hour.md` | 4 h | ☑ 20 Dec (`disrupt.py`, Wind shift tab, `reports/wind_shift.md`, 14 tests) |
| 5 | Load real data (FIRMS → `--pick-box` → rebuild); organisers' data when released | `DATASETS.md` | 1 h | ☐ |
| 4 | `run_all.py`: add wind-shift report, relay report, sample comms run | below | 20 min | ☐ |
| 6 | Freeze: Wi-Fi-off UI test, docs (methodology, limitations), package, rehearse demo | `DEMO.md` | 2 h | ☐ |
| 2 | **Data setup tab**: enter keys once → automatic FIRMS + rebuild (only if time) | `specs/02_data_setup_automation.md` | 1 h | ☐ |
| 3 | **Comms tab** in UI (feed, dead-zone map, downloads) (only if time) | `specs/03_comms_ui.md` | 45 min | ☐ |

Hard rules: tests green after every task · commit after every task · cut tasks 2 and 3 first ·
task 6 is never cut.

## Task 4 details: run_all.py
Add, after the fog-of-war block:
1. `disrupt.compare_wind_shift(grid, seeds=5, risk=risk)` → `reports/wind_shift.md` + `.csv`
   (10 seeds with the ablation take ≈ 100 s on this laptop; for `--quick` use `seeds=3, ablation=False`)
2. `comms.compare_relay(grid, seeds=4, risk=risk)` → `reports/comms.md`
3. One sample comms run saved with `Comms.save("reports/comms_demo")` (messages.csv, sitrep.md,
   after_action_report.md, cap/*.xml)
4. Re-run `compare()`: the optimised planner now has multi-fire triage, so `reports/comparison.md` changes.
Acceptance: `python run_all.py --quick` finishes < 2 min and all reports exist.
