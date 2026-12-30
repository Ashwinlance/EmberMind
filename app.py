"""EmberMind UI. Run:  streamlit run app.py   (works with Wi-Fi off: no CDN, no map tiles)."""
import json
import time

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from fireline.agents import roster_for
from fireline.belief import FogWorld
from fireline.disrupt import Disruption, apply as disrupt_apply, run_comparison
from fireline.grid import GridStack
from fireline.pipeline import MAPS, built_maps, current_grid, grid_path, reports_dir, risk_map
from fireline.sim import BURNED, BURNING, SUPPRESSED
from fireline.comms import radio_coverage
from fireline.blackout_score import NAMES, TUNED
from fireline.blackout_view import available, glow, moment
from fireline.realistic import ground, scene_data, show_scene
from fireline.render import (PALETTE, UNIT_STYLE, arrival_layer, base_rgb, fire_labels, frame_rgb, kpis, layer_for,
                             blackout_legend, legend_html, snapshot, template, trail_xy)
from fireline.render3d import CAMERA_NAMES, animate_3d, terrain_figure, view_3d
from fireline.strategy import Robust
from fireline.world import World, scenario_for, scenario_names

st.set_page_config(page_title="EmberMind", layout="wide")
st.markdown("<div style='background:#7a1f00;color:white;padding:6px 12px;border-radius:6px;font-weight:600'>"
            "SIMULATION: simplified physics model, not an operational forecast. "
            "Units are simulated agents; nothing is dispatched.</div>", unsafe_allow_html=True)
st.title("🔥 EmberMind: wildfire simulation & containment intelligence")
st.caption("Mission 01: The Fireline, Ooty Hacks")


BY_MAP = {GridStack: GridStack.data_hash}      # every cache below is kept per map, so two maps never mix


@st.cache_resource
def load_grid(name, built):            # `built`: when the file was written, so a rebuilt map is read again
    return current_grid(name)


@st.cache_resource(hash_funcs=BY_MAP)
def load_risk(g):
    return risk_map(g)


@st.cache_resource(hash_funcs=BY_MAP)
def terrain_3d(g):
    return terrain_figure(g)       # mesh built once per grid; each step only recolours it


@st.cache_resource(hash_funcs=BY_MAP)
def realistic_ground(g):
    return ground(g)               # heights, land cover and satellite photo (if this map has one), prepared once


map_name = st.sidebar.selectbox("Map", built_maps(), format_func=MAPS.get, key="map",
                                help="Run `python run_all.py` to build the maps whose data is on this computer.")
REPORTS = reports_dir(map_name)                 # each map has its own reports
_p = grid_path(map_name)
grid = load_grid(map_name, _p.stat().st_mtime if _p.exists() else 0)
risk, prob_pack = load_risk(grid)
BASE = base_rgb(grid)
TEMPLATE = template(getattr(st.context.theme, "type", None))     # fireline_light / fireline_dark


def show(container, fig, **kw):
    """Every Plotly chart: our light/dark template (Streamlit's own theme off so the palette stays exact)."""
    fig.update_layout(template=TEMPLATE)
    container.plotly_chart(fig, theme=None, **{"width": "stretch", **kw})


VIEWS = ["Realistic 3D", "Realistic 2D", "3D cells", "2D cells"]


def view_controls(key, play=True, views=VIEWS):
    """View switch -> (view, camera, height exaggeration, play in the browser). The last three are for "3D cells" only:
    the realistic views have their own Play, time slider, cameras, Smoke and "Exact cells" buttons inside the picture."""
    v = st.columns([1.9, 1.1, 1.4, 1.1])
    view = v[0].radio("View", views, horizontal=True, key=f"{key}_view",
                      help="Same simulation in every view. Realistic 3D: like drone footage. Realistic 2D: like a satellite "
                           "photo. Both have an \"Exact cells\" button. The two cells views use plain colours and also "
                           "show values when you point at them.")
    if view != "3D cells":
        return view, "oblique", 2.5, False
    cam = v[1].selectbox("Camera", CAMERA_NAMES, key=f"{key}_cam")
    exag = v[2].slider("3D height exaggeration", 1.0, 4.0, 2.5, 0.5, key=f"{key}_exag")
    anim = v[3].toggle("▶ Play in the browser", key=f"{key}_anim",
                       help="All steps are sent once; Play/Pause and the slider run in your browser") if play else False
    return view, cam, exag, anim


def realistic(key, view, runs, titles, layer=None, ignition=None, **kw):
    """The realistic picture of one to three runs, side by side."""
    show_scene(scene_data(realistic_ground(grid), runs, titles, layer, ignition, flat=view == "Realistic 2D", **kw), key=key)


@st.cache_resource(hash_funcs=BY_MAP)
def dead_zones(g):
    return np.where(radio_coverage(g), 0.0, 0.6)       # 0.6 on cells with no radio line of sight


def pick_layer(container, key, options, horizontal=True, extra=None):
    """Colour-layer selector shared by the tabs -> (layer, legend text). A layer is a 0-1 array, None, or a
    function of the frame (the planner's predicted arrival changes every step)."""
    name = container.radio("Colour layer", options, horizontal=horizontal, key=key)
    if extra and name in extra:
        return extra[name]
    if name.startswith("fire risk"):
        return risk, "relative fire-risk ranking, not a probability " + (
            "(model blended with the rule index)" if prob_pack else "(rule-based index, no trained model on this map)")
    if name.startswith("predicted arrival"):
        return arrival_layer, "predicted fire arrival within 3 h (darker = sooner; the planner's own forecast)"
    if name.startswith("radio"):
        return dead_zones(grid), "radio dead zones: no line of sight to the command post or a relay tower"
    return None, None


def line_fig(df, x_label, y_label, title=None, height=300):
    """Plotly line chart in our template; strategy columns get their PALETTE colours."""
    fig = px.line(df, color_discrete_map=PALETTE["strategy"], title=title)
    fig.update_layout(height=height, xaxis_title=x_label, yaxis_title=y_label, legend_title_text="",
                      margin=dict(l=0, r=0, t=64 if title else 10, b=0))
    if title:                      # title on the first line, legend on the second
        fig.update_layout(title=dict(y=0.98, yanchor="top"))
    return fig


def legend(container, overlay, view):
    container.markdown(legend_html(overlay, view, supplied=bool(grid.units)), unsafe_allow_html=True)


def kpi_header(fr, ref=None, ref_name=""):
    """Burned · contained · units active / total · wind now, for one frame (delta vs a reference run)."""
    k = kpis(fr)
    c = st.columns(4)
    b = kpis(ref)["burned_ha"] if ref is not None else None
    d = f"{k['burned_ha'] - b:+d} ha vs {ref_name} ({b} ha)" if ref is not None else None
    c[0].metric("Burned", f"{k['burned_ha']} ha", d, delta_color="inverse")
    c[1].metric("Contained", "no" if k["contained_min"] is None else f"yes · {k['contained_min']} min")
    c[2].metric("Units active", f"{k['units_active']} / {k['units_total']}",
                f"{k['units_down']} down" if k["units_down"] else None, delta_color="inverse")
    c[3].metric("Wind now", f"{k['arrow']} {k['wind_speed']:.0f} m/s", f"from {k['wind_from']:.0f}°",
                delta_color="off")

with st.sidebar:
    st.caption(f"Grid: {MAPS[map_name]} · 64×64 · 100 m cells · 10-min steps")
    sc_name = st.selectbox("Scenario", scenario_names(grid), index=0)
    sc = scenario_for(grid, sc_name)              # real-grid overrides when tuned for this grid
    r = st.number_input("Ignition row", 0, 63, sc["ignition"][0])
    c = st.number_input("Ignition col", 0, 63, sc["ignition"][1])
    hourly = len(sc["events"]) > 2 and st.checkbox("Follow the hourly weather of this day", value=True)
    ws = st.slider("Wind speed (m/s)", 0.0, 15.0, float(sc["wind_speed"]), 0.1, disabled=hourly)
    wf = st.slider("Wind FROM (deg, clockwise from north)", 0, 359, int(sc["wind_from"]), disabled=hourly)
    if hourly:
        ws, wf, events = float(sc["wind_speed"]), float(sc["wind_from"]), sc["events"]
    else:
        turns = [e for e in sc["events"] if "wind_from" in e]
        first = turns[0] if turns else dict(step=12, wind_from=200, wind_speed=7.0)
        events = [e for e in sc["events"] if "wind_from" not in e]        # rain stays as the scenario has it
        if st.checkbox("Script a mid-run wind shift", value=bool(turns)):
            es = st.slider("Shift at step", 1, 71, max(1, min(71, int(first["step"]))))
            ef = st.slider("New wind FROM", 0, 359, int(first["wind_from"]))
            ev = st.slider("New wind speed", 0.0, 15.0, float(first["wind_speed"]), 0.1)
            events = [*events, dict(step=es, wind_from=float(ef), wind_speed=ev)]
    seed = st.number_input("Seed", 0, 999, 0)
    steps = st.slider("Horizon (steps of 10 min)", 12, 144, 72, 6)
    scenario = dict(ignition=(int(r), int(c)), wind_speed=ws, wind_from=float(wf), events=events,
                    roster=sc.get("roster", {}), dispatch_step=sc.get("dispatch_step", 0))
    if scenario["dispatch_step"]:
        st.caption(f"Units leave {scenario['dispatch_step'] * 10} min after the fire starts (ASSUMED: seen, reported, called out).")
    if grid.units:
        st.caption("Data: terrain, weather, units and spread history supplied by the Ooty Hacks organisers. "
                   "What is real, fitted or assumed: Data tab.")
    if grid.name == "processed_open_data":        # credits the data licences ask for (DATA_LICENCES.md)
        st.caption("Data: © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) (ODbL) · © ESA "
                   "WorldCover project 2021, contains modified Copernicus Sentinel data (2021) processed by ESA "
                   "WorldCover consortium · [Weather data by Open-Meteo.com](https://open-meteo.com/) (CC BY 4.0) · "
                   "NASA FIRMS · Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH "
                   "2014-2018 · photo: contains modified Copernicus Sentinel data 2026 · details: DATA_LICENCES.md")


@st.cache_data(show_spinner="Simulating...", hash_funcs=BY_MAP)
def simulate(grid, scn_json, strategy, seed, steps):
    scn = json.loads(scn_json)
    w = World(grid, scn, strategy, seed=seed, steps=steps, risk=risk,
              ignition=tuple(scn["ignition"]) if grid.burnable[tuple(scn["ignition"])] else None)
    w.sc_name = "custom"
    w.run(record=True)
    return w.frames, w.metrics(), w.manifest()


@st.cache_data(show_spinner="Running fog-of-war simulation...", hash_funcs=BY_MAP)
def simulate_fog(grid, scn_json, mode, seed, steps):
    scn = json.loads(scn_json)
    w = FogWorld(grid, scn, mode, seed=seed, steps=steps, risk=risk)
    w.run(record=True)
    return w.frames, pd.DataFrame(w.history), w.burned_ha()


def belief_frame(fr):
    """What the planner thinks, as a picture without flames: it cannot see the fire, only a chance for every cell."""
    seen = [dict(u, act=None) for u in fr["units"]] + [dict(id="D1", kind="drone", pos=fr["drone"])]
    return dict({k: v for k, v in fr.items() if k != "first"}, fire=np.where(grid.burnable, 0, 4), burned=int((fr["belief"] > 0.5).sum()),
                units=seen, signs=[(*t[:2], f"tower {i + 1}") for i, t in enumerate(fr["towers"])], shows_belief=True)


@st.cache_data(show_spinner="Forecasting from the packets that had arrived...", hash_funcs=BY_MAP)
def blackout_moment(grid, scenario, cutoff):
    return moment(grid, scenario, cutoff)


def map_fig(fr, layer=None, title="", show_units=True, extra_pts=None, labels=None):
    """The map from above, one plain square per cell."""
    fig = px.imshow(frame_rgb(BASE, fr["fire"], layer_for(layer, fr), heat=fr.get("heat")))
    burnt = np.isin(fr["fire"], (BURNING, BURNED, SUPPRESSED)).astype(float)
    if burnt.any():                # fire-front outline: the edge of the burnt area
        fig.add_trace(go.Contour(z=burnt, contours=dict(start=0.5, end=0.5, size=1, coloring="none"),
                                 line=dict(color=PALETTE["front"], width=2, smoothing=0), showscale=False, hoverinfo="skip",
                                 name="fire front"))
    if show_units:
        tx, ty, _ = trail_xy(fr["units"], lambda r, c: (c, r))
        if tx:                                     # where each unit was in the last hour
            fig.add_trace(go.Scatter(x=tx, y=ty, mode="lines", line=dict(color=PALETTE["trail"], width=1.5, dash="dot"),
                                     opacity=0.8, hoverinfo="skip", name="trails"))
        down = [u for u in fr["units"] if u.get("failed")]
        if down:                                   # failed units: grey X, never move again
            fig.add_trace(go.Scatter(x=[u["pos"][1] for u in down], y=[u["pos"][0] for u in down],
                                     mode="markers+text", text=[f"{u['id']} DOWN" for u in down],
                                     textposition="bottom center", textfont=dict(color="#dddddd", size=10),
                                     marker=dict(symbol="x", size=13, color=PALETTE["failed"], line=dict(color="black", width=1)),
                                     name="failed", hovertext=[f"{u['id']} failed: out of service" for u in down]))
        for kind in ("engine", "crew", "team", "drone"):
            us = [u for u in fr["units"] if u["kind"] == kind and not u.get("failed")]
            if us:
                fig.add_trace(go.Scatter(x=[u["pos"][1] for u in us], y=[u["pos"][0] for u in us],
                                         mode="markers+text", text=[u["id"] for u in us], textposition="top center",
                                         textfont=dict(color="white", size=11, shadow="auto"),
                                         marker=dict(symbol=UNIT_STYLE[kind][0], size=11, color=UNIT_STYLE[kind][1],
                                                     line=dict(color="black", width=1)),
                                         name=kind, hovertext=[f"{u['id']} {u['task']} load {u['load']}/{u['cap']} "
                                                               f"cooldown {u['cooldown']}" for u in us]))
    for name, pts, sym, col in (extra_pts or []):
        fig.add_trace(go.Scatter(x=[p[1] for p in pts], y=[p[0] for p in pts], mode="markers", name=name,
                                 marker=dict(symbol=sym, size=14, color=col, line=dict(color="black", width=1))))
    for (lr, lc, txt) in (labels or []):         # fire names (A = first fire, B = new fire)
        fig.add_annotation(x=lc, y=lr, text=f"<b>{txt}</b>", showarrow=False, font=dict(color="white", size=15),
                           bgcolor=PALETTE["label_bg"])
    fig.update_layout(title=f"{title} · t={fr['step'] * 10} min · {fr['burned']} ha",     # wind etc.: KPI header
                      margin=dict(l=0, r=0, t=40, b=0), height=470, showlegend=False,
                      xaxis=dict(visible=False), yaxis=dict(visible=False))
    return fig


tabs = st.tabs(["Simulation", "Command", "⚡ Wind shift (12th hour)", "Fog of war", "Blackout", "Results", "Model", "Data",
                "Replay"])
TAB_SIM, TAB_CMD, TAB_WS, TAB_FOG, TAB_BLACK, TAB_RES, TAB_MODEL, TAB_DATA, TAB_REPLAY = tabs

# ---------------- Simulation ----------------
with TAB_SIM:
    key = json.dumps(scenario)
    fb, mb, manb = simulate(grid, key, "baseline", int(seed), steps)
    fo, mo, mano = simulate(grid, key, "optimised", int(seed), steps)
    _, mn, _ = simulate(grid, key, "no_intervention", int(seed), steps)
    n = max(len(fb), len(fo))
    cA, cB = st.columns([3, 1])
    with cB:
        play = st.button("▶ Play")
        lay, lay_txt = pick_layer(st, "sim_layer", ["none", "fire risk ranking (model / rule index)",
                                                    "predicted arrival (next 3 h)", "radio dead zones"], horizontal=False)
        if lay is arrival_layer:
            st.caption("The baseline (nearest fire) makes no prediction, so its map has no shading.")
    k = cA.slider("Step", 0, n - 1, n - 1, key="step")
    view, cam, exag, anim = view_controls("sim")
    TTL = dict(baseline="BASELINE (nearest fire)", optimised="OPTIMISED (look-ahead + risk + Hungarian)")
    ph = st.empty()

    def draw(i):
        b, o = fb[min(i, len(fb) - 1)], fo[min(i, len(fo) - 1)]
        with ph.container():
            kpi_header(o, b, "baseline")
            if view.startswith("Realistic"):
                realistic("sim_scene", view, {"baseline": fb, "optimised": fo}, TTL, lay, start=i, replay=time.time() if play else None)
                st.caption("The picture plays by itself and shows its own time and burned area. The figures around "
                           "it follow the Step slider; moving that slider also moves the picture.")
            elif anim:
                show(st, animate_3d(terrain_3d(grid), grid, {"baseline": fb, "optimised": fo}, layer=lay,
                                    titles=dict(baseline="BASELINE (nearest fire)", optimised="OPTIMISED"),
                                    exaggeration=exag, cam=cam,
                                    label=lambda t: f"t={t * 10} min"), key=f"sim_anim{cam}{exag}")
            else:
                c1, c2 = st.columns(2)
                for col, fr_, ttl, kk in ((c1, b, TTL["baseline"], "b"), (c2, o, TTL["optimised"], "o")):
                    show(col, view_3d(terrain_3d(grid), grid, fr_, lay, title=f"{ttl.split(' (')[0]} · t={fr_['step'] * 10} min",
                                      exaggeration=exag, cam=cam) if view == "3D cells" else map_fig(fr_, lay, ttl),
                         key=f"{kk}3d{cam}" if view == "3D cells" and not play else f"{kk}{i}{time.time()}")
            legend(st, lay_txt, view)
            c1, c2 = st.columns(2)
            c2.markdown("**Latest decisions (why each unit was assigned):**")
            for s_, txt in o["decisions"][-5:]:
                c2.caption(f"t={s_ * 10} min · {txt}")
            c1.markdown("**Units:**")
            c1.dataframe(pd.DataFrame([dict(unit=u["id"], task=u["task"], load=f"{u['load']}/{u['cap']}",
                                            cooldown=u["cooldown"]) for u in o["units"]]), hide_index=True,
                         height=250)

    if play and not view.startswith("Realistic") and not anim:
        for i in range(0, n, 2):
            draw(i); time.sleep(0.15)
    else:
        draw(k)
    st.subheader("Measured (this run, SIMULATED)")
    cols = st.columns(6)
    used = ("Cells treated", "cells_treated") if grid.units else ("Water L", "water_l")
    for col, (lab, kk) in zip(cols, [("Burned ha", "burned_ha"), ("High-risk ha", "high_risk_burned_ha"),
                                     ("Contained at (min)", "containment_min"), used,
                                     ("Travel km", "travel_km"), ("Unit-hours", "unit_active_h")]):
        col.metric(lab, f"{mo[kk]:.0f}" if pd.notna(mo[kk]) else "not contained",
                   delta=f"{mo[kk] - mb[kk]:+.0f} vs baseline" if pd.notna(mo[kk]) and pd.notna(mb[kk]) else None,
                   delta_color="inverse")
    cdf = pd.concat([pd.Series([f["burned"] for f in fb], name="baseline"),
                     pd.Series([f["burned"] for f in fo], name="optimised")], axis=1)
    cdf.index = cdf.index * 10
    show(st, line_fig(cdf, "minutes", "burned ha", "Burned area over time (SIMULATED)"))
    st.caption(f"No intervention would burn {mn['burned_ha']} ha. Run ids: baseline `{manb['run_id']}`, "
               f"optimised `{mano['run_id']}` (replay them in the Replay tab).")


# ---------------- Command (human in the loop) ----------------
with TAB_CMD:
    st.markdown("**You are the incident commander.** The robust planner checks every decision against "
                "12 possible futures. Confidence ≥ 90% runs automatically. Lower-confidence firebreaks are "
                "**held** for you (and the drone is asked to check). Direct attack on visible fire always runs. "
                "Every decision, yours or the AI's, goes into the audit log.")
    manual = st.toggle("Hold medium-confidence (50-89%) firebreaks for my approval too", value=True)
    key_now = json.dumps([map_name, scenario, int(seed), steps, manual])
    if st.button("Start / restart incident") or st.session_state.get("cmd_key") != key_now:
        strat = Robust(commander="manual" if manual else "auto")
        cw = World(grid, scenario, strat, seed=int(seed), steps=steps, risk=risk,
                   ignition=tuple(scenario["ignition"]) if grid.burnable[tuple(scenario["ignition"])] else None)
        cw.strategy.name = "robust_manual" if manual else "robust"
        cw.sc_name = "custom"
        st.session_state.cmd_world, st.session_state.cmd_key = cw, key_now
    cw = st.session_state.cmd_world
    b1, b2, b3, b4 = st.columns(4)
    n_adv = 1 if b1.button("▶ +10 min") else 6 if b2.button("⏩ +1 hour") else 0
    if b3.button("⏭ to the end"):
        n_adv = steps
    if b4.button("⚡ Disrupt now (12th-hour)", help="Wind reverses and speeds up ×1.8, the busiest unit "
                 "fails, a second fire starts. Applied to THIS running incident: no restart."):
        disrupt_apply(cw, Disruption(at_step=cw.state.step))
    for _ in range(n_adv):
        if not cw.done():
            cw.tick()
    fr = snapshot(cw)
    c1, c2 = st.columns([3, 2])
    evs = [e for e in cw.events if e.get("kind") == "disruption"]
    ign = evs[-1]["ignition"] if evs else None
    with c1:
        kpi_header(fr)
        view, cam, exag, _ = view_controls("cmd", play=False)
        lay, lay_txt = pick_layer(st, "cmd_layer", ["predicted arrival (next 3 h)", "fire risk ranking (model / rule index)",
                                                    "radio dead zones", "none"])
    if view.startswith("Realistic"):
        with c1:
            realistic("cmd_scene", view, {"incident": [fr]}, {"incident": "INCIDENT"}, lay, ign, live=str(id(cw)))
    elif view == "3D cells":
        show(c1, view_3d(terrain_3d(grid), grid, fr, lay, ign, title=f"INCIDENT · t={fr['step'] * 10} min",
                         exaggeration=exag, cam=cam), key=f"cmd3d{cam}")
    else:
        show(c1, map_fig(fr, lay, "INCIDENT",
                         extra_pts=[("new fire", [ign], "star", PALETTE["new_fire"])] if ign else None,
                         labels=fire_labels(fr, ign) if ign else None), key=f"cmd{cw.state.step}{len(evs)}")
    legend(c1, lay_txt, view)
    if evs:
        e = evs[-1]
        c1.warning(f"⚡ Disruption at t = {e['t_min']} min: wind {e['wind_before'][0]} m/s from "
                   f"{e['wind_before'][1]}° → {e['wind_after'][0]} m/s from {e['wind_after'][1]}° · unit down: "
                   f"{e['failed_unit']} · new fire at {e['ignition']} · {e['newly_at_risk_ha']} ha newly at risk · "
                   f"re-planned in {e['replan_ms']} ms · pulled back: {', '.join(e['pulled_back']) or 'none'}"
                   + (" · commander approvals switched to automatic" if e["autonomy_switched"] else ""))
    with c2:
        st.subheader(f"Waiting for you: {len(cw.pending)}")
        if not cw.pending:
            st.caption("No held decisions right now. Advance time.")
        for k, p in list(cw.pending.items())[:6]:
            st.markdown(f"**{p['unit']} → {p['type']} at ({p['r']},{p['c']})** · works in "
                        f"**{p['conf'] * 100:.0f}%** of futures · {p['travel_min']:.0f} min away")
            a, r_ = st.columns(2)
            if a.button("✅ Approve", key=f"ap{k}{cw.state.step}"):
                cw.decide(k, True); st.rerun()
            if r_.button("❌ Reject", key=f"rj{k}{cw.state.step}"):
                cw.decide(k, False); st.rerun()
        m = cw.metrics()
        st.metric("Burned (ha)", m["burned_ha"])
        st.caption(f"t = {cw.state.step * 10} min · contained: {'yes at ' + str(m['containment_min']) + ' min' if m['contained'] else 'no'}")
    if cw.audit:
        ad = pd.DataFrame(cw.audit)
        ad["conf"] = (ad["conf"] * 100).round(0).astype(int).astype(str) + "%"
        cnt = ad["actor"].value_counts().to_dict()
        st.subheader("Audit log")
        st.caption(" · ".join(f"{k}: {v}" for k, v in cnt.items()))
        st.dataframe(ad[["t_min", "actor", "unit", "task", "cell", "conf", "route", "decision"]].iloc[::-1],
                     hide_index=True, height=260)

# ---------------- Wind shift (12th-hour challenge) ----------------
_lb = scenario_for(grid, "long_burn").get("roster", {})
_ne, _nc = _lb.get("n_engines", 2), _lb.get("n_crews", 2)
_force = f"the {len(grid.units)} supplied units" if grid.units else \
    f"{_ne} engine{'s' * (_ne != 1)} + {_nc} crew{'s' * (_nc != 1)}"
WS_CASES = {"steady: disrupt at hour 2 (fire 1 still burning)": ("steady", 12),
            f"long_burn: disrupt at hour 12 ({'the steady fire, 12 h later' if grid.units else 'remote fire'}, {_force})": ("long_burn", 72),
            "sidebar scenario": (None, 12)}


@st.cache_data(show_spinner="Running original vs adapted after the disruption...", hash_funcs=BY_MAP)
def ws_run(grid, scn_json, seed, at, rev, spd, fail, ign_json):
    ign = json.loads(ign_json)
    d = Disruption(at_step=at, reverse_wind=rev, speed_factor=spd, fail_unit=fail,
                   second_ignition=tuple(ign) if isinstance(ign, list) else ign)
    res = run_comparison(grid, json.loads(scn_json), seed, d, steps=144, risk=risk, record=True)
    a = res["runs"]["adapted"]["world"]
    return dict(fire1_active=res["fire1_active"], burned0=res["burned_at_disruption"],
                newly=a.newly_at_risk.astype(float), risk_after=a.risk,
                runs={k: dict(frames=v["frames"], metrics=v["metrics"], event=v["event"])
                      for k, v in res["runs"].items()})


with TAB_WS:
    st.markdown("**12th-hour challenge: THE WIND SHIFT.** Mid-mission the wind reverses and strengthens, one unit "
                "fails and a second fire starts. EmberMind adapts **without restarting**: the same run continues, "
                "burned area and consumption are kept, the failed unit is never reused, no units are added. "
                "The run is forked at the disruption into identical copies, so the **original strategy** and the "
                "**dynamically adapted strategy** face exactly the same conditions. To disrupt a live incident, "
                "use **⚡ Disrupt now** in the Command tab.")
    cA, cB, cC = st.columns(3)
    case = cA.radio("Case", list(WS_CASES), index=0)
    sc_key, at_def = WS_CASES[case]
    at = cA.slider("Disruption at step (10 min each)", 1, 138, at_def, key=f"ws_at_{case[:6]}")
    rev = cB.checkbox("Reverse the wind (+180°)", value=True)
    spd = cB.slider("Wind speed ×", 1.0, 3.0, 1.8, 0.1)
    sc_arg = sc_key or scenario
    ids = [u.id for u in roster_for(grid, scenario_for(grid, sc_key) if sc_key else scenario)]
    fail = cC.selectbox("Failed unit", ["auto", "none", *ids], help="auto = the unit on the most valuable task (an engine if there is one)")
    ign_mode = cC.selectbox("Second ignition", ["auto", "none", "pick a cell"],
                            help="auto = highest-risk cell at least 15 cells from fire 1")
    ign = "auto" if ign_mode == "auto" else None
    if ign_mode == "pick a cell":
        p1, p2 = cC.columns(2)
        ign = [int(p1.number_input("row", 0, 63, 40, key="ws_r")), int(p2.number_input("col", 0, 63, 54, key="ws_c"))]
    res = ws_run(grid, json.dumps(sc_arg), int(seed), int(at), rev, float(spd), None if fail == "none" else fail,
                 json.dumps(ign))
    R, ev = res["runs"], res["runs"]["adapted"]["event"]
    m = st.columns(3) + st.columns(3)
    m[0].metric("Wind now (from)", f"{ev['wind_after'][0]:.0f} m/s · {ev['wind_after'][1]}°",
                f"was {ev['wind_before'][0]:.0f} m/s · {ev['wind_before'][1]}°", delta_color="off")
    m[1].metric("Unit down", ev["failed_unit"] or "none")
    m[2].metric("New fire (row, col)", f"{ev['ignition'][0]}, {ev['ignition'][1]}" if ev["ignition"] else "none")
    m[3].metric("Newly at risk", f"{ev['newly_at_risk_ha']} ha")
    m[4].metric("Adapted re-plan", f"{ev['replan_ms']:.0f} ms")
    m[5].metric("Fire 1 at disruption", "burning" if res["fire1_active"] else "already out")
    if not res["fire1_active"]:
        st.info("Fire 1 was already out at this step, so only the new fire is active. Pick an earlier step, "
                "or the long_burn case, to test two fronts at once.")
    o1, o2 = st.columns([3, 1])
    lay, lay_txt = pick_layer(o1, "ws_layer", ["newly at risk after the shift", "revised risk map", "radio dead zones",
                                               "none"],     # newly at risk: a light tint so it never looks like fire
                              extra={"newly at risk after the shift": (0.45 * res["newly"], "newly at risk after the shift"),
                                     "revised risk map": (res["risk_after"], "revised risk map (after the shift)")})
    show_base = o2.toggle("Also show baseline", value=False)
    view, cam, exag, anim = view_controls("ws")
    n = max(len(R[k]["frames"]) for k in R)
    j = st.slider("Steps after the disruption (10 min each)", 0, n - 1, min(n - 1, 12), key="ws_step")
    titles = dict(original="ORIGINAL", adapted="ADAPTED", baseline="BASELINE")
    st.caption("ORIGINAL = same planner but old forecast and risk map, learns of the failed unit at the next "
               "30-min SITREP, no multi-fire triage. ADAPTED = new forecast, re-assessed risk, triage (every "
               "dangerous fire gets a unit), pull-backs, immediate re-plan. Star = new fire; grey X = failed unit.")
    names = ["original", "adapted"] + (["baseline"] if show_base else [])
    star = [("new fire", [ev["ignition"]], "star", PALETTE["new_fire"])] if ev["ignition"] else None
    fa_, fo_ = (R[k]["frames"][min(j, len(R[k]["frames"]) - 1)] for k in ("adapted", "original"))
    st.markdown(f"**ADAPTED** at +{j * 10} min after the disruption")
    kpi_header(fa_, fo_, "original")
    frs = {k: R[k]["frames"][min(j, len(R[k]["frames"]) - 1)] for k in names}
    if view.startswith("Realistic"):
        realistic("ws_scene", view, {k: R[k]["frames"] for k in names}, titles, lay, ev["ignition"], start=j, minutes="+{t} min",
                  relative_time=True)
        st.caption("The picture plays by itself; the figures around it follow the Steps slider.")
    elif anim:                         # one figure, the runs side by side, stepping together in the browser
        show(st, animate_3d(terrain_3d(grid), grid, {k: R[k]["frames"] for k in names}, titles=titles, layer=lay,
                            ignition=ev["ignition"], exaggeration=exag, cam=cam,
                            label=lambda t: f"+{t * 10} min"), key=f"wsanim{cam}{exag}{len(names)}")
    for col, k in zip(st.columns(len(names)), names) if not view.startswith("Realistic") and not anim else []:
        fr = frs[k]
        if view == "3D cells":
            wx = fr["weather"]
            show(col, view_3d(terrain_3d(grid), grid, fr, lay, ev["ignition"], exaggeration=exag, cam=cam,
                              title=f"{titles[k]} · +{j * 10} min · wind {wx['wind_speed']:.0f} m/s from "
                                    f"{wx['wind_from']:.0f}°"), key=f"ws3d{k}{cam}")
        else:
            show(col, map_fig(fr, lay, titles[k], extra_pts=star, labels=fire_labels(fr, ev["ignition"])),
                 key=f"ws{k}{j}{at}")
    legend(st, lay_txt, view)
    for col, k in zip(st.columns(len(names)), names):
        fr = frs[k]
        col.metric("Additional burned since the disruption (ha)", fr["burned"] - res["burned0"])
        if k == "adapted":
            for s_, txt in fr["decisions"][-4:]:
                col.caption(f"t={s_ * 10} min · {txt}")
    curve = pd.concat([pd.Series([f["burned"] - res["burned0"] for f in R[k]["frames"]], name=k) for k in R], axis=1)
    curve.index = curve.index * 10
    show(st, line_fig(curve.ffill(), "minutes after the disruption", "additional burned ha",
                      "Burned since the disruption (SIMULATED)"))

    def fmt(v, nd=0):
        return "n/a" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:.{nd}f}"
    rows = [("Containment effectiveness", "additional burned ha", "additional_burned_ha", 0),
            ("Containment effectiveness", "contained after (min)", "contained_after_min", 0),
            ("Coordination", "first unit at fire B (min)", "first_unit_at_fire_b_min", 0),
            ("Coordination", "fire-steps with a unit within 300 m (%)", "front_cover_pct", 0),
            ("Resource efficiency", "cells treated after", "cells_after", 0) if grid.units else
            ("Resource efficiency", "water used after (L)", "water_l_after", 0),
            ("Resource efficiency", "travel after (km)", "travel_km_after", 1),
            ("Resource efficiency", "unit-hours after", "unit_h_after", 1),
            ("Safety", "forced retreats", "forced_retreats", 0),
            ("Safety", "unit-minutes in the true 20-min danger zone", "danger_unit_min", 0),
            ("Replanning efficiency", "re-plan at disruption (ms)", "replan_ms", 0),
            ("Autonomous intelligence", "manual actions after disruption", "manual_actions", 0)]
    st.dataframe(pd.DataFrame({k: [fmt(R[k]["metrics"][key], nd) for _, _, key, nd in rows] for k in R},
                              index=[f"{a}: {b}" for a, b, _, _ in rows]), width="stretch")
    st.caption("SIMULATED result for one seed. The multi-seed report with win rates, losing seeds and the "
               f"ablation is in the Results tab ({(REPORTS / 'wind_shift.md').as_posix()}).")

# ---------------- Fog of war ----------------
with TAB_FOG:
    st.markdown("The planner **cannot see the whole fire** and **does not know** the true spread rate or wind bias "
                "(hidden: spread ×1.4, wind +25°). It keeps 30 guesses (particles), scores them against what "
                "watchtowers, units and the drone see, keeps the good ones, and sends the drone where the guesses "
                "disagree most.")
    mode = st.radio("Mode", ["fog_active", "fog_patrol", "fog_static", "perfect"], horizontal=True,
                    format_func=lambda m: dict(fog_active="Fog + learning + active drone",
                                               fog_patrol="Fog + learning + patrol drone",
                                               fog_static="Fog, no learning", perfect="Perfect information")[m])
    fsteps = min(steps, 48)
    frames, hist, burned = simulate_fog(grid, json.dumps(scenario), mode, int(seed), fsteps)
    j = st.slider("Step ", 0, len(frames) - 1, len(frames) - 1, key="fstep")
    fr = frames[j]
    fog = "belief" in fr
    view, *_ = view_controls("fog", play=False, views=["Realistic 3D", "Realistic 2D", "2D cells"])
    if view.startswith("Realistic"):
        runs = {"truth": frames, **({"belief": [belief_frame(f) for f in frames]} if fog else {})}
        realistic("fog_scene", view, runs, dict(truth="TRUTH (hidden from the planner)", belief="BELIEF (chance that a cell has burned)"),
                  (lambda f: f["belief"] if f.get("shows_belief") else None) if fog else None, start=j)
        legend(st, "EmberMind's belief: chance that a cell has burned (right map, no flames: it cannot see them)" if fog else None, view)
    else:
        c1, c2 = st.columns(2)
        show(c1, map_fig(fr, None, "TRUTH (hidden from the planner)"))
        if fog:
            extra = [("drone", [fr["drone"]], *UNIT_STYLE["drone"]), ("towers", fr["towers"], "diamond", PALETTE["tower"])]
            bf = dict(fr, fire=np.where(fr["belief"] > 0.5, 1, np.where(grid.burnable, 0, 4)))
            show(c2, map_fig(bf, fr["belief"], "BELIEF (what EmberMind thinks; shading = P(burned))", extra_pts=extra))
    if fog:
        st.caption(fr["drone_reason"])
        e = fr["estimate"]
        m1, m2, m3 = st.columns(3)
        m1.metric("Estimated spread multiplier", f"{e['ros_mult']:.2f}", f"truth {fr['truth_params']['ros_mult']}")
        m2.metric("Estimated wind bias (°)", f"{e['wind_bias']:.0f}", f"truth {fr['truth_params']['wind_bias']:.0f}")
        m3.metric("Burned ha (end)", burned)
        h = hist.set_index("step")
        g1, g2 = st.columns(2)
        show(g1, line_fig(h[["ros_mult"]].rename(columns={"ros_mult": "estimate"})
                          .assign(truth=fr["truth_params"]["ros_mult"]), "step (10 min)", "spread multiplier",
                          "Learning the hidden spread rate"))
        show(g2, line_fig(h[["iou"]].rename(columns={"iou": "overlap"}), "step (10 min)", "IoU",
                          "Belief vs true fire (overlap)"))
    else:
        st.info("Perfect-information mode: the planner sees the truth. Use it as the upper bound.")

# ---------------- Blackout ----------------
with TAB_BLACK:
    cases = available() if grid.spread and map_name == "organisers" else {}
    if not cases:
        st.info("The Blackout packets belong to the organisers' map. Choose that map in the sidebar; their files must be on this computer.")
    else:
        st.markdown("Contact is lost: only late, noisy packets arrive. EmberMind estimates where the fire is **at the cutoff** and which "
                    "cells it reaches in the next **3 and 6 steps** (30 and 60 min). It uses only packets that had arrived by the cutoff.")
        c1, c2, c3 = st.columns([1, 1.6, 1.4])
        case = c1.selectbox("Scenario", list(cases), key="bo_case")
        cut = c2.radio("Cutoff (step)", cases[case], index=len(cases[case]) - 1, horizontal=True, key="bo_cut")
        ahead = c3.radio("Forecast glow", ["+3 and +6 steps", "+3 steps", "+6 steps", "off"], horizontal=True, key="bo_ahead")
        hs = {"+3 and +6 steps": (3, 6), "+3 steps": (3,), "+6 steps": (6,), "off": ()}[ahead]
        bm = blackout_moment(grid, case, int(cut))
        real = bm["real"] is not None and st.toggle("Show real fire", key="bo_real", help="Draws the outline of the real CAL01 fire "
                                                    "over the forecast. The forecast never sees it.")
        if bm["real"] is None:
            st.caption(f"{case} is a blind scenario: the real fire is not known, so there is nothing to compare with and no accuracy to report.")
        view, *_ = view_controls("bo", play=False, views=["Realistic 2D", "Realistic 3D", "2D cells"])
        name = f"{case} · estimate at step {cut}"
        if view.startswith("Realistic"):
            realistic("bo_scene", view, {"blackout": [bm["frame"]]}, {"blackout": name}, minutes="t={t} min", glow=glow(bm, hs), real_fire=real)
        else:
            chance = np.max([bm["chance"][f"new_affected_{h}"] for h in hs], 0) if hs else None
            fig = map_fig(bm["frame"], chance, name)
            if real:
                hit = bm["real"]["affected_now"] | np.any([bm["real"][f"new_affected_{h}"] for h in hs], 0) if hs else bm["real"]["affected_now"]
                fig.add_trace(go.Contour(z=hit.astype(float), contours=dict(start=0.5, end=0.5, size=1, coloring="none"), showscale=False,
                                         line=dict(color="white", width=2, smoothing=0), hoverinfo="skip", name="real fire"))
            show(st, fig, key="bo_cells")
        st.markdown(blackout_legend(view, real), unsafe_allow_html=True)
        if real:
            st.dataframe(pd.DataFrame([dict(answer=NAMES[k], forecast_cells=v["cells"], real_cells=v["real_cells"], F1=round(v["f1"], 2),
                                            Brier=round(v["brier"], 4)) for k, v in bm["scores"].items()]), hide_index=True, width="stretch")
            st.caption(f"Cutoff {cut} was {'used to tune the settings, so its score flatters us' if cut in TUNED else 'held out while tuning'}. One "
                       "seed of one fire; the report (reports/organisers/blackout.md) has 5 seeds and the baselines, including the "
                       "simple growing ring that is slightly better on F1 for new cells.")

# ---------------- Results ----------------
with TAB_RES:
    st.caption(f"Reports for: {MAPS[map_name]}")
    for f in ("comparison.md", "delay.md", "wind_shift.md", "ablation.md", "fog_of_war.md", "comms.md"):
        p = REPORTS / f
        if p.exists():
            st.markdown(p.read_text(encoding="utf-8"))
            st.divider()
    p = REPORTS / "wind_shift.csv"
    if p.exists():
        gp = grid_path(map_name)
        if gp.exists() and p.stat().st_mtime < gp.stat().st_mtime:
            st.warning(f"{p.as_posix()} is older than the current grid: run `python run_all.py` again.")
        ws = pd.read_csv(p)
        g = (ws[ws.strategy.isin(["original", "adapted", "baseline", "nearest_front"])]
             .groupby(["case", "strategy"]).additional_burned_ha.agg(["mean", "min", "max", "count"]).reset_index())
        fig = go.Figure()
        for s in (k for k in ("original", "adapted", "baseline", "nearest_front") if k in set(g.strategy)):
            d = g[g.strategy == s]
            fig.add_bar(x=d["case"], y=d["mean"], name=s, marker_color=PALETTE["strategy"][s],
                        error_y=dict(type="data", symmetric=False, array=d["max"] - d["mean"],
                                     arrayminus=d["mean"] - d["min"], color="#888888", thickness=1.5),
                        hovertemplate="%{x} · " + s + ": mean %{y:.0f} ha<extra></extra>")
        fig.update_layout(barmode="group", height=380, yaxis_title="additional burned ha",
                          title=f"Wind shift: ha burned after the disruption · mean of {int(g['count'].max())} seeds, "
                                "whiskers = best and worst seed (SIMULATED)")
        show(st, fig)
    p = REPORTS / "comparison.csv"
    if p.exists():
        df = pd.read_csv(p)
        show(st, px.box(df, x="scenario", y="burned_ha", color="strategy", points="all",
                        color_discrete_map=PALETTE["strategy"], title="Burned area per seed (SIMULATED)"))
    else:
        st.info(f"No comparison reports for this map yet: run `python run_all.py --map {map_name}`.")

# ---------------- Model ----------------
with TAB_MODEL:
    found = [p for p in (REPORTS / "spread_model.md", REPORTS / "model_metrics.md") if p.exists()]
    for p in found:
        st.markdown(p.read_text(encoding="utf-8"))
    if not found:
        st.markdown(f"No model report for this map yet: run `python run_all.py --map {map_name}`.")
    if grid.spread:
        st.info("The fire-risk ranking model learned from past fires in the Nilgiris. The organisers' files hold no past "
                "ignitions, so this map uses the rule-based risk index instead.")
    if prob_pack:
        prob, rc = prob_pack
        c1, c2 = st.columns(2)
        fig = px.imshow(np.where(grid.burnable, prob, np.nan), color_continuous_scale="YlOrRd",
                        title="Relative fire-risk ranking (dry day) · MODEL OUTPUT")
        lo, hi = float(prob[grid.burnable].min()), float(prob[grid.burnable].max())
        fig.update_coloraxes(colorbar=dict(tickvals=[lo, hi], ticktext=["lower", "higher"]))
        fig.update_traces(hovertemplate="row %{y}, col %{x}<extra></extra>")
        show(c1, fig, width="stretch")
        show(c2, px.imshow(np.where(rc >= 0, rc, np.nan), color_continuous_scale="Reds",
                                  title="Vulnerable regions (ranked): 0 low … 3 very high"), width="stretch")

# ---------------- Data ----------------
with TAB_DATA:
    p = REPORTS / "data_quality_report.md"
    st.markdown(p.read_text(encoding="utf-8") if p.exists() else "Run `python run_all.py` to process the datasets.")
    lay = st.selectbox("Layer", ["elevation", "slope", "veg", "density", "moisture"])
    arr = getattr(grid, lay)
    show(st, px.imshow(arr, color_continuous_scale="earth" if lay == "elevation" else "Viridis",
                              title=f"{lay}" + (" · classes: " + ", ".join(f"{k}={v}" for k, v in grid.veg_names.items())
                                                if lay == "veg" else "")), width="stretch")
    mp = grid_path(map_name).with_name("manifest.json")
    if mp.exists():
        st.json(json.loads(mp.read_text(encoding="utf-8")), expanded=False)

# ---------------- Replay ----------------
with TAB_REPLAY:
    st.markdown("Every result has a manifest (grid hash, ignition, weather, roster, seed, strategy). "
                "Re-run any row of the comparison and check the numbers match.")
    p = REPORTS / "comparison.csv"
    if p.exists():
        df = pd.read_csv(p)
        rid = st.selectbox("Run id", df["run_id"].tolist())
        row = df[df.run_id == rid].iloc[0]
        if st.button("Replay this run"):
            from fireline.evaluate import run_one
            m = run_one(grid, row["scenario"], row["strategy"], int(row["seed"]), risk)
            ok = m["burned_ha"] == row["burned_ha"] and m["run_id"] == rid
            st.write(dict(stored_burned_ha=int(row["burned_ha"]), replayed_burned_ha=m["burned_ha"],
                          stored_run_id=rid, replayed_run_id=m["run_id"]))
            (st.success if ok else st.error)("Identical result: verified." if ok else "Mismatch!")
