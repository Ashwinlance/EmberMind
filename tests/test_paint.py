"""The realistic 2D map is only a picture: every cell must still show its own simulated state."""
import numpy as np
import pytest

from fireline.geo import H, W
from fireline.grid import synthetic_nilgiris
from fireline.paint import PX, flat_map, jpeg_url, paint_frame, rough_cells, smoke_cover
from fireline.render import legend_html
from fireline.sim import BREAK, BURNED, BURNING, SUPPRESSED, UNBURNED

GRID = synthetic_nilgiris()
GREEN = np.full((H * PX, W * PX, 3), (60, 140, 40), np.float32)          # a plain ground, so every colour can be told apart


def centres(img):
    """The 2 x 2 pixels in the middle of every cell, averaged: 64 x 64 x 3."""
    a = img.reshape(H, PX, W, PX, 3).astype(float)
    return a[:, PX // 2 - 1:PX // 2 + 1, :, PX // 2 - 1:PX // 2 + 1].mean((1, 3))


@pytest.fixture(scope="module")
def mixed():
    fire = np.random.default_rng(3).choice([UNBURNED, BURNING, BURNED, SUPPRESSED, BREAK], (H, W), p=[.4, .15, .15, .15, .15])
    return dict(fire=fire, heat=np.where(fire == BURNING, 300.0, 0), weather=dict(wind_speed=6, wind_from=270))


def test_every_cell_centre_belongs_to_its_own_cell():
    own = centres(np.repeat(rough_cells(H * PX)[..., None], 3, -1))[..., 0]
    assert (own == np.arange(H * W).reshape(H, W)).all()                 # rough edges never reach the middle of a cell


def test_the_picture_shows_the_simulated_state_of_every_cell(mixed):
    like = {BURNING: lambda r, g, b: (r > 150) & (r > 1.6 * b), BURNED: lambda r, g, b: (r < 95) & (g < 95) & (abs(r - b) < 20),
            SUPPRESSED: lambda r, g, b: (b > 1.25 * r) & (b > .8 * g), BREAK: lambda r, g, b: (r > g) & (g > b) & (r < 1.8 * b)}
    for state, test in like.items():                                      # one state at a time: 600 cells of it, scattered
        here = mixed["fire"] == state
        shown = test(*np.moveaxis(centres(paint_frame(GREEN, dict(mixed, fire=here * state), smoke=False)), -1, 0))
        assert shown[here].mean() > .97 and shown[~here].mean() < .02, state


def test_painting_changes_neither_the_ground_nor_the_simulation(mixed):
    ground, fire = GREEN.copy(), mixed["fire"].copy()
    layer = np.random.default_rng(1).random((H, W)); kept = layer.copy()
    paint_frame(ground, mixed, layer)
    assert (ground == GREEN).all() and (mixed["fire"] == fire).all() and (layer == kept).all()
    calm = dict(fire=np.zeros((H, W), int), heat=np.zeros((H, W)))
    assert (paint_frame(GREEN, calm) == GREEN).all()                      # no fire: exactly the ground


def test_hotter_cells_are_brighter_and_the_layer_is_never_fire_coloured():
    fire = np.zeros((H, W), int); fire[10:14] = BURNING
    heat = np.zeros((H, W)); heat[10:14] = np.array([50, 150, 300, 800])[:, None]
    rows = centres(paint_frame(GREEN, dict(fire=fire, heat=heat), smoke=False))[10:14].sum(-1).mean(1)
    assert (np.diff(rows) > 0).all()
    over = paint_frame(GREEN, dict(fire=np.zeros((H, W), int)), np.ones((H, W))).astype(int)
    assert (over[..., 2] > over[..., 0]).mean() > .95                     # purple-ish


@pytest.mark.parametrize("wind_from, axis, sign", [(270, 1, 1), (90, 1, -1), (0, 0, 1), (180, 0, -1)])
def test_drawn_smoke_drifts_with_the_simulated_wind(wind_from, axis, sign):
    heat = np.zeros((H, W)); heat[32, 32] = 1
    s = smoke_cover(heat, 6, wind_from)
    middle = (np.indices(s.shape)[axis] * s).sum() / s.sum()
    assert sign * (middle - 64.5) > 4                                     # wind FROM the west (270): smoke goes east (+columns)


def test_painted_map_follows_the_land_cover_and_is_a_plain_picture():
    base = flat_map(GRID)
    assert base.shape == (H * PX, W * PX, 3) and base.min() >= 0 and base.max() <= 255
    lake = centres(base)[GRID.water]
    assert (lake[:, 2] > lake[:, 0]).mean() > .9 and jpeg_url(base).startswith("data:image/jpeg;base64,")
    html = legend_html("risk", "2D")
    for word in ("burning", "burned", "suppressed", "firebreak", "engine", "crew", "drone", "failed", "new fire", "risk"):
        assert word in html
