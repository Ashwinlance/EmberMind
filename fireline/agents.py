"""Simulated firefighting units (software agents only; nothing is dispatched in the real world).

Movement: terrain-cost shortest paths (Dijkstra on the 8-neighbour grid via scipy csgraph).
Constraints: speed per terrain, max slope, water / shift capacity, refill or rest cooldown,
never enter a burning cell, retreat if fire reaches the unit, one task per unit.
Two rosters: our own engines and crews (ASSUMED numbers), or the units supplied with the data (kind "team",
speed / capacity_cells / cooldown_min from resources.csv). A map with supplied units always uses those.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import dijkstra

from .grid import CELL_M, DT_MIN
from .sim import BURNING, DIRS, DIST, UNBURNED, nb

UNIT_TYPES = {
    # road/off-road speed (km/h), max slope (deg), capacity, work rate per step,
    # cooldown steps after capacity runs out, max heat it can attack directly, can cut firebreaks
    "engine": dict(road_kmh=18.0, off_kmh=4.0, max_slope=25.0, capacity=2000.0, rate=400.0,
                   cooldown=2, attack_limit=1e9, can_break=False),
    "crew":   dict(road_kmh=4.0, off_kmh=2.5, max_slope=40.0, capacity=48.0, rate=150.0,
                   cooldown=12, attack_limit=300.0, can_break=True),
    # team: a supplied unit. Speed, capacity (cells) and cooldown come from the file (Unit.spec). ASSUMED: it treats one
    # cell per 10-min step (puts out a burning cell, or clears a firebreak cell) and rests where it stands.
    "team":   dict(road_kmh=0.0, off_kmh=0.0, max_slope=90.0, capacity=1.0, rate=1e9,
                   cooldown=0, attack_limit=1e9, can_break=True),
    # drone: observation only (used by the belief / active-sensing module)
    "drone":  dict(road_kmh=60.0, off_kmh=60.0, max_slope=90.0, capacity=18.0, rate=0.0,
                   cooldown=3, attack_limit=0.0, can_break=False),
}


def cell_minutes(grid, kind: str) -> np.ndarray:
    """Minutes for a unit to cross one 100 m cell (inf = impassable)."""
    p = UNIT_TYPES[kind]
    if kind == "drone":
        return np.full(grid.slope.shape, 6.0 / p["off_kmh"])
    off = 6.0 / (p["off_kmh"] / (1 + grid.slope / 15.0))
    m = np.where(grid.road, 6.0 / p["road_kmh"], off)
    m = np.where(grid.slope > p["max_slope"], np.inf, m)
    return np.where(grid.water & ~grid.road, np.inf, m)


def supplied_minutes(grid, m_per_min) -> np.ndarray:
    """Minutes per cell for a supplied unit: its given speed everywhere (the files give no road or slope effect)."""
    return np.full(grid.slope.shape, CELL_M / m_per_min)


def travel(cost: np.ndarray, blocked: np.ndarray, src):
    """Dijkstra travel time (minutes) from src (r, c) to every cell, and predecessors."""
    Hh, Ww = cost.shape
    idx = np.arange(Hh * Ww).reshape(Hh, Ww)
    ok = np.isfinite(cost) & ~blocked
    ok[src] = True
    rows, cols, w = [], [], []
    for k, (dr, dc) in enumerate(DIRS):
        tgt = nb(idx, dr, dc, -1)
        tok = nb(ok, dr, dc, False)
        tcost = nb(np.where(ok, cost, np.inf), dr, dc, np.inf)
        m = ok & tok & (tgt >= 0)
        rows.append(idx[m]); cols.append(tgt[m])
        w.append(0.5 * (cost[m] + tcost[m]) * DIST[k] / CELL_M)
    G = coo_matrix((np.concatenate(w), (np.concatenate(rows), np.concatenate(cols))),
                   shape=(Hh * Ww, Hh * Ww)).tocsr()
    d, pred = dijkstra(G, directed=True, indices=int(idx[src]), return_predecessors=True)
    return d.reshape(Hh, Ww), pred


def path_to(pred, src, goal, width):
    gi = goal[0] * width + goal[1]
    si = src[0] * width + src[1]
    out = []
    while gi != si and gi >= 0:
        out.append((gi // width, gi % width))
        gi = pred[gi]
    return out[::-1] if gi == si else []


@dataclass
class Unit:
    id: str
    kind: str
    pos: tuple
    load: float = 0.0
    cooldown: int = 0
    task: dict | None = None
    path: list = field(default_factory=list)
    carry: float = 0.0
    spec: dict | None = None      # supplied numbers (speed, capacity, cooldown) that replace the UNIT_TYPES ones
    failed: bool = False          # broken down: never moves, acts or gets a task again (12th-hour challenge)
    log: dict = field(default_factory=lambda: dict(dist_m=0.0, water_l=0.0, active=0, idle=0,
                                                   cool=0, refills=0, retreats=0, breaks=0, cells=0))

    def __post_init__(self):
        if self.load == 0.0:
            self.load = self.p["capacity"]

    @property
    def p(self):
        return {**UNIT_TYPES[self.kind], **(self.spec or {})}

    @property
    def free(self):
        return self.cooldown == 0 and not self.failed

    # ---------- movement ----------
    def _blocked(self, world):
        return world.state.fire == BURNING

    def _goal_cells(self, world):
        t = self.task
        if t["type"] == "attack":
            r, c = t["r"], t["c"]
            Hh, Ww = world.state.fire.shape
            return [(r + dr, c + dc) for dr, dc in DIRS
                    if 0 <= r + dr < Hh and 0 <= c + dc < Ww and world.state.fire[r + dr, c + dc] != BURNING]
        if t["type"] in ("break", "observe", "retreat"):
            return [(t["r"], t["c"])]
        return [world.grid.base]

    def _replan_path(self, world):
        cost = world.cost(self)
        d, pred = travel(cost, self._blocked(world), self.pos)
        goals = [g for g in self._goal_cells(world) if np.isfinite(d[g])]
        if not goals:
            self.path = []
            return False
        g = min(goals, key=lambda x: d[x])
        self.path = path_to(pred, self.pos, g, cost.shape[1])
        self.task["goal"] = g
        return True

    def move(self, world):
        goals = self._goal_cells(world)
        if self.pos in goals:
            return True
        if not self.path or self.path[-1] not in goals or world.state.fire[self.path[0]] == BURNING:
            if not self._replan_path(world):
                return False
        cost = world.cost(self)
        budget = DT_MIN + self.carry
        while self.path:
            nxt = self.path[0]
            if world.state.fire[nxt] == BURNING:
                self.path = []
                break
            dk = math.hypot(nxt[0] - self.pos[0], nxt[1] - self.pos[1])
            step_cost = 0.5 * (cost[self.pos] + cost[nxt]) * dk
            if step_cost > budget:
                break
            budget -= step_cost
            self.log["dist_m"] += dk * CELL_M
            self.pos = nxt
            self.path.pop(0)
        self.carry = min(budget, DT_MIN)
        return self.pos in goals

    # ---------- one 10-minute step ----------
    def act(self, world) -> list:
        if self.failed:
            return []
        if self.cooldown > 0:
            self.cooldown -= 1
            self.log["cool"] += 1
            if self.cooldown == 0:
                self.load = self.p["capacity"]
            return []
        if self.task is None:
            self.log["idle"] += 1
            return []
        self.log["active"] += 1
        if self.kind in ("crew", "drone"):
            self.load -= 1                       # shift / battery time
            if self.load <= 0:
                self.task, self.path = None, []
                self.cooldown = self.p["cooldown"]
                self.log["refills"] += 1
                return []
        st, t = world.state, self.task
        if t["type"] == "attack":
            if st.fire[t["r"], t["c"]] != BURNING:
                # local adaptation: a unit that can see real fire near its target switches to it
                near = np.argwhere(st.fire[max(0, t["r"] - 3):t["r"] + 4, max(0, t["c"] - 3):t["c"] + 4] == BURNING)
                taken = {(o.task.get("r"), o.task.get("c")) for o in world.units
                         if o is not self and o.task and o.task["type"] == "attack"}
                near = [(int(a + max(0, t["r"] - 3)), int(b + max(0, t["c"] - 3))) for a, b in near
                        if st.heat[a + max(0, t["r"] - 3), b + max(0, t["c"] - 3)] <= self.p["attack_limit"]]
                near = [x for x in near if x not in taken]       # no double booking
                if not near:
                    self.task = None
                    return []
                r2, c2 = min(near, key=lambda x: (x[0] - self.pos[0]) ** 2 + (x[1] - self.pos[1]) ** 2)
                t.update(r=r2, c=c2)
                self.path = []
            if self.move(world):
                amt = min(self.p["rate"], self.load) if self.kind == "engine" else self.p["rate"]
                if self.kind == "engine":
                    self.load -= amt
                    self.log["water_l"] += amt
                    if self.load < self.p["rate"]:
                        self.task = dict(type="refill", reason="water low")
                self._used_a_cell()
                return [dict(type="suppress", r=t["r"], c=t["c"], amount=amt, unit=self.id)]
        elif t["type"] == "break":
            if st.fire[t["r"], t["c"]] != UNBURNED:
                self.task = None
                return []
            if self.move(world):
                self.log["breaks"] += 1
                self._used_a_cell()
                return [dict(type="break", r=t["r"], c=t["c"], amount=1.0, unit=self.id)]
        elif t["type"] in ("observe", "retreat"):
            if self.move(world):
                self.task, self.path = None, []
        elif t["type"] == "refill":
            if self.move(world):
                self.task, self.path = None, []
                self.cooldown = self.p["cooldown"]
                self.log["refills"] += 1
        return []

    def _used_a_cell(self):
        """Supplied units: capacity counts treated cells; at zero the unit cools down where it stands."""
        if self.kind != "team":
            return
        self.load -= 1
        self.log["cells"] += 1
        if self.load <= 0:
            self.task, self.path, self.cooldown = None, [], self.p["cooldown"]
            self.log["refills"] += 1

    def retreat_if_needed(self, world) -> bool:
        st = world.state
        if self.kind == "drone" or self.failed or st.fire[self.pos] != BURNING:
            return False
        r, c = self.pos
        Hh, Ww = st.fire.shape
        cost = world.cost(self)
        opts = [(r + dr, c + dc) for dr, dc in DIRS
                if 0 <= r + dr < Hh and 0 <= c + dc < Ww and st.fire[r + dr, c + dc] != BURNING
                and np.isfinite(cost[r + dr, c + dc])]
        if opts:
            self.pos = opts[0]
            self.path = []
        self.log["retreats"] += 1
        return True


def default_roster(base, n_engines=3, n_crews=3):
    us = [Unit(f"E{i+1}", "engine", tuple(base)) for i in range(n_engines)]
    us += [Unit(f"C{i+1}", "crew", tuple(base)) for i in range(n_crews)]
    return us


def supplied_roster(units):
    """The units that came with the data, at their own start cells."""
    return [Unit(u["id"], "team", tuple(u["pos"]), spec=dict(speed=u["speed"], capacity=u["capacity"],
                 cooldown=math.ceil(u["cooldown_min"] / DT_MIN))) for u in units]


def roster_for(grid, sc=None):
    """Supplied units if the map has them, else our assumed engines and crews for this scenario."""
    return supplied_roster(grid.units) if grid.units else default_roster(grid.base, **(sc or {}).get("roster", {}))
