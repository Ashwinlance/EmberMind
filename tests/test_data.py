"""Task 5: keys never leak, FIRMS cleaning, box picking, fire-season training, real-grid scenarios."""
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import requests

from fireline import keys
from fireline.grid import synthetic_nilgiris
from fireline.world import SCENARIOS, scenario_for

ROOT = Path(__file__).resolve().parents[1]
OPEN = ROOT / "data" / "raw" / "open"
SECRET = "TESTKEY0123456789abcdef9f3c"


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_keys_round_trip_and_mask(tmp_path, monkeypatch):
    monkeypatch.delenv("FIRMS_MAP_KEY", raising=False)
    f = tmp_path / "keys.env"
    keys.save({"FIRMS_MAP_KEY": SECRET}, f)
    assert keys.get("FIRMS_MAP_KEY", f) == SECRET
    assert keys.status(f)["FIRMS_MAP_KEY"] == "set (••••9f3c)"
    monkeypatch.setenv("FIRMS_MAP_KEY", "ENVKEY000000x")           # environment overrides the file
    assert keys.get("FIRMS_MAP_KEY", f) == "ENVKEY000000x"
    monkeypatch.delenv("FIRMS_MAP_KEY")
    keys.save({"FIRMS_MAP_KEY": ""}, f)                               # empty string removes it
    assert keys.get("FIRMS_MAP_KEY", f) is None


def test_keys_file_is_in_project_folder():
    assert keys.KEYS_FILE == ROOT / "keys.env"


def test_redact_hides_key(tmp_path, monkeypatch):
    monkeypatch.delenv("FIRMS_MAP_KEY", raising=False)
    f = tmp_path / "keys.env"
    keys.save({"FIRMS_MAP_KEY": SECRET}, f)
    msg = keys.redact(f"HTTPSConnectionPool: Max retries with url: /api/area/csv/{SECRET}/VIIRS", f)
    assert SECRET not in msg and "••••9f3c" in msg


def test_firms_errors_never_show_the_key(monkeypatch, capsys):
    ff = load_script("fetch_firms")
    monkeypatch.setattr(ff.time, "sleep", lambda s: None)
    url = f"{ff.API}/area/csv/{SECRET}/VIIRS_SNPP_SP/76.2,11.2,77.1,11.7/10/2024-01-01"

    def boom(u, timeout):                       # requests quotes the full URL in its error text
        raise requests.ConnectionError(f"Max retries exceeded with url: {u}")
    monkeypatch.setattr(ff.requests, "get", boom)
    with pytest.raises(SystemExit) as e:
        ff.get(url, SECRET)
    assert SECRET not in str(e.value) and "••••9f3c" in str(e.value)

    class Busy:                                  # four "429 busy" replies: used to crash (err undefined)
        status_code, text = 429, f"rate limit for key {SECRET}"
    monkeypatch.setattr(ff.requests, "get", lambda u, timeout: Busy())
    with pytest.raises(SystemExit) as e:
        ff.get(url, SECRET)
    assert SECRET not in str(e.value)
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err


def test_firms_keeps_vegetation_fires_only():
    ff = load_script("fetch_firms")
    df = pd.DataFrame(dict(latitude=[11.4] * 4, type=[0, 2, 1, np.nan]))
    assert list(ff.vegetation_only(df)["type"].fillna(-1)) == [0, -1]


def test_model_trains_on_fire_season_only(tmp_path):
    from fireline.model import train
    g = synthetic_nilgiris()
    days = pd.date_range("2025-01-01", "2026-12-31", freq="D")
    pd.DataFrame(dict(date=days.strftime("%Y-%m-%d"), temp_max=28.0, rh_min=30.0, wind_max=5.0,
                      rain_mm=0.0)).to_csv(tmp_path / "daily_weather.csv", index=False)
    cells = np.argwhere(g.burnable)[:25]
    dates = ["2025-02-10"] * 10 + ["2025-07-10"] * 15      # 10 fire-season fires, 15 in July
    pd.DataFrame(dict(date=dates, row=cells[:, 0], col=cells[:, 1])).to_csv(
        tmp_path / "historical_ignitions.csv", index=False)
    model, _, _ = train(g, raw=tmp_path, out_reports=tmp_path, out_models=tmp_path)
    assert model is None                                  # too few fires -> honest fallback
    assert "(10 cell-days in total" in (tmp_path / "model_metrics.md").read_text(encoding="utf-8")


@pytest.mark.skipif(not list(OPEN.glob("*WorldCover*Map.tif")) or not list(OPEN.glob("Copernicus_DSM_10_*_DEM.tif")),
                    reason="open land-cover / DEM tiles not on this machine")
def test_pick_box_finds_cluster_and_stays_on_data(tmp_path):
    fo = load_script("fetch_open_data")
    rng = np.random.default_rng(0)
    n = 400
    days = pd.date_range("2018-01-01", periods=n, freq="D").strftime("%Y-%m-%d")
    lat = np.r_[11.45 + rng.normal(0, 0.008, n // 2), rng.uniform(11.2, 11.7, n // 2)]
    lon = np.r_[76.55 + rng.normal(0, 0.008, n // 2), rng.uniform(76.2, 77.1, n // 2)]
    pd.DataFrame(dict(latitude=lat, longitude=lon, acq_date=days, confidence="n")).to_csv(tmp_path / "f.csv", index=False)
    top, info = fo.rank_boxes(firms_csv=tmp_path / "f.csv")
    W, S, E, N = info["search_area"]
    assert E <= 77.0 and N <= 11.7                        # inside the DEM tile and the downloaded area
    best = top[0]
    assert abs(best["center_lat"] - 11.45) < 0.03 and abs(best["center_lon"] - 76.55) < 0.03
    hl = 3200 / 111_320
    for i, a in enumerate(top):                           # different places: no two boxes overlap
        assert S <= a["center_lat"] - hl and a["center_lat"] + hl <= N + 1e-6
        for b in top[i + 1:]:
            assert abs(a["center_lat"] - b["center_lat"]) >= 2 * hl - 1e-9 or \
                abs(a["center_lon"] - b["center_lon"]) >= 2 * hl * 0.99


def test_real_scenarios_apply_only_to_their_grid(tmp_path):
    g = synthetic_nilgiris()
    f = tmp_path / "real_scenarios.json"
    f.write_text(json.dumps(dict(grid_hash="not-this-grid", scenarios=dict(steady=dict(ignition=[5, 5])))))
    assert scenario_for(g, "steady", f)["ignition"] == SCENARIOS["steady"]["ignition"]
    f.write_text(json.dumps(dict(grid_hash=g.data_hash(), scenarios=dict(
        long_burn=dict(ignition=[20, 40], wind_from=200.0, roster=dict(n_engines=2, n_crews=1))))))
    sc = scenario_for(g, "long_burn", f)
    assert sc["ignition"] == (20, 40) and sc["wind_from"] == 200.0 and sc["roster"]["n_crews"] == 1
    assert SCENARIOS["long_burn"]["ignition"] == (10, 42)  # built-in values untouched


def test_osm_skips_mirror_that_answers_200_with_an_error_page(tmp_path, monkeypatch, capsys):
    fo = load_script("fetch_open_data")
    monkeypatch.setattr(fo, "OUT", tmp_path)

    class Resp:
        def __init__(self, text):
            self.status_code, self.text = 200, text

        def json(self):
            return json.loads(self.text)
    answers = iter([Resp("<html><p>Error: runtime error: open64 ...</p></html>"),     # mirror with a broken db
                    Resp(json.dumps({"elements": [{"type": "node", "lat": 11.4, "lon": 76.6, "tags": {}}]}))])
    monkeypatch.setattr(fo.requests, "post", lambda *a, **k: next(answers))
    fo.fetch_osm(dict(center_lat=11.455, center_lon=76.655))
    saved = json.loads((tmp_path / "osm.json").read_text(encoding="utf-8"))
    assert len(saved["elements"]) == 1                                             # the second server's data
    assert "without data" in capsys.readouterr().out
