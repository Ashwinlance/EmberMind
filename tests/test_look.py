"""The realistic look (trial page): local, credited, small, labelled, and it never touches the simulation."""
import copy
import re

import numpy as np
import pytest

from fireline.grid import synthetic_nilgiris
from fireline.realistic import HERE
from fireline.world import SCENARIOS, World
from scripts.fetch_look import GROUNDS, SHRUBS, SKY, TREES
from scripts.look_trial import FILES, LOOK, look_files, page

GRID = synthetic_nilgiris()


@pytest.fixture(scope="module")
def frames():
    return World(GRID, next(iter(SCENARIOS)), "baseline", seed=0, steps=8).run(record=True).frames


def test_pictures_are_stored_here_small_and_credited():
    files = [p for p in LOOK.iterdir() if p.is_file()]
    assert sum(p.stat().st_size for p in files) < 60e6
    credits = (LOOK / "CREDITS.md").read_text(encoding="utf-8")
    assert "CC0" in credits and all(name in credits for name in [*TREES, *SHRUBS, *GROUNDS, SKY])
    info = look_files()["info"]
    assert info["models"] == TREES + SHRUBS and set(info["size"]) == set(info["models"]) and len(info["ground_mean"]) == len(GROUNDS)


def test_our_scene_code_loads_nothing_from_the_internet():
    for f in FILES[1:]:
        code = (HERE / f).read_text(encoding="utf-8")
        assert not re.search(r"https?://|\bfetch\(|XMLHttpRequest|WebSocket|\bimport\b", code), f


def test_page_is_labelled_and_leaves_the_run_unchanged(frames):
    before = copy.deepcopy(frames)
    html = page(GRID, frames, "BASELINE", 3)
    assert "SIMULATED" in html and "illustrative" in html and "Exact cells" in html
    for a, b in zip(before, frames):
        assert (np.asarray(a["fire"]) == np.asarray(b["fire"])).all() and a["burned"] == b["burned"]
        assert str(a["units"]) == str(b["units"])


def test_the_edge_value_is_the_same_everywhere():
    code = (HERE / "drone_shaders.js").read_text(encoding="utf-8")
    assert code.count("#define EDGE") == 1                                # ground, trees and flames agree where the fire ends
