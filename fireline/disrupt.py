"""12th-hour challenge "THE WIND SHIFT": disrupt a RUNNING simulation and adapt without restarting.

The disruption (all at one step, applied to the live world):
  1. wind reversal (wind_from + 180) and stronger wind (x speed_factor, max 15 m/s) from now on;
  2. one unit fails: it stays where it is, keeps its logged consumption, never acts again;
  3. a second fire starts in a separate region (highest-risk cell >= 15 cells from the first fire).

Adapted response (`apply(..., adapt=True)`):
  4. predictive reassessment: new risk map for the new weather, new arrival map, "newly at risk" cells;
  5. proactive safety: units standing where fire is now predicted within 20 min pull back (normal speed);
  6. autonomy: a commander-approval planner switches to automatic;
  7. immediate re-plan (timed: replan_ms), with multi-fire triage in the planner;
  8. FLASH messages + CAP file if comms are attached.

Original vs adapted (`run_comparison`): one run up to the disruption step, then three forks that get
IDENTICAL world changes (same weather, failure, ignition, RNG state). Only the planner differs:
  - adapted  : Optimised planner with the new forecast, new risk map, multi-fire triage, pull-backs;
  - original : the same planner and unit rules, but it keeps the forecast and risk map it had before
               the disruption, learns of the failed unit only at the next 30-min SITREP (until then it
               treats that unit's target as covered), and has no multi-fire triage. It sees the real fire.
  - baseline : nearest-fire dispatch after the disruption (reference).
All results are SIMULATED.
"""
from __future__ import annotations

import copy
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.ndimage import distance_transform_edt, label as cc_label, uniform_filter

from .agents import travel
from .grid import rule_risk_index
from .render import snapshot
from .sim import BURNED, BURNING, SUPPRESSED, UNBURNED
from .strategy import STRATEGIES, Optimised, predict_arrival
from .world import World

HORIZON = 180.0      # minutes: "at risk" = predicted fire arrival within 3 h
SAFETY_MIN = 20.0    # minutes: a unit closer than this to the true predicted fire arrival is in danger
MAX_WIND = 15.0      # m/s cap after the speed-up
EIGHT = np.ones((3, 3), int)


@dataclass
class Disruption:
    at_step: int = 12                          # default: hour 2, while fire 1 is still burning (adjustable)
    reverse_wind: bool = True                  # wind_from += 180
    speed_factor: float = 1.8                  # new speed = old * factor (cap 15 m/s)
    fail_unit: str | None = "auto"             # "auto" = engine on the most valuable task; a unit id; None
    second_ignition: tuple | str | None = "auto"   # "auto" = highest-risk cell far from fire 1; (r, c); None
    min_distance: int = 15                     # cells between fire 1 and the auto second ignition
    edge_margin: int = 5                       # auto second ignition stays this far from the grid edge


def next_sitrep(step):
    """SITREPs go out every 30 min (steps divisible by 3); the original planner learns of the failure there."""
    return (step // 3 + 1) * 3


def reassess(grid, weather):
    """Risk map for the new weather: the trained model if there is one, else the weather-aware rule index."""
    from .pipeline import current_risk
    risk, _ = current_risk(grid, weather)
    return rule_risk_index(grid, weather) if risk is None else risk


def _wind_after(row, d):
    row = dict(row)
    if d.reverse_wind:
        row["wind_from"] = (float(row["wind_from"]) + 180.0) % 360
    row["wind_speed"] = min(MAX_WIND, float(row["wind_speed"]) * d.speed_factor)
    return row


def resolve(world, d: Disruption) -> dict:
    """Turn "auto" choices into a concrete unit id and ignition cell (done once, before forking)."""
    st, g = world.state, world.grid
    live = [u for u in world.units if u.kind != "drone" and not u.failed]
    fail = None
    if d.fail_unit == "auto":
        ben = getattr(world.strategy, "last", {}).get("ben")
        engines = [u for u in live if u.kind == "engine"] or live

        def task_value(u):
            t = u.task or {}
            if ben is None or "r" not in t:
                return -1.0 if t else -2.0
            return float(ben[t["r"], t["c"]])
        fail = max(engines, key=task_value) if engines else None
    elif d.fail_unit:
        fail = next((u for u in live if u.id == d.fail_unit), None)
    failed_task = None
    if fail is not None and fail.task and "r" in fail.task:
        failed_task = (fail.task["type"], int(fail.task["r"]), int(fail.task["c"]))

    ign = None
    if d.second_ignition == "auto":
        burnt = (st.fire == BURNING) | (st.fire == BURNED) | (st.fire == SUPPRESSED)
        dist = distance_transform_edt(~burnt) if burnt.any() else np.full(st.fire.shape, 1e9)
        cont = uniform_filter(g.burnable.astype(float), size=7, mode="constant") >= 0.7   # continuous fuel
        inner = np.zeros(st.fire.shape, bool)
        m = d.edge_margin
        inner[m:st.fire.shape[0] - m, m:st.fire.shape[1] - m] = True       # keep the new fire on the map
        cand = (st.fire == UNBURNED) & cont & inner & (dist >= d.min_distance)
        if cand.any():
            risk = reassess(g, _wind_after(world.weather_now, d))
            score = np.where(cand, risk, -1.0)
            ign = tuple(int(x) for x in np.unravel_index(int(np.argmax(score)), score.shape))
    elif d.second_ignition:
        ign = (int(d.second_ignition[0]), int(d.second_ignition[1]))
    return dict(fail_unit=fail.id if fail else None, failed_task=failed_task, ignition=ign)


def apply(world, d: Disruption, adapt=True, plan=None) -> dict:
    """Disrupt the LIVE world at its current step (no restart, nothing in the past is touched).
    adapt=True also runs the adapted response (steps 4-8 in the module docstring)."""
    t_start = time.perf_counter()
    st, eng = world.state, world.engine
    plan = plan or resolve(world, d)
    w_before = dict(world.weather_now)
    arr_before, _ = predict_arrival(eng, st, w_before, HORIZON)
    world.pre_disruption = dict(step=st.step, weather=w_before, risk=world.risk.copy())

    # 1. weather from this step on (past rows untouched)
    for k in range(st.step, len(world.weather)):
        world.weather[k] = _wind_after(world.weather[k], d)
    w_after = dict(world.weather_now)
    # 2. unit failure
    if plan["fail_unit"]:
        u = next(x for x in world.units if x.id == plan["fail_unit"])
        u.failed, u.task, u.path = True, None, []
    # 3. second ignition (burned areas are never restored; the new fire only adds)
    if plan["ignition"]:
        r, c = plan["ignition"]
        eng.ignite(st, np.array([r]), np.array([c]), st.t_min, eng.ros(st, w_after, noise=False))
    # 4. predictive reassessment (the world's risk map is the truth for metrics; only the adapted planner reads it)
    world.risk = reassess(world.grid, w_after)
    arr_after, _ = predict_arrival(eng, st, w_after, HORIZON)
    world.newly_at_risk = (arr_after <= HORIZON) & ~(arr_before <= HORIZON) & (st.fire == UNBURNED)
    world.arrival_after = arr_after

    ev = dict(kind="disruption", step=st.step, t_min=st.step * 10,
              wind_before=(round(w_before["wind_speed"], 1), round(w_before["wind_from"])),
              wind_after=(round(w_after["wind_speed"], 1), round(w_after["wind_from"])),
              failed_unit=plan["fail_unit"], failed_task=plan["failed_task"], ignition=plan["ignition"],
              newly_at_risk_ha=int(world.newly_at_risk.sum()), fire1_active=bool(eng.active_front(st).any()),
              contained_before=world.contained_at, pulled_back=[], autonomy_switched=False, replan_ms=None)
    world.contained_at = None                  # containment is measured again for the new situation
    world.disrupted_at = st.step
    world.events.append(ev)
    world.audit_log(actor="system", unit=plan["fail_unit"] or "-", task="disruption", cell=plan["ignition"],
                    conf=1.0, route="SYSTEM", reason="12th-hour challenge",
                    decision=f"DISRUPTION: wind {ev['wind_before'][0]} m/s from {ev['wind_before'][1]}° -> "
                             f"{ev['wind_after'][0]} m/s from {ev['wind_after'][1]}°; "
                             f"unit down: {plan['fail_unit']}; new fire at {plan['ignition']}")
    if adapt:
        # 5. proactive safety: leave cells the fire is now predicted to reach within the safety margin
        safety = getattr(world.strategy, "safety", 20.0)
        danger = (st.fire == BURNING) | ((st.fire == UNBURNED) & (arr_after < safety))
        later = np.where(np.isfinite(arr_after), arr_after, 1e9)
        for u in world.units:
            if u.kind == "drone" or u.failed or not danger[u.pos]:
                continue
            dmin, _ = travel(world.cost(u), danger, u.pos)
            safe = np.isfinite(dmin) & ~danger & (later >= safety + 30)
            if not safe.any():
                continue
            cells = np.argwhere(safe)
            r, c = (int(x) for x in cells[np.argmin(dmin[safe])])
            u.task, u.path = dict(type="retreat", r=r, c=c, reason=f"{u.id} -> pull back to ({r},{c}): fire now "
                                  f"predicted at its cell in {later[u.pos]:.0f} min"), []
            u.log["retreats"] += 1
            ev["pulled_back"].append(u.id)
            world.log_decision(u.task["reason"])
            world.audit_log(actor="system", unit=u.id, task="retreat", cell=(r, c), conf=1.0, route="SAFETY",
                            decision="pulled back before the fire arrives", reason="proactive safety")
        # 6. autonomy: no waiting for approvals during the disruption
        if getattr(world.strategy, "commander", None) == "manual":
            world.strategy.commander = "auto"
            ev["autonomy_switched"] = True
            world.audit_log(actor="system", unit="-", task="autonomy", cell=None, conf=1.0, route="AUTO",
                            decision="commander approval switched to automatic", reason="disruption")
        # 7. immediate re-plan
        if hasattr(world.strategy, "last_weather"):
            world.strategy.last_weather = None
        if hasattr(world.strategy, "_cache_step"):
            world.strategy._cache_step = -99
        t0 = time.perf_counter()
        world.strategy.plan(world)
        ev["replan_ms"] = round((time.perf_counter() - t0) * 1000, 1)
        # 8. messages up the chain of command
        cm = getattr(world, "comms", None)
        if cm is not None:
            from .comms import AUTH, CMD, FLASH
            cm.send(CMD, AUTH, "condition_change", f"WIND REVERSAL: now {ev['wind_after'][0]} m/s from "
                    f"{ev['wind_after'][1]}° (was {ev['wind_before'][0]} m/s from {ev['wind_before'][1]}°). "
                    f"{ev['newly_at_risk_ha']} ha newly at risk. Plan re-computed in {ev['replan_ms']} ms.",
                    priority=FLASH, escalation=True)
            if plan["fail_unit"]:
                cm.send(CMD, AUTH, "unit_down", f"UNIT DOWN: {plan['fail_unit']} out of service; "
                        "remaining units re-tasked.", priority=FLASH, escalation=True)
            if plan["ignition"]:
                cm.send("Watchtower", CMD, "detection_alert", f"SECOND FIRE at cell {plan['ignition']}.",
                        priority=FLASH)
                cm.send(CMD, AUTH, "escalation", f"Second fire at cell {plan['ignition']}: managing two fronts "
                        "with existing resources.", priority=FLASH, escalation=True,
                        cap=dict(event="Wildfire: second ignition", urgency="Immediate", severity="Severe",
                                 certainty="Observed", cells=np.array([plan["ignition"]])))
    ev["apply_ms"] = round((time.perf_counter() - t_start) * 1000, 1)
    return ev


def fork(world) -> World:
    """Independent copy of a running world (state, units, strategy, weather, logs, RNG); the grid is shared."""
    return copy.deepcopy(world, {id(world.grid): world.grid})


class StaleStrategy(Optimised):
    """The ORIGINAL strategy after the disruption (see module docstring). Same planner and unit rules;
    it plans with the weather and risk map from before the disruption, treats the failed unit's target as
    covered until the next SITREP, and has no multi-fire triage. It sees the real fire.
    The flags switch single parts of the adaptation back on, for the ablation (which part matters)."""
    name = "original"

    def __init__(self, weather, risk, blind_until=None, blind_cells=(), fresh_weather=False, fresh_risk=False,
                 multi_front=False, **kw):
        super().__init__(multi_front=multi_front, **kw)
        self.frozen_weather, self.frozen_risk = dict(weather), risk.copy()
        self.blind_until, self.blind_cells = blind_until, set(blind_cells)
        self.fresh_weather, self.fresh_risk = fresh_weather, fresh_risk

    def plan(self, world):
        real_w, real_risk = world.weather, world.risk
        if not self.fresh_weather:
            world.weather = [self.frozen_weather] * len(real_w)
        if not self.fresh_risk:
            world.risk = self.frozen_risk
        blind = self.blind_until is not None and world.state.step < self.blind_until
        self.blocked_targets = self.blind_cells if blind else set()
        try:
            return super().plan(world)
        finally:
            world.weather, world.risk = real_w, real_risk


def _fire_b(st, ign):
    """Cells of the second fire: the burnt area connected to the second ignition cell."""
    if ign is None:
        return np.zeros(st.fire.shape, bool)
    burnt = (st.fire == BURNING) | (st.fire == BURNED) | (st.fire == SUPPRESSED)
    lab, _ = cc_label(burnt, structure=EIGHT)
    k = lab[ign]
    return (lab == k) if k else np.zeros(st.fire.shape, bool)


def _near(units, mask, cells=1):
    pts = np.argwhere(mask)
    if not len(pts):
        return False
    return any(np.abs(pts - np.array(u.pos)).max(1).min() <= cells for u in units)


def _run_after(w, ign, record):
    """Run a fork to the end and track coordination: fronts, cover of every front, time to fire B."""
    at = w.state.step
    tr = dict(fronts=[], covered=[], first_at_b=None, all_tasked=None, danger_unit_min=0)
    frames = [snapshot(w)] if record else []
    while not w.done():
        w.tick()
        st = w.state
        live = [u for u in w.units if u.kind != "drone" and not u.failed]
        lab, n = cc_label(st.fire == BURNING, structure=EIGHT)
        tr["fronts"].append(n)
        for k in range(1, n + 1):          # a fire counts as covered if a unit is within 3 cells of it
            tr["covered"].append(_near(live, lab == k, 3))
        # safety: unit-minutes inside the TRUE 20-min danger zone (true weather, not the planner's belief)
        arr, _ = predict_arrival(w.engine, st, w.weather_now, SAFETY_MIN)
        tr["danger_unit_min"] += 10 * sum(1 for u in live if np.isfinite(arr[u.pos]) and arr[u.pos] < SAFETY_MIN)
        if tr["first_at_b"] is None and _near(live, _fire_b(st, ign), 1):
            tr["first_at_b"] = (st.step - at) * 10
        if tr["all_tasked"] is None and all(u.task or u.cooldown for u in live):
            tr["all_tasked"] = st.step - at
        if record:
            frames.append(snapshot(w))
    return tr, frames


def _log_sum(units, key):
    return sum(u.log[key] for u in units)


# ablation: the original planner with single parts of the adaptation switched back on
ABLATION = {"original + new forecast": dict(fresh_weather=True),
            "original + forecast + risk": dict(fresh_weather=True, fresh_risk=True),
            "original + forecast + triage": dict(fresh_weather=True, multi_front=True),
            "original + triage": dict(multi_front=True)}


def run_comparison(grid, scenario="steady", seed=0, d: Disruption | None = None, steps=144, risk=None,
                   record=False, variants=None, refs=("baseline",)) -> dict:
    """Run to d.at_step with the optimised planner, then fork into original / adapted / baseline (and any
    ablation `variants`) under identical disruption conditions. Returns metrics per fork (+ frames)."""
    d = d or Disruption()
    w = World(grid, scenario, "optimised", seed=seed, steps=steps, risk=risk)
    prefix = [snapshot(w)] if record else []
    while w.state.step < d.at_step:        # keeps stepping even if fire 1 is already out
        w.tick()
        if record:
            prefix.append(snapshot(w))
    plan = resolve(w, d)
    fire1_active = bool(w.engine.active_front(w.state).any())
    burned0 = w.burned_ha()
    logs0 = {k: _log_sum(w.units, k) for k in ("water_l", "cells", "dist_m", "active", "retreats")}
    runs = {}
    variants = variants or {}
    for name in ("original", "adapted", *refs, *variants):
        f = fork(w)
        ev = apply(f, d, adapt=(name == "adapted"), plan=plan)
        if name == "original" or name in variants:
            pre = f.pre_disruption
            blind = [plan["failed_task"][1:]] if plan["failed_task"] else []
            s = StaleStrategy(pre["weather"], pre["risk"], blind_until=next_sitrep(d.at_step), blind_cells=blind,
                              **variants.get(name, {}))
            s.replans, s.last_weather = w.strategy.replans, dict(pre["weather"])
            f.strategy = s
        elif name in refs:
            f.strategy = STRATEGIES[name]()
        f.strategy.name = name
        tr, frames = _run_after(f, plan["ignition"], record)
        hr = f.risk >= np.quantile(f.risk[grid.burnable], 0.8)
        fs = f.state.fire
        burnt = (fs == BURNING) | (fs == BURNED) | (fs == SUPPRESSED)
        m = dict(strategy=name, additional_burned_ha=f.burned_ha() - burned0, burned_ha=f.burned_ha(),
                 high_risk_burned_ha=int((burnt & hr).sum()),
                 contained_after_min=(f.contained_at - d.at_step * 10) if f.contained_at is not None else np.nan,
                 first_unit_at_fire_b_min=tr["first_at_b"] if tr["first_at_b"] is not None else np.nan,
                 front_cover_pct=round(100 * np.mean(tr["covered"]), 1) if tr["covered"] else np.nan,
                 max_fronts=max(tr["fronts"]) if tr["fronts"] else 0,
                 steps_to_all_tasked=tr["all_tasked"] if tr["all_tasked"] is not None else np.nan,
                 water_l_after=_log_sum(f.units, "water_l") - logs0["water_l"],
                 cells_after=_log_sum(f.units, "cells") - logs0["cells"],
                 travel_km_after=(_log_sum(f.units, "dist_m") - logs0["dist_m"]) / 1000,
                 unit_h_after=(_log_sum(f.units, "active") - logs0["active"]) / 6,
                 # forced retreats = units caught by fire (proactive pull-backs at the disruption excluded)
                 forced_retreats=_log_sum(f.units, "retreats") - logs0["retreats"] - len(ev["pulled_back"]),
                 danger_unit_min=tr["danger_unit_min"],
                 replan_ms=ev["replan_ms"], newly_at_risk_ha=ev["newly_at_risk_ha"],
                 manual_actions=sum(1 for a in f.audit if a.get("actor") == "commander" and a["step"] >= d.at_step),
                 end_step=f.state.step)
        runs[name] = dict(metrics=m, event=ev, frames=frames, world=f)
    return dict(scenario=scenario if isinstance(scenario, str) else "custom", seed=seed, disruption=d, plan=plan,
                fire1_active=fire1_active, burned_at_disruption=burned0, prefix_frames=prefix, runs=runs)


CASES = (("steady", 12), ("long_burn", 72))     # hour 2 while fire 1 burns; hour 12 on the long-burning fire


def _seed_rows(grid, sc, at, s, steps, risk, ablation):
    """All strategies of one seed of one case, one row each."""
    res = run_comparison(grid, sc, s, Disruption(at_step=at), steps=steps, risk=risk, variants=ABLATION if ablation else None,
                         refs=("baseline", "nearest_front") if grid.units else ("baseline",))
    return [dict(case=f"{sc} @ hour {at / 6:g}", scenario=sc, at_step=at, seed=s, fire1_active=res["fire1_active"],
                 failed_unit=res["plan"]["fail_unit"], ignition=str(res["plan"]["ignition"]), **r["metrics"])
            for r in [*res["runs"].values()]]


def compare_wind_shift(grid, seeds=5, cases=CASES, risk=None, out_dir="reports", steps=144, ablation=True, workers=1):
    """Seeds x cases, original vs adapted vs baseline (+ ablation variants) after the same disruption
    -> reports/wind_shift.md and reports/wind_shift.csv"""
    import pandas as pd
    from .evaluate import run_many
    jobs = [(grid, sc, at, s, steps, risk, ablation) for sc, at in cases for s in range(seeds)]
    df = pd.DataFrame([row for rows in run_many(_seed_rows, jobs, workers) for row in rows])
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / "wind_shift.csv", index=False)
    (out / "wind_shift.md").write_text(wind_shift_markdown(df, grid, seeds), encoding="utf-8")
    return df


def _paired(g, a, b, col="additional_burned_ha"):
    x = g[g.strategy == a].set_index("seed")[col]
    y = g[g.strategy == b].set_index("seed")[col]
    diff = x - y
    return x, y, diff


def long_burn_setup(grid, n_active, n):
    """One line, built from the scenario actually used on this grid, so it stays right after re-tuning."""
    from .world import scenario_for, start_cell
    sc = scenario_for(grid, "long_burn")
    r, c = start_cell(grid, sc)
    ro = dict(dict(n_engines=3, n_crews=3), **sc.get("roster", {}))
    force = f"only {ro['n_engines']} engine{'s' * (ro['n_engines'] != 1)} + {ro['n_crews']} crew{'s' * (ro['n_crews'] != 1)}"
    if grid.units:
        force = f"the {len(grid.units)} supplied units"
    km = 0.1 * float(np.hypot(r - grid.base[0], c - grid.base[1]))
    return (f"Setup: `long_burn` is {'the supplied start' if grid.units else 'a remote fire'} at row {r}, col {c} ({grid.veg_names[int(grid.veg[r, c])].lower()}, "
            f"{km:.1f} km from the base), wind {sc['wind_speed']:g} m/s from {sc['wind_from']:g}°, {force}, "
            + ("the same fire as `steady`, left to run to hour 12 " if grid.units else "chosen so fire 1 is still burning at hour 12 ")
            + f"(still burning in {n_active}/{n} seeds). At the disruption the run is copied, so original and adapted face "
            "identical conditions: same fire, weather, failed unit, second fire and random numbers.")


def wind_shift_markdown(df, grid, seeds):
    d = Disruption()
    L = ["# 12th-hour challenge: THE WIND SHIFT (SIMULATED results)", "",
         f"Grid `{grid.name}` (data hash `{grid.data_hash()}`), {seeds} seeds per case. Each run goes to the "
         "disruption step with the optimised planner, then forks into three copies that get **identical** "
         "disruption conditions (same weather, failed unit, second ignition, RNG state). No restart: the "
         "simulation state, burned area and consumption so far are kept.", "",
         f"**Disruption:** wind reverses (+180°) and speeds up ×{d.speed_factor} (max {MAX_WIND:g} m/s); the "
         f"{'unit' if grid.units else 'engine'} on the most valuable task fails; a second fire starts at the highest-risk cell at least "
         f"{d.min_distance} cells from fire 1.", "",
         "**Strategies after the disruption:**",
         "- **adapted**: new forecast, re-assessed risk map, multi-fire triage, proactive pull-backs, immediate re-plan.",
         "- **original**: same planner and unit rules, sees the real fire, but keeps the forecast and risk map "
         "from before the disruption, learns of the failed unit at the next 30-min SITREP, no multi-fire triage. "
         "Both re-plan every 10 min, so the gain comes from the forecast, risk, triage and failure handling, "
         "not from re-planning more often.",
         "- **baseline**: nearest-fire dispatch (reference).",
         *(["- **nearest_front**: nearest cell the fire can still spread from, one unit per cell (stronger simple reference)."]
           if "nearest_front" in set(df.strategy) else []), ""]
    for case, g in df.groupby("case", sort=False):
        ad = g[g.strategy == "adapted"]
        L += [f"## {case}", ""]
        if g["scenario"].iloc[0] == "long_burn":
            L += [long_burn_setup(grid, int(ad["fire1_active"].sum()), len(ad)), ""]
        L += [
              f"Fire 1 still active at the disruption in {int(ad['fire1_active'].sum())}/{len(ad)} seeds. "
              f"Newly at risk after the shift: {ad['newly_at_risk_ha'].mean():.0f} ha (mean). "
              f"Adapted re-plan: {ad['replan_ms'].mean():.0f} ms mean, {ad['replan_ms'].max():.0f} ms max. "
              f"Manual actions after the disruption: {int(g['manual_actions'].sum())}.", "",
              "| strategy | additional burned ha | contained after (min) | first unit at fire B (min) | "
              f"fronts covered % | {'cells treated' if grid.units else 'water L'} | travel km | unit-hours | forced retreats | unit-min in danger |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for name in ("original", "adapted", "baseline", "nearest_front"):
            h = g[g.strategy == name]
            if h.empty:
                continue

            def ms(col, fmt="{:.0f}"):
                v = h[col].dropna()
                if v.empty:
                    return "n/a"
                s = fmt.format(v.mean()) + (" ± " + fmt.format(v.std()) if len(v) > 1 else "")
                return s + (f" ({len(v)}/{len(h)} seeds)" if len(v) < len(h) else "")
            L.append(f"| {name} | {ms('additional_burned_ha')} | {ms('contained_after_min')} | "
                     f"{ms('first_unit_at_fire_b_min')} | {ms('front_cover_pct')} | {ms('cells_after' if grid.units else 'water_l_after')} | "
                     f"{ms('travel_km_after', '{:.1f}')} | {ms('unit_h_after', '{:.1f}')} | "
                     f"{ms('forced_retreats', '{:.1f}')} | {ms('danger_unit_min')} |")
        L += ["", "| comparison (paired by seed) | additional burned ha, mean | change | median | win rate | losing seeds |",
              "|---|---|---|---|---|---|"]
        for a, b in (("adapted", "original"), ("adapted", "baseline"), ("adapted", "nearest_front")):
            x, y, diff = _paired(g, a, b)
            if x.empty or y.empty:
                continue
            pct = 100 * diff.mean() / max(y.mean(), 1e-9)
            losses = [f"{s} ({x[s]:.0f} vs {y[s]:.0f})" for s in diff[diff > 0].index]
            L.append(f"| {a} vs {b} | {y.mean():.0f} → {x.mean():.0f} | {pct:+.0f}% | {y.median():.0f} → {x.median():.0f} | "
                     f"{(diff < 0).mean() * 100:.0f}% (ties {(diff == 0).mean() * 100:.0f}%) | "
                     f"{', '.join(losses) if losses else 'none'} |")
        L.append("")
    abl = [n for n in ABLATION if n in set(df.strategy)]
    if abl:
        order = ["original", *abl, "adapted"]
        L += ["## Which part of the adaptation matters (ablation)", "",
              "The original planner with single parts of the adaptation switched back on. Same seeds, same "
              "disruption. Mean additional burned ha (lower is better) and unit-minutes inside the true "
              "20-min danger zone.", "",
              "| variant | " + " | ".join(f"{c} burned ha | {c} danger min" for c in df["case"].unique()) + " |",
              "|---" * (1 + 2 * df["case"].nunique()) + "|"]
        for name in order:
            cells = []
            for c in df["case"].unique():
                h = df[(df.case == c) & (df.strategy == name)]
                cells += [f"{h['additional_burned_ha'].mean():.0f}", f"{h['danger_unit_min'].mean():.0f}"]
            L.append(f"| {name} | " + " | ".join(cells) + " |")
        L += ["", "`adapted` also gets proactive pull-backs and knows about the failed unit at once.", ""]
    L += ["## Brief evaluation parameters → evidence", "",
          "| parameter | evidence above |", "|---|---|",
          "| Adaptability | spread turns with the reversed wind (tested); re-plan at the disruption step |",
          "| Replanning efficiency | adapted re-plan ms; steps until every live unit has a task (CSV) |",
          "| Containment effectiveness | additional burned ha after the disruption (main number) |",
          "| Resource efficiency | water, travel km and unit-hours after the disruption |",
          "| Safety | forced retreats (units caught by fire); unit-minutes inside the true 20-min danger zone |",
          "| Coordination (simultaneous fronts) | first unit at fire B; % of fire-steps with a unit within 300 m |",
          "| System resilience | no restart; burned area never decreases; consumption kept; failed unit never "
          "reused; no new units; no teleporting (all tested) |",
          "| Autonomous intelligence | manual actions after the disruption = 0 |", "",
          "Label: SIMULATED result from a simplified model, not an operational forecast. "
          "Fuel and unit parameters are assumed."]
    return "\n".join(L)
