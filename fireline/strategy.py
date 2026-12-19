"""Containment strategies.

NoIntervention : units do nothing (reference).
Baseline       : every free unit goes to its nearest burning cell. No look-ahead, no risk priority,
                 no coordination (two units may chase the same cell).
Optimised      : receding-horizon planner.
   1. Look-ahead: predicted fire arrival time for the next H minutes (Dijkstra over the same ROS physics).
   2. Threat: each cell's value x (0.5 + risk). The shortest-path tree of the predicted spread gives,
      for every cell, the value of the cells the fire would reach THROUGH it ("protects up to X ha").
   3. Tasks: direct attack on front cells, firebreak cells ahead of the fire (crews), refill.
   4. Assignment: Hungarian algorithm on score = protected value / (1 + travel time), infeasible pairs
      excluded (cannot arrive before the fire, too intense, out of water, cooling down).
   5. Re-plan every step (10 min; tuned: every 30 min was worse) and immediately on a weather change.
Every assignment carries a human-readable reason (explained decisions).
"""
from __future__ import annotations

import math

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from .agents import travel
from .sim import BURNING, DIRS, DIST, UNBURNED, nb


def predict_arrival(engine, state, weather, horizon_min=180.0):
    """Minutes until fire reaches each cell (inf beyond horizon) + spread predecessors."""
    ros = engine.ros(state, weather, noise=False)
    Hh, Ww = state.fire.shape
    idx = np.arange(Hh * Ww).reshape(Hh, Ww)
    burning = state.fire == BURNING
    passable = burning | (state.fire == UNBURNED)
    rows, cols, w = [], [], []
    for k, (dr, dc) in enumerate(DIRS):
        tgt = nb(idx, dr, dc, -1)
        tun = nb(state.fire == UNBURNED, dr, dc, False)
        m = passable & tun & (tgt >= 0) & (ros[k] > 1e-3)
        rows.append(idx[m]); cols.append(tgt[m]); w.append(DIST[k] / ros[k][m])
    src = idx[burning]
    arr = np.full((Hh, Ww), np.inf)
    pred = np.full(Hh * Ww, -9999)
    if len(src) == 0:
        return arr, pred
    G = coo_matrix((np.concatenate(w), (np.concatenate(rows), np.concatenate(cols))),
                   shape=(Hh * Ww, Hh * Ww)).tocsr()
    d, pred, _ = dijkstra(G, directed=True, indices=src, min_only=True, return_predecessors=True)
    d = np.where(d <= horizon_min, d, np.inf)
    return d.reshape(Hh, Ww), pred


def protected_value(arrival, pred, value):
    """Value of the cells the predicted fire reaches through each cell (subtree sums)."""
    flat_a = arrival.ravel()
    ben = np.where(np.isfinite(flat_a), value.ravel(), 0.0).astype(float)
    order = np.argsort(-np.where(np.isfinite(flat_a), flat_a, -1))
    for i in order:
        if not np.isfinite(flat_a[i]):
            continue
        p = pred[i]
        if p >= 0:
            ben[p] += ben[i]
    return ben.reshape(arrival.shape)


class NoIntervention:
    name = "no_intervention"

    def plan(self, world):
        return 0


class Baseline:
    name = "baseline"

    def plan(self, world):
        st = world.state
        burning = np.argwhere(st.fire == BURNING)
        n = 0
        for u in world.units:
            if u.kind == "drone" or not u.free or u.task is not None:
                continue
            if u.kind == "engine" and u.load < u.p["rate"]:
                u.task = dict(type="refill", reason="water low")
                continue
            cand = [tuple(b) for b in burning if st.heat[tuple(b)] <= u.p["attack_limit"]]
            if not cand:
                continue
            tgt = min(cand, key=lambda b: (b[0] - u.pos[0]) ** 2 + (b[1] - u.pos[1]) ** 2)
            u.task = dict(type="attack", r=int(tgt[0]), c=int(tgt[1]), reason="nearest burning cell")
            u.path = []
            n += 1
        return n


class Optimised:
    name = "optimised"

    def __init__(self, replan_every=1, horizon_min=180.0, safety_min=20.0,
                 use_risk=True, use_lookahead=True, use_breaks=True):
        self.K, self.H, self.safety = replan_every, horizon_min, safety_min
        self.use_risk, self.use_lookahead, self.use_breaks = use_risk, use_lookahead, use_breaks
        self.last_weather = None
        self.replans = 0
        self.last = {}

    def _event(self, w):
        if self.last_weather is None:
            return True
        a, b = self.last_weather, w
        dd = abs((a.get("wind_from", 0) - b.get("wind_from", 0) + 180) % 360 - 180)
        return dd > 30 or abs(a.get("wind_speed", 0) - b.get("wind_speed", 0)) > 3 or \
            (b.get("rain_mm", 0) > 0) != (a.get("rain_mm", 0) > 0)

    def plan(self, world):
        w = world.weather_now
        event = self._event(w)
        due = world.state.step % self.K == 0 or event
        free_idle = any(u.free and u.task is None and u.kind != "drone" for u in world.units)
        if not (due or free_idle):
            return 0
        self.last_weather = dict(w)
        self.replans += 1
        st, g, eng = world.state, world.grid, world.engine

        if self.use_lookahead:
            arrival, pred = predict_arrival(eng, st, w, self.H)
        else:   # no look-ahead: only immediate neighbours of the fire count
            arrival, pred = predict_arrival(eng, st, w, 10.0)
        value = g.value * ((0.5 + world.risk) if self.use_risk else 1.0)
        ben = protected_value(arrival, pred, value)
        self.last = dict(arrival=arrival, ben=ben)

        units = [u for u in world.units if u.kind != "drone" and u.free]
        # refill rules first
        for u in units:
            if u.kind == "engine" and (u.load < u.p["rate"] or
                                       (u.load < 0.35 * u.p["capacity"] and u.task is None)):
                if not (u.task and u.task["type"] == "refill"):
                    u.task, u.path = dict(type="refill", reason="water low"), []
        units = [u for u in units if not (u.task and u.task["type"] == "refill")]
        if not units:
            return 0

        tasks = []
        front = np.argwhere(st.fire == BURNING)
        if len(front):
            fb = ben[front[:, 0], front[:, 1]]
            for i in np.argsort(-fb)[:15]:
                r, c = front[i]
                if fb[i] > 0:
                    tasks.append(dict(type="attack", r=int(r), c=int(c), ben=float(fb[i])))
        if self.use_breaks:
            cand = np.argwhere(np.isfinite(arrival) & (st.fire == UNBURNED) & (arrival >= 30))
            if len(cand):
                cb = ben[cand[:, 0], cand[:, 1]]
                for i in np.argsort(-cb)[:25]:
                    r, c = cand[i]
                    tasks.append(dict(type="break", r=int(r), c=int(c), ben=float(cb[i]),
                                      arr=float(arrival[r, c])))
        if not tasks:
            return 0

        danger = (st.fire == BURNING) | ((st.fire == UNBURNED) & (arrival < self.safety))
        S = np.full((len(units), len(tasks)), -1e6)
        T = np.full((len(units), len(tasks)), np.inf)
        for i, u in enumerate(units):
            d, _ = travel(world.costs[u.kind], danger, u.pos)
            for j, t in enumerate(tasks):
                r, c = t["r"], t["c"]
                if t["type"] == "attack":
                    if st.heat[r, c] > u.p["attack_limit"] or (u.kind == "engine" and u.load < u.p["rate"]):
                        continue
                    near = [d[r + dr, c + dc] for dr, dc in DIRS
                            if 0 <= r + dr < d.shape[0] and 0 <= c + dc < d.shape[1]]
                    tr = min(near) if near else np.inf
                    if not np.isfinite(tr) or tr > 120:
                        continue
                    score = t["ben"] / (1 + tr / 10.0)
                else:
                    if not u.p["can_break"]:
                        continue
                    tr = d[r, c]
                    work = world.engine.brk_need[r, c] * 10.0
                    if not np.isfinite(tr) or tr + work > t["arr"] - self.safety:
                        continue
                    score = 0.6 * t["ben"] / (1 + tr / 10.0)
                if u.task and u.task.get("type") == t["type"] and \
                        (u.task.get("r"), u.task.get("c")) == (r, c):
                    score *= 1.2                     # stickiness: avoid thrashing
                S[i, j], T[i, j] = score, tr
        ri, ci = linear_sum_assignment(-S)
        n = 0
        for i, j in zip(ri, ci):
            u, t = units[i], tasks[j]
            if S[i, j] <= -1e5:
                continue
            ha = t["ben"] / max(value[t["r"], t["c"]], 1e-9) if value[t["r"], t["c"]] > 0 else t["ben"]
            if t["type"] == "attack":
                reason = (f"{u.id} -> attack ({t['r']},{t['c']}): front cell feeding ~{t['ben']:.0f} value "
                          f"of predicted spread, {T[i, j]:.0f} min to reach")
            else:
                reason = (f"{u.id} -> firebreak ({t['r']},{t['c']}): fire arrives in {t['arr']:.0f} min, "
                          f"protects up to {t['ben']:.0f} value, {T[i, j]:.0f} min to reach")
            new = dict(type=t["type"], r=t["r"], c=t["c"], reason=reason)
            if not (u.task and u.task.get("type") == new["type"] and
                    (u.task.get("r"), u.task.get("c")) == (new["r"], new["c"])):
                u.task, u.path = new, []
                world.log_decision(reason)
            n += 1
        return n


STRATEGIES = {
    "no_intervention": NoIntervention,
    "baseline": Baseline,
    "optimised": Optimised,
    "opt_no_risk": lambda: Optimised(use_risk=False),
    "opt_no_lookahead": lambda: Optimised(use_lookahead=False, use_breaks=False),
}


# ---------------------------------------------------------------------------------------------
# Unique idea 1: robust planning across possible futures + confidence routing (TraceBox pattern)
# ---------------------------------------------------------------------------------------------
AUTO, FLAG, HOLD = "AUTO", "FLAG", "HOLD"


def route_for(conf):
    """Confidence routing: >= 0.9 execute; 0.5-0.9 execute but flag for the commander;
    < 0.5 hold and ask the drone to verify first."""
    return AUTO if conf >= 0.9 else FLAG if conf >= 0.5 else HOLD


def wquantile(x, w, q):
    o = np.argsort(x)
    cw = np.cumsum(w[o]) / w.sum()
    return float(x[o][min(np.searchsorted(cw, q), len(x) - 1)])


class Robust(Optimised):
    """Plans against an ensemble of possible futures instead of one forecast.
    Futures = the fog-of-war particles when available, otherwise the current state with
    jittered spread rate and wind (parameter uncertainty). For every candidate task:
      confidence      = share of futures in which the task still works
      robust benefit  = 20th-percentile protected value across futures (a bad-but-likely future)
    Tasks are routed AUTO / FLAG / HOLD by confidence; HOLD tasks are not executed and become
    drone verification requests. Every decision is written to the audit log."""
    name = "robust"

    def __init__(self, n_futures=12, refresh_every=2, q=0.2, commander="auto", **kw):
        super().__init__(**kw)
        self.n, self.refresh, self.q, self.commander = n_futures, refresh_every, q, commander
        self._cache_step = -99
        self._futures = None

    def futures(self, world, w):
        st = world.state
        if st.step - self._cache_step < self.refresh and self._futures is not None:
            return self._futures
        rng = np.random.default_rng(1234 + st.step)
        members = []
        if hasattr(world, "particles"):
            lw = world.logw - world.logw.max()
            wts = np.exp(lw); wts /= wts.sum()
            top = np.argsort(-wts)[: self.n]
            for i in top:
                p = world.particles[i]
                a, pr = predict_arrival(world.engine, p, w, self.H)
                members.append((a, pr, wts[i]))
        else:
            base = dict(st.params)
            for k in range(self.n):
                st.params = dict(base, ros_mult=base["ros_mult"] * float(np.exp(rng.normal(0, 0.15))),
                                 wind_bias=base["wind_bias"] + float(rng.normal(0, 10)))
                a, pr = predict_arrival(world.engine, st, w, self.H)
                members.append((a, pr, 1.0))
            st.params = base
        self._futures, self._cache_step = members, st.step
        return members

    def plan(self, world):
        w = world.weather_now
        event = self._event(w)
        due = world.state.step % self.K == 0 or event
        free_idle = any(u.free and u.task is None and u.kind != "drone" for u in world.units)
        if not (due or free_idle):
            return 0
        if event:
            self._cache_step = -99                   # weather changed: rebuild the futures now
        self.last_weather = dict(w)
        self.replans += 1
        st, g, eng = world.state, world.grid, world.engine
        arrival, pred = predict_arrival(eng, st, w, self.H)
        value = g.value * ((0.5 + world.risk) if self.use_risk else 1.0)
        ben = protected_value(arrival, pred, value)
        F = self.futures(world, w)
        wts = np.array([f[2] for f in F]); wts = wts / wts.sum()
        A = np.stack([f[0] for f in F])
        Bm = np.stack([protected_value(f[0], f[1], value) for f in F])
        self.last = dict(arrival=arrival, ben=ben, arrival_ens=A)

        units = [u for u in world.units if u.kind != "drone" and u.free]
        for u in units:
            if u.kind == "engine" and (u.load < u.p["rate"] or (u.load < 0.35 * u.p["capacity"] and u.task is None)):
                if not (u.task and u.task["type"] == "refill"):
                    u.task, u.path = dict(type="refill", reason="water low"), []
        units = [u for u in units if not (u.task and u.task["type"] == "refill")]
        if not units:
            return 0

        tasks = []
        front = np.argwhere(st.fire == BURNING)
        if len(front):
            fb = ben[front[:, 0], front[:, 1]]
            for i in np.argsort(-fb)[:15]:
                if fb[i] > 0:
                    tasks.append(dict(type="attack", r=int(front[i][0]), c=int(front[i][1]), ben=float(fb[i])))
        cand = np.argwhere((np.isfinite(A).mean(0) > 0) & (st.fire == UNBURNED) & (np.nanmin(A, 0) >= 30))
        if len(cand):
            cb = np.average(Bm[:, cand[:, 0], cand[:, 1]], axis=0, weights=wts)
            for i in np.argsort(-cb)[:25]:
                r, c = cand[i]
                tasks.append(dict(type="break", r=int(r), c=int(c), ben=float(cb[i])))
        if not tasks:
            return 0

        danger = (st.fire == BURNING) | ((st.fire == UNBURNED) & (np.nanmin(A, 0) < self.safety))
        S = np.full((len(units), len(tasks)), -1e6)
        T = np.full(S.shape, np.inf)
        C = np.zeros(S.shape)
        held = []
        for i, u in enumerate(units):
            d, _ = travel(world.costs[u.kind], danger, u.pos)
            for j, t in enumerate(tasks):
                r, c = t["r"], t["c"]
                if t["type"] == "attack":
                    if st.heat[r, c] > u.p["attack_limit"] or (u.kind == "engine" and u.load < u.p["rate"]):
                        continue
                    near = [d[r + dr, c + dc] for dr, dc in DIRS
                            if 0 <= r + dr < d.shape[0] and 0 <= c + dc < d.shape[1]]
                    tr = min(near) if near else np.inf
                    if not np.isfinite(tr) or tr > 120:
                        continue
                    works = Bm[:, r, c] > value[r, c]          # this front cell feeds spread in that future
                    conf = float((wts * works).sum())
                    rb = wquantile(Bm[:, r, c], wts, self.q)
                    score = max(rb, 0.25 * t["ben"]) / (1 + tr / 10.0)
                else:
                    if not u.p["can_break"]:
                        continue
                    tr = d[r, c]
                    if not np.isfinite(tr):
                        continue
                    work = eng.brk_need[r, c] * 10.0
                    works = np.isfinite(A[:, r, c]) & (tr + work <= A[:, r, c] - self.safety) & (Bm[:, r, c] > 0)
                    conf = float((wts * works).sum())
                    if conf == 0:
                        continue
                    rb = wquantile(Bm[:, r, c] * works, wts, self.q)
                    score = 0.6 * max(rb, 0.1 * t["ben"] * conf) / (1 + tr / 10.0)
                # direct attack on fire that is already burning is low-regret: always executable.
                # A firebreak is a bet on the prediction, so it is routed by confidence.
                if t["type"] == "break" and (route_for(conf) == HOLD or
                                             (self.commander == "manual" and route_for(conf) == FLAG)):
                    held.append((u, t, conf, score, tr))
                    continue
                if u.task and u.task.get("type") == t["type"] and (u.task.get("r"), u.task.get("c")) == (r, c):
                    score *= 1.2
                S[i, j], T[i, j], C[i, j] = score, tr, conf
        ri, ci = linear_sum_assignment(-S)
        for k in sorted(held, key=lambda x: -x[3])[:2]:        # log only the most valuable held bets
            world.request_verification(*k[:3], k[4])
        n = 0
        for i, j in zip(ri, ci):
            if S[i, j] <= -1e5:
                continue
            u, t, conf = units[i], tasks[j], C[i, j]
            rt = route_for(conf)
            verb = "attack" if t["type"] == "attack" else "firebreak"
            reason = (f"{u.id} -> {verb} ({t['r']},{t['c']}): works in {conf * 100:.0f}% of "
                      f"{len(F)} futures, protects ≥{wquantile(Bm[:, t['r'], t['c']], wts, self.q):.0f} value "
                      f"in a bad-case future, {T[i, j]:.0f} min to reach [{rt}]")
            new = dict(type=t["type"], r=t["r"], c=t["c"], reason=reason, conf=conf, route=rt)
            if not (u.task and u.task.get("type") == new["type"] and (u.task.get("r"), u.task.get("c")) == (new["r"], new["c"])):
                u.task, u.path = new, []
                world.log_decision(reason)
                world.audit_log(actor="AI", unit=u.id, task=t["type"], cell=(t["r"], t["c"]), conf=conf,
                                route=rt, decision="executed" if rt == AUTO else "executed, flagged for commander",
                                reason=reason)
            n += 1
        return n


STRATEGIES["robust"] = Robust
STRATEGIES["robust_manual"] = lambda: Robust(commander="manual")
