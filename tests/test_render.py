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
    assert not np.array_equal(np.asarray(fig.data[0].surfacecolor), np.asarray(base.data[0].surfacecolor))
    assert "http" not in fig.to_json()                                               # offline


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
