"""Blackout, step 1: the organisers' sensor packets -> clean readings, using only what has arrived by the cutoff.

NO LEAKAGE. A packet has two times: event_step (when it was measured) and available_step (when it reached us). At a
cutoff we may use only packets with available_step <= cutoff. visible() is the one gate, and it runs BEFORE any
cleaning, so a late packet cannot influence even a median. Everything after it works on what the gate let through.

Heat (thermal_packets.csv)    one number per packet, 0 = cool, 1 = very hot, as a fraction or in percent
Wind (weather_packets.csv)    stations, in m/s or km/h; median per step, and the steps where the wind turned
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .grid import H, W
from .organisers import MISSING, RAW, cell_rc, clean_readings, wind_from_parts
from .preprocess import Report

SOURCES = ["DRONE_A", "DRONE_B", "SAT_A", "GROUND_A"]
TILE, WINDOW = 16, 6         # drift is checked per 16 x 16 cells, over the last 6 steps
SHRINK = 8                   # readings needed before half of a measured drift is believed
COOL = 0.6                   # readings above this are fire or artifacts and say nothing about drift
TURN_DEG, TURN_STEPS = 45.0, 3   # a wind shift: the median direction turns by more than this between 3-step windows
TURN_MIN = 4                 # and at least this many packets on both sides
WIND_MIN = 12                # packets wanted for one wind estimate (single readings are off by several m/s)


def load(raw=RAW):
    """The two packet files, untouched: (thermal, weather)."""
    return pd.read_csv(Path(raw, "thermal_packets.csv")), pd.read_csv(Path(raw, "weather_packets.csv"))


def visible(df, scenario, cutoff):
    """THE LEAKAGE GATE: packets of one scenario that had arrived by the cutoff."""
    return df[(df["scenario_id"] == scenario) & (df["available_step"] <= cutoff)]


# ---- heat -------------------------------------------------------------------------------------------------
def clean_thermal(df, rep):
    """One row per usable reading: source, event_step, r, c, heat (0-1). Faults are dropped, never repaired."""
    n0 = len(df)
    df = df.drop_duplicates()
    df = df.drop_duplicates("packet_id").copy()
    rep.add("thermal", "duplicate packets", n0 - len(df), "dropped")
    v, unit = df["thermal_value"], df["thermal_unit"].str.strip().str.lower()
    gone, coded = v.isna(), v == MISSING
    rep.add("thermal", "no value", gone.sum(), "dropped")
    rep.add("thermal", "value coded as -999", coded.sum(), "dropped")
    rep.add("thermal", "value in percent", (unit.eq("pct") & ~gone & ~coded).sum(), "divided by 100")
    df["heat"] = v.where(unit.ne("pct"), v / 100)
    fault = ~gone & ~coded & ~df["heat"].between(0, 1)
    rep.add("thermal", "value outside 0-1 (fault codes -0.35, 1.35, 1.90)", fault.sum(), "dropped")
    odd = ~df["source_id"].isin(SOURCES)
    rep.add("thermal", "unknown source", odd.sum(), "dropped")
    df = df[~(gone | coded | fault | odd)]
    r, c = cell_rc(df["cell_id"])
    return df.assign(r=r, c=c)[["source_id", "event_step", "available_step", "r", "c", "heat"]].reset_index(drop=True)


def remove_drift(df):
    """Sensors that slowly read too hot or too cold are found by comparing them with the OTHER sensors in the same
    part of the map (16 x 16 cells) over the last 6 steps. Fire warms all of them, drift only one.
    Adds `drift` (what was subtracted) and `x` = heat - drift. Looks back only, never forward."""
    tile = (df["r"] // TILE * (W // TILE) + df["c"] // TILE).to_numpy()
    step, src, heat = df["event_step"].to_numpy(), df["source_id"].to_numpy(), df["heat"].to_numpy()
    cool, drift = heat < COOL, np.zeros(len(df))
    order = np.lexsort((step, tile))                             # per tile, in time order
    for t in np.unique(tile):
        idx = order[tile[order] == t]
        s_t, src_t, h_t, ok = step[idx], src[idx], heat[idx], cool[idx]
        for s in np.unique(s_t):
            near = ok & (s_t > s - WINDOW) & (s_t <= s)
            for name in np.unique(src_t[s_t == s]):
                own, rest = h_t[near & (src_t == name)], h_t[near & (src_t != name)]
                if len(own) and len(rest) >= SHRINK:
                    d = np.median(own) - np.median(rest)
                    drift[idx[(s_t == s) & (src_t == name)]] = d * len(own) / (len(own) + SHRINK)
    return df.assign(drift=drift, x=heat - drift)


# ---- wind -------------------------------------------------------------------------------------------------
def angle(a, b):
    """Smallest difference between two directions, 0-180 degrees."""
    return abs((a - b + 180) % 360 - 180)


def find_shifts(w):
    """Steps where the wind turned: the median direction of the 3 steps before and the 3 steps from there on differ
    by more than 45 degrees. Of neighbouring candidates the sharpest is kept."""
    found = {}
    for s in range(1, int(w["event_step"].max()) + 1 if len(w) else 0):
        a = w[w["event_step"].between(s - TURN_STEPS, s - 1)]
        b = w[w["event_step"].between(s, s + TURN_STEPS - 1)]
        if min(len(a), len(b)) >= TURN_MIN:
            fa, fb = (wind_from_parts(q["east"].median(), q["north"].median())[1] for q in (a, b))
            if angle(fa, fb) > TURN_DEG:
                found[s] = angle(fa, fb)
    groups = []
    for s in sorted(found):
        if groups and s - groups[-1][0] <= 2 * TURN_STEPS:
            groups[-1].append(s)
        else:
            groups.append([s])
    out = []
    for g in groups:                       # a clean turn looks equally sharp one step early and late: take the middle
        best = [s for s in g if found[s] > max(found[q] for q in g) - 5]
        out.append(best[len(best) // 2])
    return out


def wind_history(df, cutoff, rep):
    """(wind per step 0..cutoff, steps where it turned) from the visible weather packets. Each step uses the median of
    the packets within 2 steps (5 if they are few) on the same side of a turn, so single broken stations do not matter."""
    w = clean_readings(df.drop_duplicates("packet_id"), rep, "weather packets").dropna(subset=["east", "north"])
    turns = find_shifts(w)
    edges = [0, *turns, cutoff + 1]
    out = []
    for a, b in zip(edges, edges[1:]):
        seg = w[w["event_step"].between(a, b - 1)]
        for s in range(a, b):
            for reach in (2, 5, 99):
                q = seg[(seg["event_step"] - s).abs() <= reach]
                if len(q) >= WIND_MIN:
                    break
            if len(q):
                speed, frm = wind_from_parts(q["east"].median(), q["north"].median())
                out.append(dict(wind_speed=float(speed), wind_from=float(frm)))
            else:
                out.append(dict(out[-1]) if out else dict(wind_speed=0.0, wind_from=0.0))
    return out, turns


# ---- all together -----------------------------------------------------------------------------------------
def prepare(thermal, weather, scenario, cutoff):
    """Everything the forecaster may know about one scenario at one cutoff."""
    rep = Report()
    heat = remove_drift(clean_thermal(visible(thermal, scenario, cutoff), rep))
    wind, turns = wind_history(visible(weather, scenario, cutoff), cutoff, rep)
    return dict(scenario=scenario, cutoff=cutoff, heat=heat, wind=wind, turns=turns, report=rep)
