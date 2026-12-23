"""Blackout step 1: what the packet cleaning lets through, and that nothing from after the cutoff gets in."""
import numpy as np
import pandas as pd
import pytest

from fireline import packets as P
from fireline.organisers import RAW
from fireline.preprocess import Report

real = pytest.mark.skipif(not (RAW / "thermal_packets.csv").exists(), reason="organisers' packets not here")
CUTOFFS = (18, 30, 42, 54, 66)


@pytest.fixture(scope="module")
def raw():
    return P.load()


def heat_row(i, value, unit="fraction", source="DRONE_A", cell="C0100", event=0, arrives=0, scenario="X"):
    return dict(scenario_id=scenario, packet_id=f"T{i}", source_id=source, cell_id=cell, event_step=event,
                available_step=arrives, thermal_value=value, thermal_unit=unit, quality_hint=1.0)


def wind_row(i, frm, event, speed=8.0, unit="m/s", arrives=None):
    return dict(scenario_id="X", packet_id=f"W{i}", station_id="S1", event_step=event,
                available_step=event if arrives is None else arrives, x_m=0, y_m=0, wind_speed=speed, speed_unit=unit,
                wind_from_deg=frm, temp_c=25.0, humidity_pct=40.0)


def winds(turn=12, after=200.0, steps=24):
    return pd.DataFrame([wind_row(s * 3 + j, 70.0 if s < turn else after, s) for s in range(steps) for j in range(3)])


# ---- no leakage ----
def test_gate_uses_arrival_not_measurement():
    df = pd.DataFrame([heat_row(1, .5, event=5, arrives=9), heat_row(2, .5, event=5, arrives=10),
                       heat_row(3, .5, event=5, arrives=9, scenario="Y")])
    assert list(P.visible(df, "X", 9)["packet_id"]) == ["T1"]
    assert list(P.visible(df, "X", 8)["packet_id"]) == []


@real
@pytest.mark.parametrize("scenario", ["CAL01", "BLIND01", "BLIND02"])
def test_packets_after_the_cutoff_change_nothing(raw, scenario):
    """Replace every late packet with nonsense, and also remove them: the forecaster's input must stay identical."""
    thermal, weather = raw
    for k in (18, 42):
        want = P.prepare(thermal, weather, scenario, k)
        th, we = thermal.copy(), weather.copy()
        th.loc[th["available_step"] > k, ["thermal_value", "event_step"]] = [0.99, 1]
        we.loc[we["available_step"] > k, ["wind_from_deg", "wind_speed", "event_step"]] = [10.0, 39.0, 1]
        for t2, w2 in ((th, we), (thermal[thermal["available_step"] <= k], weather[weather["available_step"] <= k])):
            got = P.prepare(t2, w2, scenario, k)
            pd.testing.assert_frame_equal(got["heat"], want["heat"])
            assert got["wind"] == want["wind"] and got["turns"] == want["turns"]
            assert got["report"].items == want["report"].items


@real
def test_filtering_by_event_step_would_leak_thousands(raw):
    late = 0
    for df in raw:
        for s in df["scenario_id"].unique():
            for k in CUTOFFS:
                q = df[(df["scenario_id"] == s) & (df["event_step"] <= k)]
                late += (q["available_step"] > k).sum()
                assert (P.visible(df, s, k)["available_step"] <= k).all()
                assert (P.visible(df, s, k)["event_step"] <= k).all()        # nothing arrives before it is measured
    assert late > 10_000


# ---- cleaning ----
def test_heat_units_duplicates_and_faults():
    rows = [heat_row(1, 80.0, "pct"), heat_row(1, 80.0, "pct"), heat_row(2, 0.8), heat_row(3, -999.0), heat_row(4, np.nan),
            heat_row(5, 190.0, "pct"), heat_row(6, -0.35), heat_row(7, 1.35), heat_row(8, 0.5, source="DRONE_X"), heat_row(9, -999.0, "pct")]
    rep = Report()
    out = P.clean_thermal(pd.DataFrame(rows), rep)
    assert out["heat"].tolist() == [0.8, 0.8]
    n = {i["issue"]: i["count"] for i in rep.items}
    assert n["duplicate packets"] == 1 and n["no value"] == 1 and n["value coded as -999"] == 2 and n["unknown source"] == 1
    assert [v for k, v in n.items() if k.startswith("value outside")] == [3]
    assert out[["r", "c"]].iloc[0].tolist() == [62, 36]          # C0100: y = 1 row from the south edge, x = 36


def test_one_drifting_sensor_is_pulled_back_and_real_fire_is_not():
    rng = np.random.default_rng(0)
    rows = [dict(source_id=s, event_step=t, available_step=t, r=int(rng.integers(16)), c=int(rng.integers(16)),
                 heat=float(rng.normal(.15, .05) + (.25 if s == "DRONE_B" else 0))) for t in range(12) for s in P.SOURCES for _ in range(8)]
    rows += [dict(source_id="SAT_A", event_step=11, available_step=11, r=3, c=3, heat=.85)]
    out = P.remove_drift(pd.DataFrame(rows))
    late = out[out["event_step"] >= 6]
    assert late.loc[late["source_id"] == "DRONE_B", "drift"].median() > .2
    assert late.loc[late["source_id"] == "DRONE_A", "drift"].abs().median() < .05
    assert out["x"].iloc[-1] > .8


# ---- wind ----
def test_a_wind_shift_is_found_once_enough_packets_have_arrived():
    w = winds()
    wind, turns = P.wind_history(P.visible(w, "X", 20), 20, Report())
    assert turns == [12] and len(wind) == 21
    assert P.angle(wind[11]["wind_from"], 70) < 1 and P.angle(wind[12]["wind_from"], 200) < 1
    assert P.wind_history(P.visible(w, "X", 11), 11, Report())[1] == []


def test_broken_stations_do_not_make_a_shift():
    w = winds(turn=99)
    broken = pd.DataFrame([wind_row(900 + s, 250.0, s) for s in range(24)] + [wind_row(950 + s, 400.0, s, speed=95.0) for s in range(24)])
    wind, turns = P.wind_history(pd.concat([w, broken]), 23, Report())
    assert turns == [] and all(P.angle(x["wind_from"], 70) < 10 for x in wind)


def test_wind_in_kmh_and_no_packets_at_all():
    w = pd.DataFrame([wind_row(i, 90.0, i % 5, speed=36.0, unit="km/h") for i in range(20)])
    assert P.wind_history(w, 4, Report())[0][0]["wind_speed"] == pytest.approx(10.0)
    assert len(P.wind_history(w.iloc[:0], 4, Report())[0]) == 5


@real
def test_two_shifts_per_scenario_are_found(raw):
    for s in ("CAL01", "BLIND01", "BLIND02"):
        n = [len(P.prepare(*raw, s, k)["turns"]) for k in CUTOFFS]
        assert n == [0, 1, 1, 2, 2]
