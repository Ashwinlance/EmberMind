"""Backup video: the 12th-hour wind shift on the current grid, filmed in the app's own Realistic view.

    python scripts/make_video.py              # long_burn (disruption at hour 12), seed 0, ~40 s, 1280 x 720
    python scripts/make_video.py --quick      # short low-resolution test clip
    python scripts/make_video.py --seed 3

Storyboard: fly out from fire A -> hours 0-12 sped up -> hold at the disruption with a caption -> the ORIGINAL and
the ADAPTED strategy side by side under the same conditions -> end card with the result of this run and of all seeds.
If fire 1 is already out at hour 12, it falls back to the steady case (disruption at hour 2) and says so.
Writes reports/video/<case>_wind_shift.mp4 (H.264) and poster.png. Offline: the Chrome already on this laptop draws
the frames (driven by choreographer, which comes with kaleido); imageio-ffmpeg brings its own ffmpeg. Every frame
carries a SIMULATED watermark and the REAL/ASSUMED line for the terrain layers.
"""
import argparse
import asyncio
import base64
import html
import json
import math
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from fireline.disrupt import Disruption, run_comparison  # noqa: E402
from fireline.sim import BURNING  # noqa: E402
from fireline.pipeline import MAPS, built_maps, current_grid, current_risk, grid_path, map_of, reports_dir  # noqa: E402
from fireline.realistic import ground, scene_data, scene_js  # noqa: E402

OUT = Path("reports/video")
FPS = 24
CASES = {"long_burn": 72, "steady": 12}          # disruption step per case (hour 12 / hour 2)


def cameras(first, now, second):
    """Cameras for this run's fires: WIDE over fire A; PAIR and PAIR2 over where it burns `now` and the new fire
    (tall halves need more distance)."""
    (r, c), (r1, c1), (r2, c2) = first, now, second or now
    far = 34 + 1.6 * math.hypot(r1 - r2, c1 - c2)
    both = dict(x=(c1 + c2) / 2 - 31.5, z=(r1 + r2) / 2 - 31.5, tilt=.92)
    return dict(x=c - 31.5, z=r - 31.5, tilt=1.02, d=34, turn=-.45), dict(both, d=far, turn=-.15), dict(both, d=far, turn=.08)


def data_line(grid):
    """'Terrain REAL ... · fuel moisture ASSUMED' from the data manifest (synthetic grid: all ASSUMED)."""
    if grid.units:
        return ("Terrain, land cover, fuel, weather and units: organisers' data · spread FITTED on their history · "
                "one cell treated per step ASSUMED")
    p = Path("data/raw/open_core/open_manifest.json")
    if grid.name != "processed_open_data" or not p.exists():
        return "Terrain, vegetation, weather: ASSUMED (synthetic test grid)"
    lay = json.loads(p.read_text(encoding="utf-8"))["layers"]

    def tag(k, name):
        v = lay.get(k, "MISSING")
        return f"{name} {v.split(':')[0]}"
    return " · ".join([tag("elevation", "terrain (Copernicus DEM)"), tag("vegetation", "vegetation (ESA WorldCover)"),
                       tag("weather", "weather (Open-Meteo)"), tag("fuel_moisture", "fuel moisture"),
                       "unit and fuel parameters ASSUMED", "roads, water © OpenStreetMap contributors (ODbL)"])


def clock(step):
    return f"hour {step // 6}:{(step % 6) * 10:02d}"


def seed_summary(case, at, name):
    """Original vs adapted over all seeds from this map's wind_shift.csv (None if that report is missing)."""
    p, g = reports_dir(name) / "wind_shift.csv", grid_path(name)
    if not p.exists() or (g.exists() and p.stat().st_mtime < g.stat().st_mtime):
        return None                       # missing, or older than the grid (another map's numbers)
    import pandas as pd
    df = pd.read_csv(p)
    df = df[(df.scenario == case) & (df.at_step == at) & df.strategy.isin(["original", "adapted"])]
    if df.empty:
        return None
    t = df.pivot_table(index="seed", columns="strategy", values="additional_burned_ha")
    return dict(n=len(t), orig=t.original.mean(), adapt=t.adapted.mean(),
                better=int((t.adapted < t.original).sum()), worse=int((t.adapted > t.original).sum()))


def glide(a, b, u):
    """Camera between a and b with a soft start and stop (u = 0..1)."""
    u = u * u * (3 - 2 * u)
    return {k: a[k] + (b[k] - a[k]) * u for k in a}


def storyboard(grid, case="long_burn", seed=0, risk=None, quick=False, h=720):
    """-> dict(acts, frames, poster, case, line). `acts` are scenes for look_scene.js; every video frame says which act,
    which (fractional) simulation step, which camera and which words. Runs the comparison once."""
    at = CASES[case]
    res = run_comparison(grid, case, seed, Disruption(at_step=at), steps=144, risk=risk, record=True)
    if not res["fire1_active"] and case == "long_burn":
        print(f"long_burn: fire 1 is already out at hour 12 on this grid (seed {seed}); using steady at hour 2")
        return storyboard(grid, "steady", seed, risk, quick, h)
    prefix, R = res["prefix_frames"], res["runs"]
    orig, adap, ev, b0 = R["original"]["frames"], R["adapted"]["frames"], R["adapted"]["event"], res["burned_at_disruption"]
    land = ground(grid)
    acts = [scene_data(land, {"a": prefix}, {"a": "OPTIMISED strategy"}, height=h, inline=True),
            scene_data(land, {"o": orig, "a": adap}, {"o": "ORIGINAL strategy", "a": "ADAPTED strategy"},
                       ignition=ev["ignition"], height=h, minutes="+{t} min", relative_time=True, inline=True)]
    frames, speed = [], .12 if quick else 1

    WIDE, PAIR, PAIR2 = cameras(prefix[0]["first"], np.argwhere(prefix[-1]["fire"] == BURNING).mean(0), ev["ignition"])

    def add(seconds, act, words, steps=(0, 0), cams=(WIDE, WIDE)):
        n = max(2, round(seconds * speed * FPS))
        for i in range(n):
            u = i / (n - 1)
            step = steps[0] + (steps[1] - steps[0]) * u
            frames.append(dict(act=act, step=round(step, 3), time=round(len(frames) / FPS, 3),
                               view=glide(*cams, u), **words(int(step))))

    def wind(fr):
        x = fr["weather"]
        return f"wind {x['wind_speed']:.0f} m/s from {x['wind_from']:.0f}°"

    head = f"EmberMind · {case} · " + ("12th-hour wind shift" if case == "long_burn" else "wind shift at hour 2")
    first = min(6, len(prefix) - 1)
    r, c = prefix[0]["first"]
    near = dict(x=c - 31.5, z=r - 31.5, tilt=1.16, d=21, turn=-1.0)
    # 1. fire A close up, then fly out; 2. the hours up to the disruption, sped up
    add(4, 0, lambda i: dict(title="EmberMind · Mission 01: The Fireline, Ooty Hacks", sub=f"{clock(prefix[i]['step'])} · fire A burning · {wind(prefix[i])}"),
        (first, first), (near, WIDE))
    add(8, 0, lambda i: dict(title=head, sub=f"{clock(prefix[i]['step'])} · {prefix[i]['burned']} ha burned · {wind(prefix[i])}"),
        (first, len(prefix) - 1), (WIDE, {**WIDE, "turn": -.25}))
    # 3. hold at the disruption
    wb, wa = ev["wind_before"], ev["wind_after"]
    cap = (f"{clock(at)}: wind turns from {wb[1]:.0f}° to {wa[1]:.0f}°, {wb[0]:.0f} to {wa[0]:.0f} m/s"
           + (f" · {ev['failed_unit']} fails" if ev["failed_unit"] else "")
           + (" · fire B starts ★" if ev["ignition"] else ""))
    poster = len(frames)
    add(3, 1, lambda i: dict(title=head, sub=f"{clock(at)} · the disruption hits · {wind(adap[0])}", caption=cap), cams=(PAIR, PAIR))
    # 4. both strategies from identical copies of the same moment
    n = max(len(orig), len(adap)) - 1

    def words(i):
        o, a = (f[min(i, len(f) - 1)] for f in (orig, adap))
        return dict(title="After the shift: same moment, same conditions, two strategies",
                    sub=f"{clock(at + i)} · {wind(a)} · burned since the shift: original +{o['burned'] - b0} ha, "
                        f"adapted +{a['burned'] - b0} ha")
    add(20, 1, words, (0, n), (PAIR, PAIR2))
    # 5. end card
    s, report = seed_summary(case, at, map_of(grid)), (reports_dir(map_of(grid)) / "wind_shift.md").as_posix()
    allseeds = (f"All {s['n']} seeds ({report}): original +{s['orig']:.0f} ha, adapted +{s['adapt']:.0f} ha "
                f"on average; adapted better in {s['better']}, worse in {s['worse']}." if s else
                f"Run python run_all.py for the all-seeds result ({report}).")
    bars = [[k.upper(), int(R[k]["metrics"]["additional_burned_ha"])] for k in ("original", "adapted", "baseline") if k in R]
    add(4, 1, lambda i: dict(title=f"After the shift: this run (seed {seed})", sub=allseeds, bars=bars), (n, n), (PAIR2, PAIR2))
    return dict(acts=acts, frames=frames, poster=poster, case=case, line=data_line(grid))


PAGE = """<!doctype html><meta charset="utf-8"><style>
body{margin:0;background:#0e1117;color:#f0f0f0;font-family:system-ui,sans-serif;overflow:hidden}
#v{position:relative;width:__W__px;height:__H__px;overflow:hidden}.act{position:absolute;inset:0;visibility:hidden}
#v .fl{border-radius:0}#v .fl .s,#v .fl .m{display:none!important}#v .fl .t,#v .fl .w{top:74px;zoom:var(--k)}
.o{position:absolute;z-index:5;text-shadow:0 1px 3px #000}#bar{left:0;right:0;top:0;height:calc(66px*var(--k));background:rgba(12,16,22,.80)}
#title{left:calc(14px*var(--k));top:calc(7px*var(--k));font-size:calc(22px*var(--k));font-weight:700}
#sub{left:calc(14px*var(--k));top:calc(37px*var(--k));font-size:calc(15px*var(--k))}
#mark{right:calc(14px*var(--k));top:calc(4px*var(--k));font-size:calc(26px*var(--k));font-weight:700;color:#ff8a50}
#mark2{right:calc(14px*var(--k));top:calc(40px*var(--k));font-size:calc(12px*var(--k));color:#ddd}
#line{left:0;right:0;bottom:0;padding:calc(6px*var(--k)) calc(14px*var(--k));font-size:calc(12px*var(--k));line-height:1.45;color:#ddd;background:rgba(12,16,22,.74)}
#cap{left:50%;transform:translateX(-50%);bottom:calc(74px*var(--k));padding:calc(10px*var(--k)) calc(16px*var(--k));border-radius:6px;background:rgba(140,34,0,.94);font-size:calc(20px*var(--k));font-weight:700;white-space:nowrap}
#end{inset:0;z-index:4;background:rgba(14,17,23,.93);display:none;align-items:flex-end;justify-content:center;gap:calc(110px*var(--k));padding-bottom:calc(90px*var(--k))}
#end div{text-align:center;font-size:calc(20px*var(--k));font-weight:600}#end i{display:block;width:calc(170px*var(--k));margin:8px auto}
</style><div id="v" style="--k:__K__"><div class="act"></div><div class="act"></div>
<div class="o" id="end"></div><div class="o" id="bar"></div><div class="o" id="title"></div><div class="o" id="sub"></div>
<div class="o" id="mark">SIMULATED</div><div class="o" id="mark2">simplified physics · not a forecast · nothing is dispatched</div>
<div class="o" id="cap"></div><div class="o" id="line">__LINE__</div></div>
<script>window.ACTS=__ACTS__</script><script type="module">__SCENE__
const $=s=>document.querySelector(s), hosts=[...document.querySelectorAll(".act")], views=[];
(async()=>{ for(const [i,d] of ACTS.entries()){ const v=new FireScene(hosts[i]); v.manual=true; await v.update(d); views.push(v); }
  let act=-1; window.draw=f=>{ hosts.forEach((h,i)=>h.style.visibility=i===f.act?"visible":"hidden");
    $("#title").textContent=f.title; $("#sub").textContent=f.sub; $("#cap").textContent=f.caption||""; $("#cap").style.display=f.caption?"":"none";
    const e=$("#end"), top=Math.max(1,...(f.bars||[]).map(b=>b[1])); e.style.display=f.bars?"flex":"none"; e.replaceChildren(...(f.bars||[]).map(([n,v],i)=>{ const d=document.createElement("div"), b=document.createElement("i");
      b.style.height=v/top*__H__*.55+"px"; b.style.background=["#9a9a9a","#ff7a1a","#5a6b8c"][i]; d.append(`+${v} ha`,b,n); return d; }));
    views[f.act].still({...f,gentle:act===f.act}); act=f.act; return true; }; window.ok=true; })().catch(e=>{window.bad=String(e.stack||e)});
</script>"""


def page(board, w, h):
    """The whole video as one local web page: window.draw(frame) shows one frame."""
    note = board["acts"][0]["note"]
    parts = dict(W=w, H=h, K=w / 1280, LINE=html.escape(board["line"]) + "<br>" + html.escape(note),
                 ACTS=json.dumps(board["acts"]).replace("</", "<\\/"), SCENE=scene_js())
    out = PAGE
    for k, v in parts.items():
        out = out.replace(f"__{k}__", str(v))
    return out


async def pictures(board, folder, w, h):
    """Yield one JPEG per frame from a headless Chrome."""
    import choreographer
    f = Path(folder) / "video.html"
    f.write_text(page(board, w, h), encoding="utf-8")
    async with choreographer.Browser(enable_gpu=True) as b:
        tab = await b.create_tab(f.resolve().as_uri())

        async def js(code):
            r = (await tab.send_command("Runtime.evaluate", dict(expression=code, returnByValue=True)))["result"]
            if "exceptionDetails" in r:
                raise RuntimeError(f"the scene failed: {r['exceptionDetails']}")
            return r["result"].get("value")
        await tab.send_command("Emulation.setDeviceMetricsOverride", dict(width=w, height=h, deviceScaleFactor=1, mobile=False))
        for _ in range(300):
            if await js("window.ok||window.bad||null"):
                break
            await asyncio.sleep(.1)
        if await js("window.ok") is not True:
            raise RuntimeError(f"the scene did not start: {await js('window.bad')}")
        for fr in board["frames"]:
            await js(f"draw({json.dumps(fr)})")
            shot = await tab.send_command("Page.captureScreenshot", dict(format="jpeg", quality=93))
            yield base64.b64decode(shot["result"]["data"])


def render(board, path, w, h):
    """Frames -> MP4. The MP4 is written to a .part file that replaces the old video only once it is complete, so a
    failed run never destroys a good video."""
    import imageio.v2 as imageio
    path.parent.mkdir(parents=True, exist_ok=True)
    t0, total, part = time.time(), len(board["frames"]), path.with_name(path.stem + ".part.mp4")

    async def film():
        done, poster = 0, None
        with tempfile.TemporaryDirectory(dir=path.parent, prefix=".frames_", ignore_cleanup_errors=True) as tmp:
            with imageio.get_writer(part, fps=FPS, codec="libx264", quality=None, pixelformat="yuv420p",
                                    macro_block_size=8, output_params=["-crf", "26", "-preset", "medium"]) as v:
                async for raw in pictures(board, tmp, w, h):
                    img = imageio.imread(raw)[..., :3]
                    v.append_data(img)
                    if done == board["poster"] + (total - board["poster"]) // 40:     # a moment into the hold
                        poster = img
                    done += 1
                    if done % 100 == 0 or done == total:
                        print(f"  filmed {done}/{total} frames ({time.time() - t0:.0f} s)", flush=True)
        if done != total:
            raise RuntimeError(f"only {done} of {total} frames were filmed; the existing {path.name} is unchanged")
        return poster
    try:
        poster = asyncio.run(film())
        os.replace(part, path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    pp = path.parent / ("poster_quick.png" if path.stem.endswith("_quick") else "poster.png")
    imageio.imwrite(pp, poster)
    print(f"wrote {path} ({total / FPS:.0f} s video, {total} frames, {time.time() - t0:.0f} s) and {pp}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", choices=list(CASES), default="long_burn")
    ap.add_argument("--map", choices=list(MAPS), default=built_maps()[0])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--quick", action="store_true", help="short 640 x 360 test clip")
    a = ap.parse_args()
    os.chdir(ROOT)                                      # data/ and reports/ paths are relative to the project
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    w, h = (640, 360) if a.quick else (1280, 720)
    grid = current_grid(a.map)
    risk, _ = current_risk(grid)
    print(f"grid: {grid.name} · {data_line(grid)}")
    board = storyboard(grid, a.case, a.seed, risk, a.quick, h)
    render(board, OUT / f"{board['case']}_wind_shift{'_quick' if a.quick else ''}.mp4", w, h)


if __name__ == "__main__":
    main()
