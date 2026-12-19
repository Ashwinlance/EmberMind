"""Fireline UI. Run:  streamlit run app.py   (works with Wi-Fi off: no CDN, no map tiles)."""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from fireline.belief import FogWorld
from fireline.grid import VEG_NAMES, synthetic_nilgiris
from fireline.render import base_rgb, frame_rgb, snapshot
from fireline.strategy import Robust
from fireline.world import SCENARIOS, World

st.set_page_config(page_title="Fireline", layout="wide")
st.markdown("<div style='background:#7a1f00;color:white;padding:6px 12px;border-radius:6px;font-weight:600'>"
            "SIMULATION: simplified physics model, not an operational forecast. "
            "Units are simulated agents; nothing is dispatched.</div>", unsafe_allow_html=True)
st.title("🔥 Fireline: wildfire simulation & containment intelligence")


@st.cache_resource
def load_grid():
    p = Path("data/processed/grid_stack.npz")
    if p.exists():
        from fireline.preprocess import load_grid_stack
        g = load_grid_stack()
        return g, ("OPEN DATA (WorldCover, OSM, ...; see Data tab)" if g.name == "processed_open_data"
                   else "processed core datasets")
    return synthetic_nilgiris(), "SYNTHETIC Nilgiris test grid"


@st.cache_resource
def load_risk(_g):
    from fireline.pipeline import current_risk
    return current_risk(_g)


grid, grid_src = load_grid()
risk, prob_pack = load_risk(grid)
BASE = base_rgb(grid)
UNIT_SYM = {"engine": "square", "crew": "triangle-up", "drone": "x"}
UNIT_COL = {"engine": "#1f5fff", "crew": "#ffffff", "drone": "#ff00ff"}

with st.sidebar:
    st.caption(f"Grid: {grid_src} · 64×64 · 100 m cells · 10-min steps")
    sc_name = st.selectbox("Scenario", list(SCENARIOS), index=0)
    sc = dict(SCENARIOS[sc_name])
    r = st.number_input("Ignition row", 0, 63, sc["ignition"][0])
    c = st.number_input("Ignition col", 0, 63, sc["ignition"][1])
    ws = st.slider("Wind speed (m/s)", 0.0, 15.0, float(sc["wind_speed"]), 0.5)
    wf = st.slider("Wind FROM (deg, clockwise from north)", 0, 359, int(sc["wind_from"]))
    shift = st.checkbox("Script a mid-run wind shift", value=bool(sc["events"]))
    events = []
    if shift:
        es = st.slider("Shift at step", 1, 71, 12)
        ef = st.slider("New wind FROM", 0, 359, 200)
        ev = st.slider("New wind speed", 0.0, 15.0, 7.0, 0.5)
        events = [dict(step=es, wind_from=float(ef), wind_speed=ev)]
    seed = st.number_input("Seed", 0, 999, 0)
    steps = st.slider("Horizon (steps of 10 min)", 12, 144, 72, 6)
    scenario = dict(ignition=(int(r), int(c)), wind_speed=ws, wind_from=float(wf), events=events)


@st.cache_data(show_spinner="Simulating...")
def simulate(scn_json, strategy, seed, steps):
    scn = json.loads(scn_json)
    w = World(grid, scn, strategy, seed=seed, steps=steps, risk=risk,
              ignition=tuple(scn["ignition"]) if grid.burnable[tuple(scn["ignition"])] else None)
    w.sc_name = "custom"
    w.run(record=True)
    return w.frames, w.metrics(), w.manifest()


@st.cache_data(show_spinner="Running fog-of-war simulation...")
def simulate_fog(scn_json, mode, seed, steps):
    scn = json.loads(scn_json)
    w = FogWorld(grid, scn, mode, seed=seed, steps=steps, risk=risk)
    w.run(record=True)
    return w.frames, pd.DataFrame(w.history), w.burned_ha()


def map_fig(fr, layer=None, title="", show_units=True, extra_pts=None):
    img = frame_rgb(BASE, fr["fire"], layer)
    fig = px.imshow(img)
    if show_units:
        for kind in ("engine", "crew"):
            us = [u for u in fr["units"] if u["kind"] == kind]
            if us:
                fig.add_trace(go.Scatter(x=[u["pos"][1] for u in us], y=[u["pos"][0] for u in us],
                                         mode="markers+text", text=[u["id"] for u in us], textposition="top center",
                                         textfont=dict(color="white", size=10),
                                         marker=dict(symbol=UNIT_SYM[kind], size=11, color=UNIT_COL[kind],
                                                     line=dict(color="black", width=1)),
                                         name=kind, hovertext=[f"{u['id']} {u['task']} load {u['load']}/{u['cap']} "
                                                               f"cooldown {u['cooldown']}" for u in us]))
    for name, pts, sym, col in (extra_pts or []):
        fig.add_trace(go.Scatter(x=[p[1] for p in pts], y=[p[0] for p in pts], mode="markers", name=name,
                                 marker=dict(symbol=sym, size=14, color=col, line=dict(color="black", width=1))))
    w = fr["weather"]
    fig.update_layout(title=f"{title} · t={fr['step'] * 10} min · burned {fr['burned']} ha · "
                            f"wind {w.get('wind_speed', 0):.0f} m/s from {w.get('wind_from', 0):.0f}°",
                      margin=dict(l=0, r=0, t=40, b=0), height=470, showlegend=False,
                      xaxis=dict(visible=False), yaxis=dict(visible=False))
    return fig


tabs = st.tabs(["Simulation", "Command", "Fog of war", "Results", "Model", "Data", "Replay"])
TAB_SIM, TAB_CMD, TAB_FOG, TAB_RES, TAB_MODEL, TAB_DATA, TAB_REPLAY = tabs

# ---------------- Simulation ----------------
with TAB_SIM:
    key = json.dumps(scenario)
    fb, mb, manb = simulate(key, "baseline", int(seed), steps)
    fo, mo, mano = simulate(key, "optimised", int(seed), steps)
    _, mn, _ = simulate(key, "no_intervention", int(seed), steps)
    n = max(len(fb), len(fo))
    cA, cB = st.columns([3, 1])
    with cB:
        play = st.button("▶ Play")
        layer_opt = st.radio("Overlay", ["none", "risk (model / rule index)", "predicted arrival"], index=0)
    k = cA.slider("Step", 0, n - 1, n - 1, key="step")
    ph = st.empty()

    def draw(i):
        b, o = fb[min(i, len(fb) - 1)], fo[min(i, len(fo) - 1)]
        lay = risk if layer_opt.startswith("risk") else None
        with ph.container():
            c1, c2 = st.columns(2)
            c1.plotly_chart(map_fig(b, lay, "BASELINE (nearest fire)"), width="stretch", key=f"b{i}{time.time()}")
            c2.plotly_chart(map_fig(o, lay, "OPTIMISED (look-ahead + risk + Hungarian)"),
                            width="stretch", key=f"o{i}{time.time()}")
            c2.markdown("**Latest decisions (why each unit was assigned):**")
            for s_, txt in o["decisions"][-5:]:
                c2.caption(f"t={s_ * 10} min · {txt}")
            c1.markdown("**Units:**")
            c1.dataframe(pd.DataFrame([dict(unit=u["id"], task=u["task"], load=f"{u['load']}/{u['cap']}",
                                            cooldown=u["cooldown"]) for u in o["units"]]), hide_index=True,
                         height=250)

    if play:
        for i in range(0, n, 2):
            draw(i); time.sleep(0.15)
    else:
        draw(k)
    st.subheader("Measured (this run, SIMULATED)")
    cols = st.columns(6)
    for col, (lab, kk) in zip(cols, [("Burned ha", "burned_ha"), ("High-risk ha", "high_risk_burned_ha"),
                                     ("Contained at (min)", "containment_min"), ("Water L", "water_l"),
                                     ("Travel km", "travel_km"), ("Unit-hours", "unit_active_h")]):
        col.metric(lab, f"{mo[kk]:.0f}" if pd.notna(mo[kk]) else "not contained",
                   delta=f"{mo[kk] - mb[kk]:+.0f} vs baseline" if pd.notna(mo[kk]) and pd.notna(mb[kk]) else None,
                   delta_color="inverse")
    cdf = pd.concat([pd.Series([f["burned"] for f in fb], name="baseline"),
                     pd.Series([f["burned"] for f in fo], name="optimised")], axis=1)
    cdf.index = cdf.index * 10
    st.line_chart(cdf, x_label="minutes", y_label="burned ha")
    st.caption(f"No intervention would burn {mn['burned_ha']} ha. Run ids: baseline `{manb['run_id']}`, "
               f"optimised `{mano['run_id']}` (replay them in the Replay tab).")


# ---------------- Command (human in the loop) ----------------
with TAB_CMD:
    st.markdown("**You are the incident commander.** The robust planner checks every decision against "
                "12 possible futures. Confidence ≥ 90% runs automatically. Lower-confidence firebreaks are "
                "**held** for you (and the drone is asked to check). Direct attack on visible fire always runs. "
                "Every decision, yours or the AI's, goes into the audit log.")
    manual = st.toggle("Hold medium-confidence (50-89%) firebreaks for my approval too", value=True)
    key_now = json.dumps([scenario, int(seed), steps, manual])
    if st.button("Start / restart incident") or st.session_state.get("cmd_key") != key_now:
        strat = Robust(commander="manual" if manual else "auto")
        cw = World(grid, scenario, strat, seed=int(seed), steps=steps, risk=risk,
                   ignition=tuple(scenario["ignition"]) if grid.burnable[tuple(scenario["ignition"])] else None)
        cw.strategy.name = "robust_manual" if manual else "robust"
        cw.sc_name = "custom"
        st.session_state.cmd_world, st.session_state.cmd_key = cw, key_now
    cw = st.session_state.cmd_world
    b1, b2, b3 = st.columns(3)
    n_adv = 1 if b1.button("▶ +10 min") else 6 if b2.button("⏩ +1 hour") else 0
    if b3.button("⏭ to the end"):
        n_adv = steps
    for _ in range(n_adv):
        if not cw.done():
            cw.tick()
    fr = snapshot(cw)
    c1, c2 = st.columns([3, 2])
    arr = getattr(cw.strategy, "last", {}).get("arrival")
    lay = None if arr is None else np.where(np.isfinite(arr), 1 - np.clip(arr / 180, 0, 1), 0)
    c1.plotly_chart(map_fig(fr, lay, "INCIDENT (shading = predicted fire arrival in next 3 h)"),
                    width="stretch", key=f"cmd{cw.state.step}")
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
    frames, hist, burned = simulate_fog(json.dumps(scenario), mode, int(seed), fsteps)
    j = st.slider("Step ", 0, len(frames) - 1, len(frames) - 1, key="fstep")
    fr = frames[j]
    c1, c2 = st.columns(2)
    c1.plotly_chart(map_fig(fr, None, "TRUTH (hidden from the planner)"), width="stretch")
    if "belief" in fr:
        extra = [("drone", [fr["drone"]], "x", "#ff00ff"), ("towers", fr["towers"], "diamond", "#ffd400")]
        bf = dict(fr, fire=np.where(fr["belief"] > 0.5, 1, np.where(grid.burnable, 0, 4)))
        c2.plotly_chart(map_fig(bf, fr["belief"], "BELIEF (what Fireline thinks; shading = P(burned))",
                                extra_pts=extra), width="stretch")
        c2.caption(fr["drone_reason"])
        e = fr["estimate"]
        m1, m2, m3 = st.columns(3)
        m1.metric("Estimated spread multiplier", f"{e['ros_mult']:.2f}", f"truth {fr['truth_params']['ros_mult']}")
        m2.metric("Estimated wind bias (°)", f"{e['wind_bias']:.0f}", f"truth {fr['truth_params']['wind_bias']:.0f}")
        m3.metric("Burned ha (end)", burned)
        h = hist.set_index("step")
        st.line_chart(h[["ros_mult"]].assign(truth=fr["truth_params"]["ros_mult"]), y_label="spread multiplier")
        st.line_chart(h[["iou"]], y_label="belief vs truth overlap (IoU)")
    else:
        c2.info("Perfect-information mode: the planner sees the truth. Use it as the upper bound.")

# ---------------- Results ----------------
with TAB_RES:
    for f in ("comparison.md", "ablation.md", "fog_of_war.md"):
        p = Path("reports", f)
        if p.exists():
            st.markdown(p.read_text(encoding="utf-8"))
            st.divider()
    p = Path("reports/comparison.csv")
    if p.exists():
        df = pd.read_csv(p)
        st.plotly_chart(px.box(df, x="scenario", y="burned_ha", color="strategy", points="all",
                               title="Burned area per seed (SIMULATED)"), width="stretch")
    else:
        st.info("Run `python run_all.py` to generate the comparison reports.")

# ---------------- Model ----------------
with TAB_MODEL:
    p = Path("reports/model_metrics.md")
    st.markdown(p.read_text(encoding="utf-8") if p.exists() else "Model not trained yet: run `python run_all.py`.")
    if prob_pack:
        prob, rc = prob_pack
        c1, c2 = st.columns(2)
        c1.plotly_chart(px.imshow(np.where(grid.burnable, prob, np.nan), color_continuous_scale="YlOrRd",
                                  title="Ignition probability (dry day) · MODEL OUTPUT"), width="stretch")
        c2.plotly_chart(px.imshow(np.where(rc >= 0, rc, np.nan), color_continuous_scale="Reds",
                                  title="Vulnerable regions: 0 low … 3 very high"), width="stretch")

# ---------------- Data ----------------
with TAB_DATA:
    p = Path("reports/data_quality_report.md")
    st.markdown(p.read_text(encoding="utf-8") if p.exists() else "Run `python run_all.py` to process the datasets.")
    lay = st.selectbox("Layer", ["elevation", "slope", "veg", "density", "moisture"])
    arr = getattr(grid, lay)
    st.plotly_chart(px.imshow(arr, color_continuous_scale="earth" if lay == "elevation" else "Viridis",
                              title=f"{lay}" + (" · classes: " + ", ".join(f"{k}={v}" for k, v in VEG_NAMES.items())
                                                if lay == "veg" else "")), width="stretch")
    mp = Path("data/processed/manifest.json")
    if mp.exists():
        st.json(json.loads(mp.read_text(encoding="utf-8")), expanded=False)

# ---------------- Replay ----------------
with TAB_REPLAY:
    st.markdown("Every result has a manifest (grid hash, ignition, weather, roster, seed, strategy). "
                "Re-run any row of the comparison and check the numbers match.")
    p = Path("reports/comparison.csv")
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
