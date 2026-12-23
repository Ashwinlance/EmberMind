"""World = grid + engine + state + units + weather + strategy, stepped together.
The UI and the experiment runner both use this exact loop."""
from __future__ import annotations

import hashlib
import json
import time
from collections import deque

import numpy as np

from .agents import cell_minutes, roster_for, supplied_minutes
from .grid import GRASS, rule_risk_index
from .sim import BURNED, BURNING, SUPPRESSED, make_engine
from .strategy import STRATEGIES

TRAIL = 6                         # positions kept per unit for the map trails

SCENARIOS = {
    "steady":     dict(ignition=(30, 15), wind_speed=5.0, wind_from=260.0, events=[]),
    "strong":     dict(ignition=(30, 15), wind_speed=9.0, wind_from=260.0, events=[]),
    "wind_shift": dict(ignition=(30, 15), wind_speed=5.0, wind_from=260.0,
                       events=[dict(step=12, wind_from=200.0, wind_speed=7.0)]),
    "upslope":    dict(ignition=(44, 30), wind_speed=4.0, wind_from=180.0,
                       events=[dict(step=30, rain_mm=2.0, until=36)]),
    # remote north-east fire, far from the base, limited resources: tuned so fire 1 still has an
    # active front at hour 12 (step 72) with the optimised strategy (12th-hour challenge, simulated time)
    "long_burn":  dict(ignition=(10, 42), wind_speed=5.0, wind_from=225.0, events=[],
                       roster=dict(n_engines=2, n_crews=2)),
}


REAL_SCENARIOS = "configs/real_scenarios.json"     # written by scripts/tune_scenarios.py for one real grid


def scenario_for(grid, name, path=REAL_SCENARIOS):
    """Scenario `name` for this grid. The built-in values were chosen on the synthetic map; for a real
    grid, scripts/tune_scenarios.py re-picks ignition / wind / roster so the fire is still burning when
    the disruption hits. Those overrides apply only to the exact grid they were tuned on (data hash)."""
    from pathlib import Path
    own = (grid.scenarios or {}).get(name)              # maps built from supplied data bring their own values
    if own is None and name not in SCENARIOS:
        raise KeyError(f"no scenario {name!r} for the map {grid.name!r}")
    sc = {**SCENARIOS.get(name, dict(events=[])), **(own or {})}
    if Path(path).exists():
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if d.get("grid_hash") == grid.data_hash():
            for k, v in d.get("scenarios", {}).get(name, {}).items():
                sc[k] = tuple(v) if k == "ignition" else v
    return sc


def scenario_names(grid):
    """Scenarios this map can run: its own if it brings any, else the built-in ones
    (`real_day` is a Nilgiris day, so only the open-data map offers it)."""
    if grid.scenarios:
        return list(grid.scenarios)
    return [k for k in SCENARIOS if k != "real_day" or grid.name == "processed_open_data"]


def load_real_scenario(path="configs/real_scenario.json"):
    """Real day built from open data: ignition from FIRMS (if any) and hourly Open-Meteo weather."""
    import json
    from pathlib import Path
    if not Path(path).exists():
        return None
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    hrs = d.get("weather") or []
    if not hrs:
        return None
    ev = [dict(step=h["hour"] * 6, until=(h["hour"] + 1) * 6, wind_from=h["wind_from"],
               wind_speed=h["wind_speed"], rain_mm=h["rain_mm"] / 6, temp_c=h["temp_c"], rh_pct=h["rh_pct"])
          for h in hrs]
    return dict(ignition=tuple(d["ignition"]) if d.get("ignition") else (32, 32),
                wind_speed=hrs[0]["wind_speed"], wind_from=hrs[0]["wind_from"], events=ev,
                label=f"{d['kind']} {d['date']}")


_real = load_real_scenario()
if _real:
    SCENARIOS["real_day"] = _real


def make_weather(sc: dict, steps: int):
    """One row per 10-minute step. wind_from = direction the wind blows FROM (deg from north)."""
    rows, cur = [], dict(wind_speed=sc["wind_speed"], wind_from=sc["wind_from"], rain_mm=0.0,
                         temp_c=24.0, rh_pct=35.0)
    for k in range(steps):
        cur = dict(cur, rain_mm=0.0)
        for e in sc.get("events", []):
            if e["step"] <= k < e.get("until", 10 ** 9) or (e.get("until") is None and e["step"] <= k):
                cur.update({kk: v for kk, v in e.items() if kk not in ("step", "until")})
        rows.append(dict(cur))
    return rows


def nearest_burnable(grid, rc):
    """Nearest grass (else any burnable) cell that sits in continuous fuel: at least 70% of its
    7 x 7 neighbourhood burnable, so a scenario never starts on an isolated patch inside a town."""
    from scipy.ndimage import uniform_filter
    cont = uniform_filter(grid.burnable.astype(float), size=7, mode="constant") >= 0.7
    for mask in (grid.burnable & (grid.veg == GRASS) & cont, grid.burnable & cont, grid.burnable):
        b = np.argwhere(mask)
        if len(b):
            i = np.argmin(((b - np.array(rc)) ** 2).sum(1))
            return tuple(int(x) for x in b[i])
    raise ValueError("no burnable cell in the grid")


def start_cell(grid, sc):
    """Where the fire starts. A supplied ignition cell is used exactly; our own scenario cells are only a rough
    place and move to the nearest continuous fuel."""
    rc = tuple(int(x) for x in sc["ignition"])
    return rc if grid.scenarios and grid.burnable[rc] else nearest_burnable(grid, rc)


class World:
    def __init__(self, grid, scenario="steady", strategy="optimised", seed=0, steps=72,
                 noise_sigma=0.2, risk=None, ignition=None, roster=None):
        self.grid = grid
        self.sc_name = scenario
        self.sc = scenario_for(grid, scenario) if isinstance(scenario, str) else scenario
        self.steps, self.seed = steps, seed
        self.engine = make_engine(grid, noise_sigma)
        self.ignition = ignition or start_cell(grid, self.sc)
        self.state = self.engine.init_state([self.ignition], seed=seed)
        self.weather = make_weather(self.sc, steps)
        self.units = roster if roster is not None else roster_for(grid, self.sc)
        self.start_roster = [(u.id, u.kind, [int(x) for x in u.pos]) for u in self.units]
        self.costs = {k: cell_minutes(grid, k) for k in ("engine", "crew", "drone")}
        self.risk = rule_risk_index(grid) if risk is None else risk
        self.strategy = STRATEGIES[strategy]() if isinstance(strategy, str) else strategy
        if isinstance(strategy, str):
            self.strategy.name = strategy
        self.decisions = []
        self.audit = []               # who decided what, when, why (AI or commander)
        self.pending = {}             # held decisions waiting for verification / commander approval
        self.verify_requests = []     # cells the drone should look at first
        self.contained_at = None
        self.events = []              # timeline: disruptions (step, wind change, failed unit, new ignition)
        self.disrupted_at = None
        self.burned_curve = []
        self.runtime = 0.0
        self.trails = {u.id: deque([tuple(u.pos)], maxlen=TRAIL) for u in self.units}   # last positions, drawn

    def cost(self, unit):
        """Minutes per cell for this unit. Supplied units each have their own speed."""
        if unit.spec is None:
            return self.costs[unit.kind]
        if unit.id not in self.costs:
            self.costs[unit.id] = supplied_minutes(self.grid, unit.spec["speed"])
        return self.costs[unit.id]

    @property
    def waiting(self):
        """True until the units may leave: the fire must first be seen and reported, and the units called out
        (scenario value `dispatch_step`; 0 = they leave at once)."""
        return self.state.step < self.sc.get("dispatch_step", 0)

    @property
    def weather_now(self):
        return self.weather[min(self.state.step, len(self.weather) - 1)]

    def log_decision(self, text):
        self.decisions.append((self.state.step, text))

    def audit_log(self, **kw):
        self.audit.append(dict(step=self.state.step, t_min=self.state.step * 10, **kw))

    def request_verification(self, unit, task, conf, travel_min):
        key = f"{unit.id}:{task['type']}:{task['r']},{task['c']}"
        if key in self.pending:
            self.pending[key]["conf"] = conf
            return
        self.pending[key] = dict(id=key, unit=unit.id, type=task["type"], r=task["r"], c=task["c"], conf=conf,
                                 travel_min=travel_min, step=self.state.step)
        self.verify_requests.append((task["r"], task["c"]))
        self.audit_log(actor="AI", unit=unit.id, task=task["type"], cell=(task["r"], task["c"]), conf=conf,
                       route="HOLD" if conf < 0.5 else "FLAG",
                       decision="held: needs verification / commander approval",
                       reason=f"only {conf * 100:.0f}% of futures support it")

    def decide(self, key, approve: bool, actor="commander"):
        """Commander approves or rejects a held decision (human-in-the-loop)."""
        p = self.pending.pop(key, None)
        if p is None:
            return False
        u = next(x for x in self.units if x.id == p["unit"])
        if approve and u.free:
            u.task, u.path = dict(type=p["type"], r=p["r"], c=p["c"], reason=f"approved by {actor}",
                                  conf=p["conf"], route="APPROVED"), []
        self.audit_log(actor=actor, unit=p["unit"], task=p["type"], cell=(p["r"], p["c"]), conf=p["conf"],
                       route="APPROVED" if approve else "REJECTED",
                       decision="approved" if approve else "rejected", reason="commander decision")
        return True

    def manifest(self):
        m = dict(grid=self.grid.name, data_hash=self.grid.data_hash(), scenario=self.sc_name,
                 ignition=[int(x) for x in self.ignition], seed=self.seed, steps=self.steps,
                 noise_sigma=self.engine.noise_sigma, strategy=self.strategy.name,
                 weather=hashlib.sha256(json.dumps(self.weather, sort_keys=True).encode()).hexdigest()[:12],
                 roster=self.start_roster, version="0.1")
        if self.sc.get("dispatch_step"):
            m["dispatch_step"] = self.sc["dispatch_step"]
        m = json.loads(json.dumps(m, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
        m["run_id"] = hashlib.sha256(json.dumps(m, sort_keys=True).encode()).hexdigest()[:12]
        return m

    def tick(self):
        t0 = time.perf_counter()
        w = self.weather_now
        for k, v in list(self.pending.items()):           # a held decision goes stale after 30 min
            if self.state.step - v["step"] > 3:
                self.pending.pop(k)
                self.audit_log(actor="system", unit=v["unit"], task=v["type"], cell=(v["r"], v["c"]),
                               conf=v["conf"], route="EXPIRED", decision="expired unanswered after 30 min",
                               reason="situation has moved on")
        actions = []
        if not self.waiting:
            self.strategy.plan(self)
            for u in self.units:
                actions += u.act(self)
        self.acts = {a["unit"]: (a["type"], int(a["r"]), int(a["c"])) for a in actions}      # who treats which cell now (drawn)
        self.engine.step(self.state, w, actions)
        for u in self.units:
            u.retreat_if_needed(self)
            self.trails.setdefault(u.id, deque(maxlen=TRAIL)).append(tuple(u.pos))
        if self.contained_at is None and not self.engine.active_front(self.state).any():
            self.contained_at = self.state.step * 10
        self.burned_curve.append(self.burned_ha())
        if getattr(self, "comms", None):
            self.comms.update()
        self.runtime += time.perf_counter() - t0

    def done(self):
        return self.state.step >= self.steps or not (self.state.fire == BURNING).any()

    def run(self, record=False):
        from .render import snapshot
        self.frames = [snapshot(self)] if record else []
        while not self.done():
            self.tick()
            if record:
                self.frames.append(snapshot(self))
        return self

    def burned_ha(self):
        f = self.state.fire       # suppressed cells did burn before they were put out
        return int(((f == BURNING) | (f == BURNED) | (f == SUPPRESSED)).sum())

    def metrics(self):
        f = self.state.fire
        b = (f == BURNING) | (f == BURNED) | (f == SUPPRESSED)
        hr = self.risk >= np.quantile(self.risk[self.grid.burnable], 0.8)
        L = [u.log for u in self.units]
        return dict(burned_ha=int(b.sum()),
                    high_risk_burned_ha=int((b & hr).sum()),
                    value_burned=float(self.grid.value[b].sum()),
                    containment_min=self.contained_at if self.contained_at is not None else np.nan,
                    contained=self.contained_at is not None,
                    water_l=sum(l["water_l"] for l in L),
                    cells_treated=sum(l["cells"] for l in L),     # supplied units: capacity is counted in cells
                    travel_km=sum(l["dist_m"] for l in L) / 1000,
                    unit_active_h=sum(l["active"] for l in L) / 6,
                    refills=sum(l["refills"] for l in L),
                    retreats=sum(l["retreats"] for l in L),
                    breaks_built=int((self.state.fire == 5).sum()),
                    replans=getattr(self.strategy, "replans", 0),
                    runtime_s=round(self.runtime, 3))
