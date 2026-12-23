"""The realistic look as one trial page: the same burning moment as drone view (3D) and satellite view (2D). Works offline.

    python scripts/look_trial.py                 # organisers' map -> reports/look/trial_organisers.html (open it in Chrome or Edge)
    python scripts/look_trial.py --map nilgiris

Drawing only: it plays the frames of a normal simulation run and never feeds anything back. The app's tabs do not use it yet."""
import argparse
import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fireline import realistic  # noqa: E402
from fireline.pipeline import current_grid, current_risk  # noqa: E402
from fireline.world import World  # noqa: E402

LOOK = Path(__file__).resolve().parents[1] / "fireline" / "static" / "look"
FILES = ("three.min.js", "textures.js", "units3d.js", "drone_shaders.js", "drone.js", "drone_page.js")
NOTE = ("fire is computed on 100 m cells · the look of land, plants, flames, smoke and vehicles is illustrative, vehicles 1.6 x real size · {photo} · "
        "CC0 photos and tree models: Poly Haven")


def look_files():
    """The small baked pictures as data URLs, so that the page needs no server and no internet."""
    kind = dict(jpg="jpeg", webp="webp")
    d = {p.name: f"data:image/{kind[p.suffix[1:]]};base64,{base64.b64encode(p.read_bytes()).decode()}" for p in sorted(LOOK.iterdir()) if p.suffix[1:] in kind}
    return dict(d, info=json.loads((LOOK / "look.json").read_text(encoding="utf-8")))


def page(grid, frames, title, start):
    data = realistic.scene_data(realistic.ground(grid), dict(run=frames), dict(run=title))
    data["note"] = NOTE.format(photo=data["ground"]["label"])
    code = "\n".join((realistic.HERE / f).read_text(encoding="utf-8") for f in FILES)
    put = lambda d: json.dumps(d).replace("</", "<\\/")       # noqa: E731
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><title>EmberMind: realistic look, trial</title><body><script>{code}\n'
            f"lookTrial({put(data)}, {put(look_files())}, {start});</script></body></html>")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", default="organisers")
    ap.add_argument("--scenario", default=None)
    ap.add_argument("--strategy", default="baseline")
    ap.add_argument("--step", type=int, default=28)
    a = ap.parse_args()
    grid = current_grid(a.map)
    scenario = a.scenario or dict(nilgiris="steady").get(a.map, "strong")
    frames = World(grid, scenario, a.strategy, seed=0, steps=72, risk=current_risk(grid)[0]).run(record=True).frames
    out = Path("reports/look")
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"trial_{a.map}.html"
    f.write_text(page(grid, frames, f"{a.strategy.upper()} · {scenario} wind", min(a.step, len(frames) - 1)), encoding="utf-8")
    print(f"{f}  {f.stat().st_size / 1e6:.1f} MB")
