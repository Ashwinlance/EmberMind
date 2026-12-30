"""Task 7: 3D view builds offline, only recolours per step, wind cone and failed unit drawn right."""
import tomllib
from pathlib import Path

import numpy as np
import plotly.graph_objects as go
import plotly.io as pio

from fireline.disrupt import Disruption, apply
from fireline.grid import synthetic_nilgiris
from fireline.comms import Comms, radio_coverage
from fireline.render import arrival_layer, snapshot
from fireline.render3d import (BURN0, CODES, HEAT_BINS, animate_3d, camera, cell_codes, terrain_figure, view_3d,
                               wind_vector)
from fireline.sim import BURNING
from fireline.world import World

G = synthetic_nilgiris()


def test_3d_view_recolours_without_rebuilding_terrain():
    w = World(G, "steady", "optimised", seed=0)
    for _ in range(6):
        w.tick()
    base = terrain_figure(G)
    fig = view_3d(base, G, snapshot(w))
    assert np.array_equal(np.asarray(fig.data[0].z), np.asarray(base.data[0].z))     # same mesh
    assert np.array_equal(np.asarray(fig.data[0].i), np.asarray(base.data[0].i))
    assert not np.array_equal(np.asarray(fig.data[0].intensity), np.asarray(base.data[0].intensity))
    assert "://" not in fig.to_json()                                                # offline: no URLs
    cfg = tomllib.loads((Path(__file__).parents[1] / ".streamlit/config.toml").read_text(encoding="utf-8"))
    assert cfg["browser"]["gatherUsageStats"] is False                               # Streamlit sends nothing out
    assert cfg["server"]["showEmailPrompt"] is False                                 # and starts without a question


def test_3d_colours_are_per_cell_so_neighbours_never_blend():
    base = terrain_figure(G)
    m = base.data[0]
    assert m.type == "mesh3d" and m.intensitymode == "cell"
    code = cell_codes(G, np.zeros_like(G.veg))
    inten = np.asarray(m.intensity)
    assert len(inten) == 2 * code.size == len(m.i)                                   # 2 triangles per cell
    assert np.array_equal(inten[:code.size], code.ravel())                           # exact code, no mixing
    assert np.array_equal(inten[code.size:], code.ravel())
    assert (m.cmin, m.cmax) == (-0.5, len(CODES) - 0.5)                               # code k = colour band k


def test_burning_intensity_bins_ordered():
    fire = np.full(G.veg.shape, BURNING)
    heat = np.zeros(G.veg.shape); heat[0, :4] = [50, 150, 300, 800]
    c = cell_codes(G, fire, heat)[0, :4]
    assert list(c) == [BURN0, BURN0 + 1, BURN0 + 2, BURN0 + 3] and len(HEAT_BINS) == 3


def test_wind_cone_points_downwind_and_flips_after_disruption():
    assert np.allclose(wind_vector(270, 5), (5, 0), atol=1e-9)      # from west -> blows east
    w = World(G, "steady", "optimised", seed=0)
    for _ in range(3):
        w.tick()
    u0 = [t for t in view_3d(terrain_figure(G), G, snapshot(w)).data if t.type == "cone"][0]
    apply(w, Disruption(at_step=w.state.step))
    w.tick()
    fr = snapshot(w)
    fig = view_3d(terrain_figure(G), G, fr)
    u1 = [t for t in fig.data if t.type == "cone"][0]
    assert u0.u[0] * u1.u[0] + u0.v[0] * u1.v[0] < 0                 # reversed
    down = [t for t in fig.data if t.name == "failed"][0]
    assert down.marker.symbol == "x" and down.marker.color == "#9a9a9a"


def test_one_palette_covers_every_state_and_unit_in_2d_and_3d():
    from fireline.agents import UNIT_TYPES
    from fireline.render import FIRE_RGB, PALETTE, UNIT_STYLE, legend_html
    from fireline.render3d import CODES
    from fireline.sim import BREAK, BURNED, SUPPRESSED
    assert set(FIRE_RGB) == {BURNING, BURNED, SUPPRESSED, BREAK}
    assert set(UNIT_TYPES) <= set(UNIT_STYLE)                           # every unit kind has a symbol + colour
    colours3d = {tuple(c) for _, c in CODES}
    for k in ("burned", "suppressed", "firebreak", "water", "grass"):
        assert tuple(PALETTE[k]) in colours3d                            # 3D uses the same colours as 2D
    assert all(tuple(c) in colours3d for c in PALETTE["burning"])
    html = legend_html("risk")
    for word in ("burning", "burned", "engine", "crew", "drone", "failed", "new fire", "risk"):
        assert word in html


def test_2d_burning_cells_show_intensity_and_overlay_is_not_fire_coloured():
    from fireline.render import PALETTE, base_rgb, frame_rgb
    fire = np.zeros(G.veg.shape, int); fire[0, :4] = BURNING
    heat = np.zeros(G.veg.shape); heat[0, :4] = [50, 150, 300, 800]
    img = frame_rgb(base_rgb(G), fire, heat=heat)
    assert [tuple(img[0, c]) for c in range(4)] == [tuple(c) for c in PALETTE["burning"]]
    over = frame_rgb(base_rgb(G), np.zeros_like(fire), layer=np.ones(G.veg.shape))
    r, g, b = (over[..., i].astype(int) for i in range(3))
    assert (b >= g).mean() > 0.95                                        # purple-ish, never orange like fire


def test_kpi_header_numbers():
    from fireline.render import kpis, wind_arrow
    assert (wind_arrow(270), wind_arrow(90), wind_arrow(0), wind_arrow(180)) == ("→", "←", "↓", "↑")
    w = World(G, "steady", "optimised", seed=0)
    for _ in range(3):
        w.tick()
    apply(w, Disruption(at_step=w.state.step))
    k = kpis(snapshot(w))
    assert k["units_down"] == 1 and k["units_active"] <= k["units_total"] - 1
    assert k["contained_min"] is None and k["burned_ha"] == w.burned_ha()


def test_animation_steps_runs_together_and_stays_small():
    w1 = World(G, "steady", "optimised", seed=0); w2 = World(G, "steady", "baseline", seed=0)
    f1, f2 = [], []
    for _ in range(12):
        w1.tick(); w2.tick(); f1.append(snapshot(w1)); f2.append(snapshot(w2))
    fig = animate_3d(terrain_figure(G), G, {"baseline": f2, "optimised": f1}, stride=2)
    assert len(fig.frames) == 7                                                # 0, 2, ..., 10 and the last (11)
    assert {fig.data[i].scene for i in fig.frames[0].traces} == {"scene", "scene2"}   # both runs in every frame
    assert all(len(f.data) == len(fig.frames[0].traces) for f in fig.frames)
    assert fig.frames[0].data[0].type == "mesh3d" and fig.frames[0].data[0].x is None   # colours only, no geometry
    assert "://" not in fig.to_json()                                         # offline: no URLs
    one = animate_3d(terrain_figure(G), G, {"optimised": f1}, stride=1)       # one run, 12 frames
    per_frame = len(one.to_json()) - len(go.Figure(one.data, one.layout).to_json())
    assert len(one.to_json()) + per_frame / 12 * (144 - 12) < 3e6               # 144 frames of one run < 3 MB


def test_follow_fire_camera_looks_at_the_fire():
    fire = np.zeros(G.veg.shape, int); fire[10:13, 50:53] = BURNING           # north-east corner
    c = camera("follow fire", fire)["center"]
    assert c["x"] > 0.2 and c["y"] > 0.2
    assert camera("follow fire", np.zeros_like(fire)) == camera("oblique")   # nothing burning: default view


def test_animation_picks_a_stride_that_keeps_the_page_small():
    w = World(G, "steady", "optimised", seed=0); f = [snapshot(w)]
    for _ in range(72):
        w.tick(); f.append(snapshot(w))
    fig = animate_3d(terrain_figure(G), G, {"a": f, "b": f, "c": f})          # 3 runs x 73 steps
    assert len(fig.frames) * 3 <= 160 + 3 and len(fig.to_json()) < 3e6


def test_trails_keep_the_last_hour_and_end_at_the_unit():
    w = World(G, "steady", "optimised", seed=0)
    for _ in range(10):
        w.tick()
    fr = snapshot(w)
    for u in fr["units"]:
        assert len(u["trail"]) == 6 and tuple(u["trail"][-1]) == tuple(u["pos"])
    ft = view_3d(terrain_figure(G), G, fr)
    tr = next(d for d in ft.data if d.name == "trails")
    assert sum(x is None for x in tr.x) == len(fr["units"])                  # one segment per unit


def test_predicted_arrival_layer_comes_from_the_planner_only():
    o = World(G, "steady", "optimised", seed=0); b = World(G, "steady", "baseline", seed=0)
    for _ in range(3):
        o.tick(); b.tick()
    fo, fb = snapshot(o), snapshot(b)
    L = arrival_layer(fo)
    assert L is not None and 0 <= L.min() and L.max() <= 1 and L[fo["fire"] == BURNING].min() > 0.8   # predicted at step start
    assert arrival_layer(fb) is None                         # nearest-fire baseline predicts nothing


def test_radio_layer_is_the_same_coverage_the_comms_model_uses():
    w = World(G, "steady", "optimised", seed=0)
    cov = radio_coverage(G)
    assert np.array_equal(cov, Comms(w).coverage) and 0 < cov.mean() < 1   # some dead zones, not all


def test_charts_leave_room_for_the_axis_numbers():
    for name in ("fireline_light", "fireline_dark"):
        lay = pio.templates[name].layout
        for ax in (lay.xaxis, lay.yaxis):
            assert ax.automargin and ax.title.standoff          # else margins of 0 cut the axis numbers off
