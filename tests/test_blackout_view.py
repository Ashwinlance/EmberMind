"""The Blackout tab only shows forecasts: blind scenarios have no "real fire", and the forecast never sees the truth."""
import numpy as np
import pytest

from fireline import blackout as B
from fireline import blackout_view as V
from fireline.grid import H, W, synthetic_nilgiris
from fireline.organisers import RAW
from fireline.sim import BURNED, BURNING

real = pytest.mark.skipif(not (RAW / "thermal_packets.csv").exists(), reason="organisers' packets not here")
GRID = synthetic_nilgiris()


def made_up(truth=True):
    a = {k: np.zeros((H, W), bool) for k in ("burning_now", "affected_now", "new_affected_3", "new_affected_6")}
    a["affected_now"][10:20, 10:20] = a["burning_now"][19, 10:20] = True
    a["new_affected_3"][20, 10:20] = a["new_affected_6"][20:22, 10:20] = True
    chance = {k: v * .8 for k, v in a.items()}
    chance["new_affected_3"] = chance["new_affected_3"] + .1             # some chance everywhere, also inside the burnt area
    return dict(chance=chance, yes=a, real=dict(a, burnable=np.ones((H, W), bool)) if truth else None)


def test_the_glow_is_the_forecast_chance_of_new_cells():
    m = made_up()
    g3, g6, edge = V.glow(m)
    new = ~m["yes"]["affected_now"]
    assert np.allclose(g3[new], m["chance"]["new_affected_3"][new]) and not g3[~new].any() and np.allclose(g6[new], m["chance"]["new_affected_6"][new])
    assert (edge[15, 15], round(edge[20, 15], 2), round(edge[21, 15], 2), edge[30, 30]) == (1, .67, .33, 0)      # now, +3, +6, never
    only3 = V.glow(m, (3,))
    assert not only3[1].any() and only3[2][21, 15] == 0 and only3[0].any()
    assert not any(x.any() for x in V.glow(m, ())[:2])


def test_no_truth_no_real_fire():
    assert not V.glow(made_up(truth=False))[2].any()


def test_the_picture_shows_the_estimate():
    a = made_up()["yes"]
    fr = V.as_frame(GRID, a["burning_now"], a["affected_now"], 54, dict(wind_speed=5, wind_from=90))
    assert ((fr["fire"] == BURNING) == a["burning_now"]).all() and (fr["fire"][10:19, 10:20] == BURNED).all()
    assert fr["burned"] == 100 and fr["step"] == 54 and fr["units"] == []


@real
def test_forecast_is_the_same_whatever_the_truth_says(monkeypatch):
    from fireline.pipeline import current_grid
    g = current_grid("organisers")
    if not g.spread:
        pytest.skip("the organisers' map is not built")
    calls, load = [], V.load_truth

    def turned(raw, cutoffs):
        calls.append(cutoffs)
        return {k: {n: a[::-1] for n, a in t.items()} for k, t in load(raw, cutoffs).items()}
    a = V.moment(g, "CAL01", 18, particles=20)
    monkeypatch.setattr(V, "load_truth", turned)
    b = V.moment(g, "CAL01", 18, particles=20)
    assert calls == [(18,)] and all((a["chance"][k] == b["chance"][k]).all() for k in B.YES) and a["scores"] != b["scores"]
    blind = V.moment(g, "BLIND01", 18, particles=20)
    assert blind["real"] is None and blind["scores"] is None and len(calls) == 1       # the truth file was not even opened
    assert list(V.available())[0] == "CAL01"
