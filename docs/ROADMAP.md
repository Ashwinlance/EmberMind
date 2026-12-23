# Roadmap (do in this order; plan first, build only when Lance says "build")

Order agreed 20 Dec 2026: 1 → 5 (task 4 folded in) → 7 → 6. No deadline pressure since 21 Dec: the hour-20 hard stop and 13:00 freeze are dropped (Lance). Tasks 2 and 3 are skipped (Lance, 20 Dec).
Task 7 approved: build order 3D core in Wind shift → video (real-map run) → KPI header + palette →
Play/cameras/3D in other tabs → remaining layers.

| # | Task | Spec | Est. | Done |
|---|---|---|---|---|
| 1 | 12th-hour **Wind Shift** disruption + original-vs-adapted comparison | `specs/01_wind_shift_12th_hour.md` | 4 h | ☑ 20 Dec (`disrupt.py`, Wind shift tab, `reports/wind_shift.md`, 14 tests) |
| 5 | Load real data (FIRMS → `--pick-box` → rebuild); organisers' data when released | `DATASETS.md` | 1 h | ☑ 21 Dec (box A, model trained on 232 real fire cell-days, scenarios tuned, all reports regenerated; synthetic set kept in `reports/synthetic/`) |
| 4 | `run_all.py`: add wind-shift report, relay report, sample comms run (built with task 5) | below | 20 min | ☑ 21 Dec |
| 7 | **Graphics**: 3D terrain view, 2D polish, backup video (approved, after task 5) | `specs/07_graphics.md` | 5 h | ☑ 22 Dec (all 5 steps; `render3d.py`, `scripts/make_video.py`, 13 render + 1 video tests) |
| 8 | **Realistic 3D view** (asked for and approved by Lance, 22 Dec, "Full realistic 3D") | `specs/08_realistic_view.md` | 1 h | ☑ 22 Dec (`realistic.py`, `scene3d/scene.js`, `fetch_satellite.py`, video re-filmed, 9 tests) |
| 9 | **Graphics upgrade**, 3D and 2D (asked for by Lance, "Build it") | `specs/09_graphics_upgrade.md` | 2 h | ☑ 23 Dec (`paint.py`, new scene, Quality button, 11 tests; the video is re-filmed in phase 3) |
| 10 | **Realistic look**, drone (3D) and satellite (2D) view, in every map tab, with six fixes (approved by Lance, 23 Dec) | `../static/look/CREDITS.md` | 2 h | ☑ 23 Dec (`scene3d/drone.js`, `look_scene.js`, `blackout_view.py`, Blackout tab). **Graphics frozen: only bug fixes** |
| 6 | Final pass: Wi-Fi-off UI test, docs (methodology, limitations), package, rehearse demo | `DEMO.md` | 2 h | ☑ 22 Dec (Wi-Fi-off UI test 34 of 34 on the unzipped package; clicks rehearsed by script, not yet spoken aloud) |
| 2 | ~~Data setup tab~~: skipped (keys.env + scripts instead) | `specs/02_data_setup_automation.md` | 1 h | skipped |
| 3 | ~~Comms tab in UI~~: skipped (reports/comms.md + comms_demo/ instead) | `specs/03_comms_ui.md` | 45 min | skipped |

## Organisers' data (arrived 22 Dec 2026; each phase needs Lance's "build")
| Phase | What | Done |
|---|---|---|
| 1 | Core data as the default map, Nilgiris second; cleaning, direction check, 6 supplied units, fitted spread | ☑ 22 Dec (`organisers.py`, 17 tests) |
| 2 | Blackout: burning and affected cells at 5 cutoffs, +3 and +6 forecasts, no leakage | ☑ 23 Dec (`specs/10_blackout.md`, 26 tests), built without the PDF: assumptions listed there, export format provisional |
| 3 | Rerun every report on the organisers' map; replace the numbers in the app, README, DEMO and video | ☑ 23 Dec: 60 min delay (ASSUMED), stronger reference `nearest_front`, `delay.md`, every report and document, video (`tests/test_delay.py`, 8 tests) |
| 4 | `SUBMISSION.md`, slides, video; then file list → OK → push → fresh clone | ☑ 23 Dec: text, 8 slides, video, history scan, push; a fresh GitHub clone passes its tests, `run_all.py --quick` and all 9 app tabs |

Hard rules: tests green after every task · commit after every task.

## Task 4 details: run_all.py
Add, after the fog-of-war block:
1. `disrupt.compare_wind_shift(grid, seeds=5, risk=risk)` → `reports/wind_shift.md` + `.csv`
   (10 seeds with the ablation take ≈ 100 s on this laptop; for `--quick` use `seeds=3, ablation=False`)
2. `comms.compare_relay(grid, seeds=4, risk=risk)` → `reports/comms.md`
3. One sample comms run saved with `Comms.save("reports/comms_demo")` (messages.csv, sitrep.md,
   after_action_report.md, cap/*.xml)
4. Re-run `compare()`: the optimised planner now has multi-fire triage, so `reports/comparison.md` changes.
Acceptance: `python run_all.py --quick` finishes < 2 min and all reports exist.
