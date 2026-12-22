"""Communication and escalation (SIMULATED: nothing is ever sent outside Fireline).

Chain of command:  field units (engine / crew / drone / watchtower)
                   -> sector lead -> incident commander (the Fireline user) -> higher authority
Phases:            BEFORE (danger bulletin, readiness orders) / DURING (detection alert, dispatch orders,
                   30-min SITREPs, automatic escalations) / AFTER (containment, re-ignition watch,
                   after-action report)
Radio dead zones:  coverage = line of sight over the DEM from the command post and relay towers.
                   A unit outside coverage cannot send or receive; its messages queue until it moves
                   back into coverage or the relay drone is overhead.
CAP export:        escalations to the higher authority are also written as CAP 1.2 XML files with
                   status "Exercise" (a standard alert format; files are saved, never transmitted).
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np

from .belief import viewshed
from .geo import DEFAULT_AREA, cell_to_latlon
from .sim import BURNED, BURNING, SUPPRESSED

FLASH, URGENT, ROUTINE = "FLASH", "URGENT", "ROUTINE"
CMD, SECTOR, AUTH = "Incident Commander", "Sector Lead", "Higher Authority"
RADIO_RANGE = 60          # cells (6 km)
RELAY_RADIUS = 12         # cells: drone relays for units within 1.2 km
RELAY_SPEED = 40          # cells per 10 min (24 km/h average incl. hovering)
T0 = datetime(2026, 3, 1, 10, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))   # scenario clock (IST)


@dataclass
class Msg:
    id: int
    step: int
    phase: str
    priority: str
    frm: str
    to: str
    kind: str
    text: str
    needs_ack: bool = False
    delivered_step: int | None = None
    via: str | None = None
    escalation: bool = False
    cap_file: str | None = None

    @property
    def t_min(self):
        return self.step * 10


def danger_level(weather: dict, risk_mean: float) -> tuple[str, float]:
    """Simple fire-danger index from temperature, humidity, wind and fuel risk (0-100)."""
    t, rh, ws = weather.get("temp_c", 25), weather.get("rh_pct", 40), weather.get("wind_speed", 4)
    idx = float(np.clip(1.6 * (t - 10) + 0.9 * (60 - rh) + 3.0 * ws + 40 * risk_mean, 0, 100))
    lvl = ("LOW" if idx < 25 else "MODERATE" if idx < 45 else "HIGH" if idx < 65
           else "VERY HIGH" if idx < 80 else "EXTREME")
    return lvl, idx


def radio_coverage(g, cp=None, towers=None):
    """Cells with radio: line of sight to the command post (unit base, 10 m mast) or a relay tower (30 m)."""
    cp = tuple(g.base) if cp is None else cp
    towers = Comms._places(g)[0] if towers is None else towers
    cov = viewshed(g.elevation, cp, height=10.0, max_range=RADIO_RANGE)
    for t in towers:
        cov |= viewshed(g.elevation, t, height=30.0, max_range=RADIO_RANGE)
    return cov


class Comms:
    def __init__(self, world, relay=True, out_dir=None):
        self.w, self.relay = world, relay
        g = world.grid
        self.area = g.area or dict(DEFAULT_AREA, name="organisers' grid, real place not given: drawn at the Ooty test box"
                                   if g.spread else "SYNTHETIC test grid placed at the Ooty test box")
        self.cp = tuple(g.base)                                     # command post at the unit base
        self.towers, self.villages, self.settlement = self._places(g)
        self.coverage = radio_coverage(g, self.cp, self.towers)
        self.drone = tuple(self.cp)
        self.msgs: list[Msg] = []
        self.queue: list[Msg] = []
        self.offline_min = {u.id: 0 for u in world.units if u.kind != "drone"}
        self.flags = dict(detected=None, dispatched=None, ha50=False, ha150=False, contained=False,
                          resources=False, advised=set(), retreats=0, held=0, wind=None, mopup=0)
        self.out_dir = Path(out_dir) if out_dir else None
        self._seen_decisions = 0
        self._before()

    # ------------------------------------------------------------ places
    @staticmethod
    def _places(g):
        vill, towers, settle = [], [], None
        vj = Path("data/raw/open_core/villages.json")
        if g.area and vj.exists():
            d = json.loads(vj.read_text(encoding="utf-8"))
            vill = [dict(name=v["name"], cell=tuple(v["cell"])) for v in d["villages"]
                    if 0 <= v["cell"][0] < 64 and 0 <= v["cell"][1] < 64]
            towers = [tuple(t) for t in d.get("towers", [])]
            sp = Path("data/raw/open_core/settlement.npy")
            settle = np.load(sp) if sp.exists() else None
        if not towers:          # ASSUMED relay towers on the two highest, well-separated points
            hi = np.argsort(g.elevation.ravel())[::-1]
            t1 = tuple(int(x) for x in np.unravel_index(hi[0], g.elevation.shape))
            cand = [tuple(int(x) for x in np.unravel_index(i, g.elevation.shape)) for i in hi[:600]]
            t2 = max(cand, key=lambda x: (x[0] - t1[0]) ** 2 + (x[1] - t1[1]) ** 2)
            towers = [t1, t2]
        if not vill:            # ASSUMED settlements for the synthetic grid
            vill = [dict(name="Settlement A (invented for the exercise)", cell=(20, 40)),
                    dict(name="Settlement B (invented for the exercise)", cell=(40, 52))]
        return towers, vill, settle

    # ------------------------------------------------------------ messaging
    def _link(self, pos):
        if self.coverage[pos]:
            return "direct"
        if self.relay and math.dist(pos, self.drone) <= RELAY_RADIUS:
            return "drone relay"
        return None

    def send(self, frm, to, kind, text, priority=ROUTINE, phase="DURING", unit=None, needs_ack=False,
             escalation=False, cap=None):
        step = self.w.state.step if phase != "BEFORE" else -kind.count("x")   # BEFORE messages: negative time
        m = Msg(len(self.msgs) + 1, step, phase, priority, frm, to, kind, text, needs_ack, escalation=escalation)
        if phase == "BEFORE":
            m.step = {"danger_bulletin": -6, "readiness_order": -3}.get(kind, -1)
        self.msgs.append(m)
        if unit is None:                                           # command <-> authority: landline/satellite
            m.delivered_step, m.via = m.step, "command network"
        else:
            m.unit = unit
            self._try(m)
            if m.delivered_step is None:
                self.queue.append(m)
        if cap:
            m.cap_file = self._cap(m, **cap)
        return m

    def _try(self, m):
        u = next(x for x in self.w.units if x.id == m.unit)
        via = self._link(tuple(u.pos))
        if via:
            m.delivered_step, m.via = max(self.w.state.step, m.step), via

    # ------------------------------------------------------------ phases
    def _before(self):
        lvl, idx = danger_level(self.w.weather[0], float(np.mean(self.w.risk[self.w.grid.burnable])))
        self.danger = (lvl, idx)
        top = [v["name"] for v in self.villages[:3]]
        self.send(CMD, AUTH, "danger_bulletin",
                  f"Fire danger {lvl} (index {idx:.0f}/100) for {self.area['name']}. "
                  f"Weather: {self.w.weather[0].get('temp_c', 25):.0f}°C, RH {self.w.weather[0].get('rh_pct', 40):.0f}%, "
                  f"wind {self.w.weather[0]['wind_speed']:.0f} m/s from {self.w.weather[0]['wind_from']:.0f}°. "
                  f"Settlements to watch: {', '.join(top)}.", priority=URGENT if lvl in ("VERY HIGH", "EXTREME")
                  else ROUTINE, phase="BEFORE", escalation=True,
                  cap=dict(event="Fire danger bulletin", urgency="Future", severity="Moderate" if lvl in
                           ("LOW", "MODERATE") else "Severe", certainty="Possible", cells=None))
        for u in self.w.units:
            if u.kind == "drone":
                continue
            self.send(CMD, u.id, "readiness_order", f"{u.id}: stand by at base {self.cp}, full "
                      f"{'water' if u.kind == 'engine' else 'crew'} capacity, radio check.",
                      phase="BEFORE", unit=u.id, needs_ack=True)

    def update(self):
        w, st, f = self.w, self.w.state, self.flags
        step = st.step
        burning = st.fire == BURNING
        burned = (st.fire == BURNING) | (st.fire == BURNED) | (st.fire == SUPPRESSED)
        ha = int(burned.sum())

        # relay drone: fly to the out-of-contact unit that has waited longest
        if self.relay:
            waiting = [m for m in self.queue if getattr(m, "unit", None)]
            off = [u for u in w.units if u.kind != "drone" and not self.coverage[tuple(u.pos)]]
            tgt = None
            if waiting:
                tgt = next(u for u in w.units if u.id == min(waiting, key=lambda m: m.step).unit).pos
            elif off:
                tgt = off[0].pos
            if tgt is not None:
                d = math.dist(self.drone, tgt)
                k = min(1.0, RELAY_SPEED / max(d, 1e-9))
                self.drone = (int(round(self.drone[0] + (tgt[0] - self.drone[0]) * k)),
                              int(round(self.drone[1] + (tgt[1] - self.drone[1]) * k)))
        for u in w.units:
            if u.kind != "drone" and self._link(tuple(u.pos)) is None:
                self.offline_min[u.id] += 10
        for m in list(self.queue):
            self._try(m)
            if m.delivered_step is not None:
                self.queue.remove(m)

        # DURING: detection (watchtower line of sight, a unit within 3 cells, or the public at 3 ha)
        if f["detected"] is None and burning.any():
            rr, cc = np.nonzero(burning)
            seen_tower = bool(self.coverage[rr, cc].any())
            near_unit = any(min(abs(u.pos[0] - r) + abs(u.pos[1] - c) for r, c in zip(rr, cc)) <= 3
                            for u in w.units if u.kind != "drone")
            if seen_tower or near_unit or ha >= 3:
                r, c = int(rr[0]), int(cc[0])
                lat, lon = cell_to_latlon(self.area, r, c)
                src = "Watchtower" if seen_tower else "Field unit" if near_unit else "Public report"
                f["detected"] = step
                self.send(src, CMD, "detection_alert", f"FIRE DETECTED at cell ({r},{c}) ≈ {lat:.4f}, {lon:.4f}. "
                          f"{ha} ha burning.", priority=FLASH)
                self.send(CMD, AUTH, "incident_opened", f"Incident opened at {lat:.4f}, {lon:.4f}. Danger level "
                          f"{self.danger[0]}. Units being dispatched.", priority=URGENT, escalation=True)
        # dispatch orders from the planner's decisions (with their reasons)
        for s_, text in w.decisions[self._seen_decisions:]:
            uid = text.split(" ")[0]
            if any(u.id == uid for u in w.units):
                self.send(CMD, uid, "dispatch_order", text, priority=URGENT, unit=uid, needs_ack=True)
                if f["dispatched"] is None:
                    f["dispatched"] = step
        self._seen_decisions = len(w.decisions)
        # 30-min SITREPs: unit -> sector lead -> commander
        if step % 3 == 0 and step > 0 and burning.any():
            for u in w.units:
                if u.kind == "drone":
                    continue
                if getattr(u, "failed", False):
                    self.send(u.id, SECTOR, "unit_status", f"{u.id} at {tuple(u.pos)}: UNIT DOWN.", unit=u.id)
                    continue
                self.send(u.id, SECTOR, "unit_status", f"{u.id} at {tuple(u.pos)}, task "
                          f"{(u.task or {}).get('type', 'idle')}, load {u.load:.0f}/{u.p['capacity']:.0f}"
                          f"{', cooling down' if u.cooldown else ''}.", unit=u.id)
            busy = sum(1 for u in w.units if u.task)
            front = int(w.engine.active_front(st).sum())
            self.send(SECTOR, CMD, "sitrep", f"SITREP t+{step * 10} min: {ha} ha burned, active front {front} "
                      f"cells, {busy}/{len(w.units)} units tasked, {len(self.queue)} messages waiting in dead zones.")
        # escalations to the higher authority
        if ha >= 50 and not f["ha50"]:
            f["ha50"] = True
            self.send(CMD, AUTH, "escalation", f"Fire exceeds 50 ha ({ha} ha). Escalating incident level.",
                      priority=URGENT, escalation=True)
        if ha >= 150 and not f["ha150"]:
            f["ha150"] = True
            self.send(CMD, AUTH, "resource_request", f"Fire exceeds 150 ha ({ha} ha). Requesting additional "
                      "engines and crews.", priority=FLASH, escalation=True,
                      cap=dict(event="Wildfire: resources requested", urgency="Immediate", severity="Severe",
                               certainty="Observed", cells=np.argwhere(burned)))
        wnow = w.weather_now
        if f["wind"] is not None:
            dd = abs((wnow["wind_from"] - f["wind"]["wind_from"] + 180) % 360 - 180)
            if dd > 30 or abs(wnow["wind_speed"] - f["wind"]["wind_speed"]) > 3:
                self.send(CMD, AUTH, "condition_change", f"Wind shift: now {wnow['wind_speed']:.0f} m/s from "
                          f"{wnow['wind_from']:.0f}° (was {f['wind']['wind_from']:.0f}°). Plan re-computed.",
                          priority=URGENT, escalation=True)
        f["wind"] = dict(wnow)
        retreats = sum(u.log["retreats"] for u in w.units)
        if retreats > f["retreats"]:
            self.send("Field unit", CMD, "safety_alert", f"SAFETY: {retreats - f['retreats']} unit(s) had to "
                      "retreat from fire.", priority=FLASH)
            self.send(CMD, AUTH, "safety_alert", "Unit safety event reported; crews withdrawn to safe cells.",
                      priority=FLASH, escalation=True)
            f["retreats"] = retreats
        held = len(getattr(w, "pending", {}))
        if held > f["held"]:
            self.send("Planner (AI)", CMD, "approval_needed", f"{held} low-confidence decision(s) held for "
                      "commander approval; drone asked to verify.", priority=URGENT)
        f["held"] = held
        engines = [u for u in w.units if u.kind in ("engine", "team")]
        if engines and all(u.cooldown or (u.task or {}).get("type") == "refill" for u in engines):
            if not f["resources"]:
                f["resources"] = True
                self.send(CMD, AUTH, "resource_request", "All units are cooling down at once: no one can work. "
                          "Requesting reinforcements." if engines[0].kind == "team" else "All engines refilling at "
                          "once: water supply is the bottleneck. Requesting a water tender.", priority=URGENT, escalation=True)
        else:
            f["resources"] = False
        # evacuation advisories: predicted arrival within 60 min at a settlement
        arr = getattr(w.strategy, "last", {}).get("arrival")
        if arr is None and burning.any():
            from .strategy import predict_arrival
            arr, _ = predict_arrival(w.engine, st, wnow, 90.0)
        if arr is not None:
            for v in self.villages:
                r, c = v["cell"]
                win = arr[max(0, r - 2):r + 3, max(0, c - 2):c + 3]
                eta = float(np.nanmin(win)) if np.isfinite(win).any() else np.inf
                if eta <= 60 and v["name"] not in f["advised"]:
                    f["advised"].add(v["name"])
                    self.send(CMD, AUTH, "evacuation_advisory", f"EVACUATION ADVISORY: fire predicted to reach "
                              f"{v['name']} in about {eta:.0f} min.", priority=FLASH, escalation=True,
                              cap=dict(event="Wildfire: evacuation advisory", urgency="Immediate",
                                       severity="Extreme", certainty="Likely", cells=np.array([[r, c]]),
                                       area_desc=v["name"]))
        # AFTER: containment + re-ignition watch
        if w.contained_at is not None and not f["contained"]:
            f["contained"] = True
            self.send(CMD, AUTH, "containment", f"Fire CONTAINED at t+{w.contained_at} min, {ha} ha. "
                      "Mop-up and re-ignition watch started.", priority=URGENT, phase="AFTER", escalation=True,
                      cap=dict(event="Wildfire contained", urgency="Past", severity="Moderate",
                               certainty="Observed", cells=np.argwhere(burned)))
        if f["contained"] and f["mopup"] < 3 and burning.any():
            f["mopup"] += 1
            self.send("Drone D1", CMD, "reignition_watch", f"Re-ignition watch {f['mopup']}/3: "
                      f"{int(burning.sum())} cells still smouldering inside the line.", phase="AFTER")

    # ------------------------------------------------------------ CAP 1.2
    def _cap(self, m, event, urgency, severity, certainty, cells=None, area_desc=None):
        sent = (T0 + timedelta(minutes=m.t_min)).isoformat(timespec="seconds")
        if cells is not None and len(cells):
            pts = [cell_to_latlon(self.area, int(r), int(c)) for r, c in cells]
            lat = float(np.mean([p[0] for p in pts])); lon = float(np.mean([p[1] for p in pts]))
            rad = max(0.3, 0.1 * math.sqrt(len(pts)) + 0.2)
        else:
            lat, lon, rad = self.area["center_lat"], self.area["center_lon"], 3.5
        ident = f"fireline-exercise-{m.id:04d}"
        xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2">
  <identifier>{ident}</identifier>
  <sender>fireline-simulation@localhost</sender>
  <sent>{sent}</sent>
  <status>Exercise</status>
  <msgType>Alert</msgType>
  <scope>Restricted</scope>
  <restriction>SIMULATION ONLY - generated by Fireline, not an operational warning</restriction>
  <note>Simulated incident; nothing was transmitted.</note>
  <info>
    <language>en-IN</language>
    <category>Fire</category>
    <event>{escape(event)}</event>
    <urgency>{urgency}</urgency>
    <severity>{severity}</severity>
    <certainty>{certainty}</certainty>
    <senderName>Fireline incident commander (simulated)</senderName>
    <headline>{escape(m.text[:120])}</headline>
    <description>{escape(m.text)}</description>
    <instruction>EXERCISE - no action required.</instruction>
    <area>
      <areaDesc>{escape(area_desc or self.area['name'])}</areaDesc>
      <circle>{lat:.5f},{lon:.5f} {rad:.2f}</circle>
    </area>
  </info>
</alert>
"""
        name = f"{ident}.xml"
        self.cap_docs = getattr(self, "cap_docs", {})
        self.cap_docs[name] = xml
        return name

    # ------------------------------------------------------------ outputs
    def metrics(self):
        f, d = self.flags, [m for m in self.msgs if getattr(m, "unit", None) and m.phase == "DURING"]
        delays = [(m.delivered_step - m.step) * 10 for m in d if m.delivered_step is not None]
        first_burn = 0
        return dict(detect_min=None if f["detected"] is None else (f["detected"] - first_burn) * 10,
                    dispatch_min=None if f["dispatched"] is None else f["dispatched"] * 10,
                    messages=len(self.msgs), radio_messages=len(d),
                    delivered_pct=round(100 * len(delays) / max(len(d), 1), 1),
                    mean_delay_min=round(float(np.mean(delays)), 1) if delays else 0.0,
                    max_delay_min=max(delays) if delays else 0,
                    undelivered=len(self.queue),
                    offline_unit_min=sum(self.offline_min.values()),
                    escalations=sum(m.escalation for m in self.msgs),
                    cap_files=len(getattr(self, "cap_docs", {})),
                    coverage_pct=round(100 * float(self.coverage.mean()), 1),
                    relay=self.relay)

    def feed(self):
        import pandas as pd
        rows = [dict(t_min=m.t_min, phase=m.phase, priority=m.priority, frm=m.frm, to=m.to, kind=m.kind,
                     text=m.text, via=m.via or "WAITING (dead zone)",
                     delay_min=None if m.delivered_step is None else (m.delivered_step - m.step) * 10,
                     escalation=m.escalation, cap=m.cap_file or "") for m in self.msgs]
        return pd.DataFrame(rows)

    def sitrep(self):
        w = self.w
        m = w.metrics()
        last = [x for x in self.msgs if x.kind == "sitrep"]
        L = [f"# SITREP (SIMULATED) — t+{w.state.step * 10} min", "",
             f"- Area: {self.area['name']}", f"- Fire danger: {self.danger[0]} ({self.danger[1]:.0f}/100)",
             f"- Burned: {m['burned_ha']} ha · contained: {'yes' if m['contained'] else 'no'}",
             f"- Units: " + ", ".join(f"{u.id} {(u.task or {}).get('type', 'idle')}" for u in w.units),
             f"- Messages waiting in radio dead zones: {len(self.queue)}"]
        if last:
            L += ["", "Latest sector report: " + last[-1].text]
        return "\n".join(L)

    def after_action(self):
        w, cm = self.w, self.metrics()
        m = w.metrics()
        L = ["# After-action report (SIMULATED)", "",
             f"**Area:** {self.area['name']} · **Strategy:** {w.strategy.name} · **Seed:** {w.seed}",
             f"**Outcome:** {m['burned_ha']} ha burned, " +
             (f"contained at {m['containment_min']:.0f} min" if m["contained"] else "not contained in the horizon") +
             f", water used {m['water_l']:.0f} L, units travelled {m['travel_km']:.1f} km.", "",
             "## Communications", "",
             f"- Fire detected after {cm['detect_min']} min; first dispatch at {cm['dispatch_min']} min.",
             f"- Radio coverage of the area: {cm['coverage_pct']}% (line of sight from the command post and "
             f"{len(self.towers)} relay towers).",
             f"- Unit radio messages: {cm['radio_messages']}, delivered {cm['delivered_pct']}%, mean delay "
             f"{cm['mean_delay_min']} min (max {cm['max_delay_min']} min).",
             f"- Units out of contact: {cm['offline_unit_min']} unit-minutes "
             f"(drone relay {'ON' if self.relay else 'OFF'}).",
             f"- Escalations to higher authority: {cm['escalations']}; CAP exercise files: {cm['cap_files']}.", "",
             "## Timeline (FLASH and URGENT)", "", "| t (min) | priority | from → to | message |", "|---|---|---|---|"]
        for x in self.msgs:
            if x.priority in (FLASH, URGENT) and x.kind != "dispatch_order":
                L.append(f"| {x.t_min} | {x.priority} | {x.frm} → {x.to} | {x.text} |")
        aud = getattr(w, "audit", [])
        if aud:
            L += ["", "## Decisions audit", "",
                  f"{len(aud)} logged decisions: " + ", ".join(f"{k} {v}" for k, v in
                                                              _count([a['actor'] for a in aud]).items())]
        L += ["", "## Lessons", "",
              "- Messages queued in dead zones delay orders; keep the relay drone over units working in valleys.",
              "- Review held low-confidence decisions: were they right to wait for verification?",
              "", "Label: SIMULATED exercise. CAP files have status Exercise and were never transmitted."]
        return "\n".join(L)

    def save(self, out_dir):
        out = Path(out_dir); (out / "cap").mkdir(parents=True, exist_ok=True)
        self.feed().to_csv(out / "messages.csv", index=False)
        (out / "sitrep.md").write_text(self.sitrep(), encoding="utf-8")
        (out / "after_action_report.md").write_text(self.after_action(), encoding="utf-8")
        for name, xml in getattr(self, "cap_docs", {}).items():
            (out / "cap" / name).write_text(xml, encoding="utf-8")
        return out


def _count(xs):
    d = {}
    for x in xs:
        d[x] = d.get(x, 0) + 1
    return d


def compare_relay(grid, scenario="wind_shift", seeds=4, risk=None, out="reports/comms.md"):
    """Drone relay on vs off under identical conditions."""
    import pandas as pd
    from .world import World
    rows = []
    for s in range(seeds):
        for relay in (False, True):
            w = World(grid, scenario, "optimised", seed=s, risk=risk)
            w.comms = Comms(w, relay=relay)
            w.run()
            rows.append(dict(seed=s, relay=relay, burned_ha=w.burned_ha(), **{k: v for k, v in w.comms.metrics().items()
                                                                         if k != "relay"}))
    df = pd.DataFrame(rows)
    t = df.groupby("relay")[["offline_unit_min", "mean_delay_min", "max_delay_min", "delivered_pct",
                             "undelivered", "burned_ha", "escalations", "cap_files"]].mean().round(1)
    md = ["# Communications: radio dead zones and drone relay (SIMULATED)", "",
          f"Scenario `{scenario}`, {seeds} seeds, identical conditions. Radio coverage of the grid: "
          f"{df['coverage_pct'].iloc[0]}% (line of sight from command post + relay towers).", "",
          "| drone relay | unit-minutes out of contact | mean message delay (min) | max delay (min) | "
          "delivered % | still waiting | burned ha | escalations | CAP files |", "|---|---|---|---|---|---|---|---|---|"]
    md += [f"| {'ON' if k else 'OFF'} | {r.offline_unit_min} | {r.mean_delay_min} | {r.max_delay_min} | "
           f"{r.delivered_pct} | {r.undelivered} | {r.burned_ha} | {r.escalations} | {r.cap_files} |"
           for k, r in t.iterrows()]
    md += ["", "Burned area is the same with or without relay here because units act on their last order; "
           "the relay changes how current the commander's picture is and how fast orders arrive."]
    Path(out).write_text("\n".join(md), encoding="utf-8")
    return t
