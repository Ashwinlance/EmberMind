"""The Realistic view only draws the simulation: these tests check it is given exactly what was simulated."""
import base64
import json
import re
import zlib
from pathlib import Path

import numpy as np
import pytest

from fireline import realistic as R
from fireline.disrupt import Disruption, apply as disrupt_apply
from fireline.geo import H, W, bounds, load_area
from fireline.grid import synthetic_nilgiris
from fireline.render import arrival_layer, fire_labels
from fireline.sim import BURNED, BURNING, SUPPRESSED, UNBURNED
from fireline.world import World

ROOT = Path(__file__).resolve().parents[1]
GRID = synthetic_nilgiris()


def unpack(text, dtype=np.uint8):
    return np.frombuffer(zlib.decompress(base64.b64decode(text)), dtype)


@pytest.fixture(scope="module")
def frames():
    return World(GRID, "steady", "optimised", seed=0, steps=24).run(record=True).frames


def test_every_cell_state_reaches_the_picture_unchanged(frames):
    codes = unpack(R.run_data(frames, "x")["codes"]).reshape(len(frames), H, W)
    for c, fr in zip(codes, frames):
        burning = c >= R.BURNING0
        assert (burning == (fr["fire"] == BURNING)).all()                 # flames exactly on the burning cells
        assert (c[~burning] == fr["fire"][~burning]).all()                # and every other state kept
        assert c.max() <= R.BURNING0 + 3
    assert codes[-1].astype(int).tolist() != codes[0].astype(int).tolist()


def test_numbers_units_and_wind_are_the_simulated_ones(frames):
    steps = R.run_data(frames, "x")["steps"]
    for s, fr in zip(steps, frames):
        assert s["t"] == fr["step"] * 10 and s["burned"] == fr["burned"]
        assert s["burned"] == np.isin(fr["fire"], (BURNING, BURNED, SUPPRESSED)).sum()
        assert s["wind"] == [round(fr["weather"]["wind_speed"], 1), round(fr["weather"]["wind_from"], 1)]
        assert [u[0] for u in s["units"]] == [u["id"] for u in fr["units"]]
        assert all(abs(u[2] - v["pos"][0]) < .01 and abs(u[3] - v["pos"][1]) < .01 for u, v in zip(s["units"], fr["units"]))


def test_water_and_digging_are_drawn_only_where_a_unit_really_works(frames):
    steps, water, dug = R.run_data(frames, "x")["steps"], 0, 0
    for i, s in enumerate(steps):
        for u, v in zip(s["units"], frames[i]["units"]):
            if not u[5]:
                continue
            kind, r, c = u[5]
            assert not v.get("failed") and max(abs(r - v["pos"][0]), abs(c - v["pos"][1])) <= 2.5      # within reach of the unit
            if v["act"][0] == "suppress":
                water += kind == 1; assert frames[i - 1]["fire"][r, c] == BURNING                      # it was burning before the step
            else:
                dug += 1; assert kind == 2 and frames[i - 1]["fire"][r, c] == UNBURNED
    assert water > 5 and not any(u[5] for u in steps[0]["units"])


def test_recording_pictures_does_not_change_the_simulation(frames):
    w = World(GRID, "steady", "optimised", seed=0, steps=24).run()
    assert w.burned_ha() == frames[-1]["burned"] and (w.state.fire == frames[-1]["fire"]).all()


def test_layer_is_one_map_or_one_per_step(frames):
    assert R.run_data(frames, "x")["layers"] is None
    risk = np.linspace(0, 1, H * W).reshape(H, W)
    one = unpack(R.run_data(frames, "x", risk)["layers"])
    assert len(one) == H * W and abs(one.reshape(H, W) / 255 - risk).max() < .003
    assert len(unpack(R.run_data(frames, "x", arrival_layer)["layers"])) == H * W * len(frames)
    base = World(GRID, "steady", "baseline", seed=0, steps=3).run(record=True).frames
    assert R.run_data(base, "x", arrival_layer)["layers"] is None         # the baseline predicts nothing


def test_scene_ids_only_change_when_something_changed(frames):
    land = R.ground(GRID, folder="no/such/folder")
    a = R.scene_data(land, {"r": frames}, {"r": "R"}, start=0)
    b = R.scene_data(land, {"r": frames}, {"r": "R"}, start=5)            # only the page's slider moved
    c = R.scene_data(land, {"r": frames}, {"r": "R"}, np.ones((H, W)))    # only the colour layer changed
    d = R.scene_data(land, {"r": frames[:-1]}, {"r": "R"})
    assert a["id"] == b["id"] and a["runs_id"] == b["runs_id"] == c["runs_id"] != d["runs_id"] and a["id"] != c["id"]
    assert len(json.dumps(a)) < 3e6
    assert "illustrative" in a["note"] and "100 m cells" in a["note"] and "SIMULATED" in (R.HERE / "scene.js").read_text(encoding="utf-8")


def test_without_photo_the_grid_itself_is_painted():
    d = R.ground(GRID, folder="no/such/folder")
    assert not d["real"] and "no photo" in d["label"]
    assert d["around"]["invented"] and "hills outside the white line are invented" in d["label"]
    z = unpack(d["heights"], "<u2").reshape(d["n"], d["n"]) / 10
    at = ((np.arange(H) + .5) / H * (d["n"] - 1)).round().astype(int)
    mine = GRID.elevation - GRID.elevation.min()
    assert np.abs(z[np.ix_(at, at)] - mine).mean() < 15                   # same hills as the simulation


@pytest.mark.skipif(not (ROOT / "data/raw/open/satellite_box.jpg").exists(), reason="photo not downloaded")
def test_photo_and_heights_belong_to_the_simulated_box():
    from fireline.pipeline import current_grid
    info = json.loads((ROOT / "data/raw/open/satellite_box.json").read_text(encoding="utf-8"))
    assert np.allclose(info["bounds"], bounds(load_area()), atol=1e-6)
    g = current_grid("nilgiris")
    if g.name != "processed_open_data":
        pytest.skip("the real grid is not built")
    d = R.ground(g, ROOT / "data/raw/open")
    assert d["real"] and info["date"] in d["label"] and d["around"]
    assert "invented" not in d["around"] and "invented" not in d["label"]
    assert R.flat_ground(g, ROOT / "data/raw/open")[1] == d["label"]
    for f in (R.ground(GRID, ROOT / "data/raw/open")["label"], R.flat_ground(GRID, ROOT / "data/raw/open")[1]):
        assert "no photo" in f                                            # never a real photo on another map
    water = unpack(d["water"]).reshape(320, 320).reshape(H, 5, W, 5).mean((1, 3)) / 255
    assert water[g.water].mean() > .5 and water[~g.water].mean() < .05    # the drawn lake is the grid's lake


def test_merged_fires_are_called_a_plus_b():
    fire = np.zeros((H, W), int)
    fire[10, 10:20], fire[40, 40:44] = BURNING, BURNING
    fr = dict(fire=fire, first=(10, 10))
    assert sorted(n for *_, n in fire_labels(fr, (40, 40))) == ["A", "B (new)"]
    fire[10:41, 19] = BURNED; fire[40, 19:41] = BURNED                    # they burn into each other
    assert [n for *_, n in fire_labels(fr, (40, 40))] == ["A + B"]
    assert [n for *_, n in fire_labels(fr)] == ["A"]


def test_live_incident_keeps_its_identity_through_a_disruption():
    w = World(GRID, "steady", "optimised", seed=0, steps=40)
    for _ in range(12):
        w.tick()
    disrupt_apply(w, Disruption(at_step=w.state.step))
    from fireline.render import snapshot
    fr, land = snapshot(w), R.ground(GRID, folder="no/such/folder")
    ign = w.events[-1]["ignition"]
    d = R.scene_data(land, {"i": [fr]}, {"i": "INCIDENT"}, ignition=ign, live="7")
    run = d["runs"][0]
    assert d["live"] == "7" and run["star"] == list(ign) and sum(u[4] for u in run["steps"][0]["units"]) == 1


def test_scene_loads_nothing_from_the_internet():
    js = "\n".join((R.HERE / f).read_text(encoding="utf-8") for f in R.SCENE_FILES)
    assert all((R.HERE / f).exists() for f in ("textures.js", "shaders.js", "scene.js")) and len(R.SCENE_FILES) == 3
    assert not re.findall(r"https?://|\bfetch\(|XMLHttpRequest|\bimport\s*\(|^import ", js, re.M)
    assert "export default function" in js and R.scene_js().index("REVISION") < R.scene_js().index("class FireScene")
    assert "MIT" in (R.HERE / "three.LICENSE.txt").read_text(encoding="utf-8")
