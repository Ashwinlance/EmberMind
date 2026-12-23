"""One run in the realistic view as a single web page that needs neither the app nor the internet (open it in Chrome or Edge).

    python scripts/look_trial.py                                        # -> reports/look/organisers.html
    python scripts/look_trial.py --map nilgiris --step 24 --flat

Drawing only: it plays the frames of a normal simulation run. Don't share the page of the organisers' map."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fireline import realistic  # noqa: E402
from fireline.pipeline import current_grid, current_risk  # noqa: E402
from fireline.world import World  # noqa: E402


def page(grid, runs, titles, **kw):
    """`runs` and the options are those of realistic.scene_data()."""
    data = realistic.scene_data(realistic.ground(grid), runs, titles, inline=True, **kw)
    put = json.dumps(data).replace("</", "<\\/")
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><title>EmberMind: realistic view (SIMULATED)</title><style>body{margin:0;background:#111}'
            f'.fl{{height:100vh!important;border-radius:0!important}}</style><body><div id="h"></div><script>window.DATA={put}</script><script type="module">'
            f'{realistic.scene_js()}\nwindow.v = new FireScene(document.querySelector("#h")); v.update(DATA);</script></body></html>')


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", default="organisers")
    ap.add_argument("--scenario", default=None)
    ap.add_argument("--strategy", default="baseline")
    ap.add_argument("--step", type=int, default=28)
    ap.add_argument("--flat", action="store_true", help="start with the satellite view")
    a = ap.parse_args()
    grid = current_grid(a.map)
    scenario = a.scenario or dict(nilgiris="steady").get(a.map, "strong")
    frames = World(grid, scenario, a.strategy, seed=0, steps=72, risk=current_risk(grid)[0]).run(record=True).frames
    f = Path("reports/look") / f"{a.map}.html"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(page(grid, {"run": frames}, {"run": f"{a.strategy.upper()} · {scenario} wind"}, start=min(a.step, len(frames) - 1), flat=a.flat), encoding="utf-8")
    print(f"{f}  {f.stat().st_size / 1e6:.1f} MB")
