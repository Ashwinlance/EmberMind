"""Task 7: 3D view builds offline, only recolours per step, wind cone and failed unit drawn right."""
import numpy as np

from fireline.disrupt import Disruption, apply
from fireline.grid import synthetic_nilgiris
from fireline.render import snapshot
from fireline.render3d import BURN0, HEAT_BINS, cell_codes, terrain_figure, view_3d, wind_vector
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
    assert "http" not in fig.to_json()                                               # offline


def test_3d_colours_are_per_cell_so_neighbours_never_blend():
    base = terrain_figure(G)
    m = base.data[0]
    assert m.type == "mesh3d" and m.intensitymode == "cell"
    code = cell_codes(G, np.zeros_like(G.veg))
    inten = np.asarray(m.intensity)
    assert len(inten) == 2 * code.size == len(m.i)                                   # 2 triangles per cell
    assert np.array_equal(inten[:code.size], code.ravel() + 0.5)                     # exact code, no mixing
    assert np.array_equal(inten[code.size:], code.ravel() + 0.5)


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
