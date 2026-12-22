# Hackathon brief (source of truth)

## Mission 01: THE FIRELINE (Autonomous Wildfire Simulation & Containment Intelligence)
Domains: AI · geospatial intelligence · autonomous systems · disaster management.

**Build:** an intelligent wildfire simulation and decision-support platform that models, predicts and
visualises wildfire spread across complex terrain, integrating physics-based simulation, predictive AI,
multi-agent coordination and resource optimisation; process the provided multi-source datasets; evaluate
intervention strategies against baselines with measurable improvements (spread, containment time,
resource consumption).

| # | Technical requirement | Fireline module | Status |
|---|---|---|---|
| T1 | Data preprocessing & integration (missing, duplicates, units, formats, features, spatio-temporal) | `preprocess.py`, `opendata.py` | ✅ |
| T2 | Predictive intelligence (ignition probability, propagation, vulnerable regions) | `model.py`, `belief.py` ensemble | ✅ (trained on real FIRMS fires; output used as a relative ranking, not a probability) |
| T3 | Physics-based simulation (elevation, slope, vegetation density, moisture, wind, weather) | `sim.py` | ✅ |
| T4 | Multi-agent coordination (movement, capacity, cooldown) | `agents.py` | ✅ |
| T5 | Resource optimisation (prioritise high-risk, allocate limited resources) | `strategy.py` | ✅ |
| T6 | Interactive visualisation | `app.py` | ✅ (Comms + Data setup tabs pending) |
| T7 | Performance evaluation (baseline vs optimised, identical initial conditions) | `evaluate.py` | ✅ |

Constraints: 64 × 64 grid · 100 m cells · 10-minute interval · limited resources · **mandatory use of
core datasets** (supplementary optional) · core simulation works **without internet** · software only.

Evaluation: data quality & preprocessing · predictive model performance & validation · simulation
accuracy & consistency · allocation & coordination efficiency · total burned area & containment time ·
resource consumption & unit travel distance · adaptability to changing conditions · functional
implementation & technical understanding.

Deliverables: functional platform · reproducible data + model pipeline · interactive interface ·
quantitative baseline vs optimised comparison · source code + documentation (methods, assumptions, limitations).

## 12th-hour challenge: PS 01 "THE WIND SHIFT" (mandatory, integrate into the same platform)
Twelve hours into the mission: sudden **wind reversal**, **increased wind speed**, **one unit fails**,
a **secondary ignition** in a separate region, **remaining resources** must manage multiple fronts.
Adapt **without restarting** the simulation.

Mandatory: dynamic simulation adaptation (keep state) · predictive reassessment (ignition probability,
propagation, vulnerable regions) · autonomous resource reallocation (respect movement/capacity/cooldown) ·
multi-fire management · dynamic strategy optimisation · real-time visualisation (environment changes,
revised risk zones, new ignition, unit movements) · **performance comparison: original strategy vs
dynamically adapted strategy under identical disruption conditions**.

Constraints: no restart · burned areas cannot be restored · existing resource consumption preserved ·
failed units cannot be reused · no additional resources · no teleporting or bypassing constraints ·
integrated into the existing platform.

Evaluation: adaptability · replanning efficiency (time to revised strategy) · containment effectiveness
(additional burned area after disruption) · resource efficiency · coordination (simultaneous fronts) ·
system resilience (continuity, consistency) · autonomous intelligence (no manual intervention).

Full spec: `docs/specs/01_wind_shift_12th_hour.md`.
