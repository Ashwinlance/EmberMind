"""Backup video: the 12th-hour wind shift on the current grid, drawn with the app's own 3D view.

    python scripts/make_video.py              # long_burn (disruption at hour 12), seed 0, ~40 s, 1280 x 720
    python scripts/make_video.py --quick      # short low-resolution test clip
    python scripts/make_video.py --seed 3

Storyboard: orbit over the terrain with fire A burning -> hours 0-12 sped up -> hold at the disruption with
a caption -> the ADAPTED response (with the ORIGINAL strategy's burned area alongside) -> end card.
If fire 1 is already out at hour 12, it falls back to the steady case (disruption at hour 2) and says so.
Writes reports/video/<case>_wind_shift.mp4 (H.264) and poster.png. Offline: kaleido drives the Chrome
already on this laptop; imageio-ffmpeg brings its own ffmpeg. Every frame carries a SIMULATED watermark
and the REAL/ASSUMED line for the terrain layers.
"""
import argparse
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
import plotly.graph_objects as go  # noqa: E402

from fireline.disrupt import Disruption, run_comparison  # noqa: E402
from fireline.pipeline import current_grid, current_risk  # noqa: E402
from fireline.render3d import CAMERAS, terrain_figure, view_3d  # noqa: E402

OUT = Path("reports/video")
FPS = 15
BG, FG, WIND = "#0e1117", "#f0f0f0", "#4fc3f7"
CASES = {"long_burn": 72, "steady": 12}          # disruption step per case (hour 12 / hour 2)


def data_line(grid):
    """'Terrain REAL ... · fuel moisture ASSUMED' from the data manifest (synthetic grid: all ASSUMED)."""
    p = Path("data/raw/open_core/open_manifest.json")
    if grid.name != "processed_open_data" or not p.exists():
        return "Terrain, vegetation, weather: ASSUMED (synthetic test grid)"
    lay = json.loads(p.read_text(encoding="utf-8"))["layers"]

    def tag(k, name):
        v = lay.get(k, "MISSING")
        return f"{name} {v.split(':')[0]}"
    return " · ".join([tag("elevation", "terrain (Copernicus DEM)"), tag("vegetation", "vegetation (ESA WorldCover)"),
                       tag("weather", "weather (Open-Meteo)"), tag("fuel_moisture", "fuel moisture"),
                       "unit and fuel parameters ASSUMED"])


def clock(step):
    return f"hour {step // 6}:{(step % 6) * 10:02d}"


def camera(angle_deg, z=0.6, r=1.3):          # closer than the app: 16:9 frames are wide
    a = math.radians(angle_deg)
    return dict(eye=dict(x=r * math.cos(a), y=r * math.sin(a), z=z), up=dict(x=0, y=0, z=1))


A0 = math.degrees(math.atan2(CAMERAS["oblique"]["eye"]["y"], CAMERAS["oblique"]["eye"]["x"]))   # app's view


def dress(fig, title, sub, line, caption=None, w=1280, h=720):
    """Dark video layout + title, SIMULATED watermark, data line and an optional caption bar."""
    s = w / 1280
    ann = [dict(text=f"<b>{title}</b><br><span style='font-size:{int(15 * s)}px'>{sub}</span>", x=0.01, y=0.99,
                xref="paper", yref="paper", xanchor="left", yanchor="top", showarrow=False, align="left",
                font=dict(size=int(22 * s), color=FG)),
           dict(text="SIMULATED", x=0.99, y=0.99, xref="paper", yref="paper", xanchor="right", yanchor="top",
                showarrow=False, font=dict(size=int(26 * s), color="rgba(255,120,60,0.85)")),
           dict(text="simplified physics · not a forecast · nothing is dispatched",   # below the subtitle line
                x=0.99, y=0.905, xref="paper", yref="paper", xanchor="right", yanchor="top", showarrow=False,
                font=dict(size=int(12 * s), color="#bbbbbb")),
           dict(text=line, x=0.01, y=0.01, xref="paper", yref="paper", xanchor="left", yanchor="bottom",
                showarrow=False, font=dict(size=int(12 * s), color="#bbbbbb"))]
    if caption:
        ann.append(dict(text=f"<b>{caption}</b>", x=0.5, y=0.08, xref="paper", yref="paper", xanchor="center",
                        showarrow=False, bgcolor="rgba(122,31,0,0.9)", borderpad=8,
                        font=dict(size=int(20 * s), color="white")))
    fig.update_layout(width=w, height=h, paper_bgcolor=BG, plot_bgcolor=BG, title=None, annotations=ann,
                      margin=dict(l=0, r=0, t=0, b=0))
    return fig


def seed_summary(case, at):
    """Original vs adapted over all seeds from reports/wind_shift.csv (None if that report is missing)."""
    p, g = Path("reports/wind_shift.csv"), Path("data/processed/grid_stack.npz")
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


def end_card(case, at, seed, res, line, w=1280, h=720):
    runs = res["runs"]
    names = [k for k in ("original", "adapted", "baseline") if k in runs]
    vals = [runs[k]["metrics"]["additional_burned_ha"] for k in names]
    fig = go.Figure(go.Bar(x=[n.upper() for n in names], y=vals, text=[f"+{v:.0f} ha" for v in vals],
                           textposition="outside", marker_color=["#9a9a9a", "#ff7a1a", "#5a6b8c"][:len(names)],
                           textfont=dict(color=FG, size=int(20 * w / 1280))))
    s = seed_summary(case, at)
    allseeds = (f"All {s['n']} seeds (reports/wind_shift.md): original +{s['orig']:.0f} ha, adapted +{s['adapt']:.0f} ha "
                f"on average; adapted better in {s['better']}, worse in {s['worse']}." if s else
                "Run python run_all.py for the all-seeds result (reports/wind_shift.md).")
    s_ = w / 1280
    fig.update_layout(xaxis=dict(color=FG, tickfont=dict(size=int(18 * s_)), domain=[0.08, 0.97]),
                      yaxis=dict(color=FG, title=dict(text="additional burned after the shift (ha)",
                                                      font=dict(size=int(16 * s_))),
                                 tickfont=dict(size=int(14 * s_)), gridcolor="#333",
                                 range=[0, max(vals + [1]) * 1.25], domain=[0.12, 0.8]),
                      font=dict(color=FG))
    return dress(fig, f"After the shift: this run (seed {seed})", allseeds, line, w=w, h=h)   # margins 0: paper = frame


def storyboard(grid, case="long_burn", seed=0, risk=None, quick=False, w=1280, h=720, exag=2.5):
    """[(figure, n_video_frames)] for the whole clip. Runs the comparison once (record=True)."""
    at = CASES[case]
    res = run_comparison(grid, case, seed, Disruption(at_step=at), steps=144, risk=risk, record=True)
    if not res["fire1_active"] and case == "long_burn":
        print(f"long_burn: fire 1 is already out at hour 12 on this grid (seed {seed}); using steady at hour 2")
        return storyboard(grid, "steady", seed, risk, quick, w, h, exag)
    base, line = terrain_figure(grid), data_line(grid)
    prefix, R = res["prefix_frames"], res["runs"]
    ev, b0 = R["adapted"]["event"], res["burned_at_disruption"]
    sec = (lambda s: max(1, round(s * FPS)))          # seconds -> video frames
    stride = 6 if quick else 1
    shots = []

    def shot(fr, title, sub, cam, caption=None, ign=None):
        f = view_3d(base, grid, fr, None, ign, exaggeration=exag)
        f.update_layout(scene_camera=cam)
        return dress(f, title, sub, line, caption, w, h)

    def wind(fr):
        x = fr["weather"]
        return f"wind {x['wind_speed']:.0f} m/s from {x['wind_from']:.0f}°"

    head = f"Fireline · {case} · 12th-hour wind shift" if case == "long_burn" else f"Fireline · {case} · wind shift at hour 2"
    # 1. orbit with fire A burning
    fa = prefix[min(6, len(prefix) - 1)]
    n_orbit = 4 if quick else 24
    for i in range(n_orbit):
        shots.append((shot(fa, head, f"{clock(fa['step'])} · fire A burning · {wind(fa)}",
                           camera(A0 - 40 + 40 * i / max(n_orbit - 1, 1))), sec(4 / n_orbit)))
    # 2. hours 0 .. disruption, sped up
    pre = prefix[::stride]
    for fr in pre:
        shots.append((shot(fr, head, f"{clock(fr['step'])} · {fr['burned']} ha burned · {wind(fr)}", camera(A0)),
                      sec(8 / len(pre))))
    # 3. hold at the disruption
    wb, wa = ev["wind_before"], ev["wind_after"]
    cap = (f"{clock(at)}: wind turns from {wb[1]:.0f}° to {wa[1]:.0f}°, {wb[0]:.0f} to {wa[0]:.0f} m/s"
           + (f" · {ev['failed_unit']} fails" if ev["failed_unit"] else "")
           + (" · fire B starts ★" if ev["ignition"] else ""))
    fr0 = R["adapted"]["frames"][0]
    shots.append((shot(fr0, head, f"{clock(fr0['step'])} · the disruption hits · {wind(fr0)}", camera(A0), cap,
                       ev["ignition"]), sec(3)))
    poster = len(shots) - 1
    # 4. adapted response, original's number alongside
    fa_, fo = R["adapted"]["frames"], R["original"]["frames"]
    post = list(range(1, len(fa_)))[::stride]
    for k, j in enumerate(post):
        fr = fa_[j]
        orig = fo[min(j, len(fo) - 1)]["burned"] - b0
        shots.append((shot(fr, "ADAPTED strategy after the shift",
                           f"{clock(fr['step'])} · {wind(fr)} · additional burned: adapted +{fr['burned'] - b0} ha, "
                           f"original +{orig} ha (same conditions, forked run)",
                           camera(A0 + 25 * k / max(len(post) - 1, 1)), ign=ev["ignition"]),
                      sec(20 / len(post))))
    # 5. end card
    shots.append((end_card(case, at, seed, res, line, w, h), sec(4)))
    return shots, poster, case


def render(shots, poster, path, w, h, batch=12):
    """PNG per shot (kaleido) -> MP4. Frames are kept next to the output, not in %TEMP% (a temp cleaner or
    sleep can remove them mid-run), and the MP4 is written to a .part file that replaces the old video only
    once it is complete, so a failed run never destroys a good video."""
    import imageio.v2 as imageio
    import plotly.io as pio
    path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    part = path.with_name(path.stem + ".part.mp4")
    with tempfile.TemporaryDirectory(dir=path.parent, prefix=".frames_") as tmp:
        files = [str(Path(tmp) / f"f{i:04d}.png") for i in range(len(shots))]
        for i in range(0, len(shots), batch):
            pio.write_images([s[0] for s in shots[i:i + batch]], files[i:i + batch], width=w, height=h)
            done = min(i + batch, len(shots))
            print(f"  rendered {done}/{len(shots)} images ({time.time() - t0:.0f} s)", flush=True)
        missing = [f for f in files if not Path(f).exists()]
        if missing:
            raise RuntimeError(f"{len(missing)} frame images went missing before encoding (first: {missing[0]}); "
                               f"the existing {path.name} is unchanged")
        try:
            with imageio.get_writer(part, fps=FPS, codec="libx264", quality=8, pixelformat="yuv420p",
                                    macro_block_size=8) as v:
                for f, (_, n) in zip(files, shots):
                    img = imageio.imread(f)[..., :3]
                    for _ in range(n):
                        v.append_data(img)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        os.replace(part, path)
        pp = path.parent / ("poster_quick.png" if path.stem.endswith("_quick") else "poster.png")
        pp.write_bytes(Path(files[poster]).read_bytes())
    secs = sum(n for _, n in shots) / FPS
    print(f"wrote {path} ({secs:.0f} s video, {len(shots)} images, {time.time() - t0:.0f} s) and {pp}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", choices=list(CASES), default="long_burn")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--quick", action="store_true", help="short 640 x 360 test clip")
    a = ap.parse_args()
    os.chdir(ROOT)                                      # data/ and reports/ paths are relative to the project
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    w, h = (640, 360) if a.quick else (1280, 720)
    grid = current_grid()
    risk, _ = current_risk(grid)
    print(f"grid: {grid.name} · {data_line(grid)}")
    shots, poster, case = storyboard(grid, a.case, a.seed, risk, a.quick, w, h)
    render(shots, poster, OUT / f"{case}_wind_shift{'_quick' if a.quick else ''}.mp4", w, h)


if __name__ == "__main__":
    main()
