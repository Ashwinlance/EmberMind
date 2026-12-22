"""Download every open dataset for the study area ONCE (run on your laptop, needs internet).
Fireline itself then runs offline from the saved files.

    python scripts/fetch_open_data.py                 # everything that is missing
    python scripts/fetch_open_data.py --only weather  # one source: dem, worldcover, weather, osm, firms
    python scripts/fetch_open_data.py --pick-box      # after FIRMS: list the 5 boxes with the most fires
    python scripts/fetch_open_data.py --pick-box --score-box A=11.45,76.60   # also score your own centres
    python scripts/fetch_open_data.py --pick-box 2    # move the study area to box 2 (or A; then run again)

Keys are read automatically from keys.env (or the app's Data setup tab):
    FIRMS_MAP_KEY     required for fire history
    OPENTOPO_API_KEY  optional (the DEM tile is downloaded without a key by default)
Sources without a required key are skipped with a message; everything else still runs.
Everything is saved to data/raw/open/ with a sources.json note (source, licence, date).
"""
import argparse
import json
import math
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import requests  # noqa: E402

try:                       # trust the OS certificate store (e.g. antivirus HTTPS scanning re-signs traffic);
    import truststore      # certificates are still verified, just against the same roots the browser uses
    truststore.inject_into_ssl()
except ImportError:
    pass

from fireline import keys  # noqa: E402
from fireline.geo import bounds, load_area, save_area  # noqa: E402

OUT = Path("data/raw/open")
UA = {"User-Agent": "Fireline-hackathon/1.0 (offline wildfire simulation; one-off download)"}


def note(name, **info):
    p = OUT / "sources.json"
    d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    d[name] = dict(info, downloaded=date.today().isoformat())
    p.write_text(json.dumps(d, indent=2), encoding="utf-8")


def download(url, target, **kw):
    target = Path(target)
    with requests.get(url, stream=True, timeout=120, headers=UA, **kw) as r:
        if r.status_code != 200:
            print(f"  failed {r.status_code}: {r.text[:200]}")
            return False
        tmp = target.with_suffix(target.suffix + ".part")
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
        tmp.replace(target)
    return True


# ---------------------------------------------------------------- DEM
def fetch_dem(area):
    lat, lon = area["center_lat"], area["center_lon"]
    tile = f"Copernicus_DSM_10_{'N' if lat >= 0 else 'S'}{abs(math.floor(lat)):02d}_00_" \
           f"{'E' if lon >= 0 else 'W'}{abs(math.floor(lon)):03d}_00_DEM.tif"
    target = OUT / tile
    if target.exists():
        print("DEM: already have", tile); return
    key = keys.get("OPENTOPO_API_KEY")
    if key:
        w, s, e, n = bounds(area, buffer_m=1000)
        url = (f"https://portal.opentopography.org/API/globaldem?demtype=COP30&south={s}&north={n}"
               f"&west={w}&east={e}&outputFormat=GTiff&API_Key={key}")
        target = OUT / "dem_cop30_box.tif"
        print("DEM: OpenTopography API (box only)")
    else:
        url = f"https://opentopography.s3.sdsc.edu/raster/COP30/COP30_hh/{tile}"
        print("DEM: Copernicus GLO-30 tile", tile, "(no key needed)")
    if download(url, target):
        note("dem", file=target.name, source="Copernicus GLO-30 DEM via OpenTopography",
             licence="Copernicus DEM licence; © DLR e.V. 2010-2014 and © Airbus 2014-2018")


# ---------------------------------------------------------------- WorldCover
def fetch_worldcover(area):
    lat, lon = area["center_lat"], area["center_lon"]
    la, lo = math.floor(lat / 3) * 3, math.floor(lon / 3) * 3
    name = f"ESA_WorldCover_10m_2021_v200_{'N' if la >= 0 else 'S'}{abs(la):02d}" \
           f"{'E' if lo >= 0 else 'W'}{abs(lo):03d}_Map.tif"
    target = OUT / name
    if target.exists():
        print("WorldCover: already have", name); return
    print("WorldCover:", name, "(about 75 MB, no key)")
    if download(f"https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/{name}", target):
        note("worldcover", file=name, source="ESA WorldCover 10 m 2021 v200, doi:10.5281/zenodo.7254221",
             licence="CC BY 4.0; © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel "
                     "data (2021) processed by ESA WorldCover consortium")


# ---------------------------------------------------------------- weather
def fetch_weather(area, start="2012-01-20", end=None):
    target = OUT / "openmeteo_hourly.csv"
    if target.exists():
        print("Weather: already have", target.name); return
    end = end or (date.today() - timedelta(days=6)).isoformat()
    hourly = ("temperature_2m,relative_humidity_2m,wind_speed_10m,wind_direction_10m,precipitation,"
              "vapour_pressure_deficit,soil_moisture_0_to_7cm")
    parts = []
    y0, y1 = int(start[:4]), int(end[:4])
    for y in range(y0, y1 + 1, 4):                       # 4-year chunks keep each response small
        s = max(start, f"{y}-01-01"); e = min(end, f"{min(y + 3, y1)}-12-31")
        for model in ("era5_seamless", "era5"):
            url = (f"https://archive-api.open-meteo.com/v1/archive?latitude={area['center_lat']}"
                   f"&longitude={area['center_lon']}&start_date={s}&end_date={e}&hourly={hourly}"
                   f"&models={model}&wind_speed_unit=ms&timezone=Asia%2FKolkata&format=csv")
            r = requests.get(url, timeout=180, headers=UA)
            if r.status_code == 200:
                print(f"Weather: {s} -> {e} ({model})"); break
        else:
            print("Weather: failed", r.status_code, r.text[:200]); return
        txt = r.text
        i = txt.find("time,")                            # skip Open-Meteo's metadata header lines
        parts.append(txt[i:] if not parts else txt[i:].split("\n", 1)[1])
        time.sleep(1)
    target.write_text("".join(p if p.endswith("\n") else p + "\n" for p in parts), encoding="utf-8")
    note("weather", file=target.name, source="Open-Meteo Historical Weather API (ERA5 / ERA5-Land)",
         licence="CC BY 4.0; Hersbach et al. 2023 ERA5; Muñoz Sabater 2019 ERA5-Land")


# ---------------------------------------------------------------- OSM
OSM_QUERY = """[out:json][timeout:120][bbox:{s},{w},{n},{e}];
( way[highway]; way[natural=water]; relation[natural=water]; way[waterway];
  way[building]; way[landuse~"residential|reservoir"]; node[place~"village|hamlet|town|city"];
  way[man_made~"tower|mast"]; node[man_made~"tower|mast"]; );
out geom;"""
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter",
            "https://ovp.dresel.systems/api-as/interpreter"]


def fetch_osm(area):
    target = OUT / "osm.json"
    if target.exists() or any(OUT.glob("*.geojson")):
        print("OSM: already have it"); return
    w, s, e, n = bounds(area, buffer_m=1000)
    q = OSM_QUERY.format(s=s, w=w, n=n, e=e)
    for url in OVERPASS:
        try:
            r = requests.post(url, data={"data": q}, timeout=180, headers=UA)
            try:                                       # some mirrors answer 200 with an HTML error page
                n_el = len(r.json()["elements"]) if r.status_code == 200 else 0
            except (ValueError, KeyError):
                n_el = 0
            if n_el:
                target.write_text(r.text, encoding="utf-8")
                note("osm", file=target.name, source=f"OpenStreetMap via Overpass ({url})",
                     licence="ODbL; © OpenStreetMap contributors")
                print(f"OSM: saved {n_el} elements from", url); return
            print(f"OSM: {url} gave HTTP {r.status_code} without data, trying the next server")
        except requests.RequestException as e:
            print(f"OSM: {url} failed ({type(e).__name__})")
    print("OSM: all Overpass servers failed; export a GeoJSON from overpass-turbo.eu instead")


# ---------------------------------------------------------------- FIRMS
FIRMS_BBOX = "76.2,11.2,77.1,11.7"          # W,S,E,N: Nilgiris district rectangle


def fetch_firms(area, district_bbox=FIRMS_BBOX):
    if not keys.get("FIRMS_MAP_KEY"):
        print("FIRMS: skipped, FIRMS_MAP_KEY not set (add it to keys.env or the app's Data setup tab)")
        return
    if (OUT / "firms_viirs.csv").exists():
        print("FIRMS: already have it"); return
    import subprocess                                  # the script reads keys.env itself
    subprocess.run([sys.executable, str(Path(__file__).with_name("fetch_firms.py")),
                    "--bbox", district_bbox, "--season"], check=False)


# ---------------------------------------------------------------- pick the study box from FIRMS
BURNABLE_WC = [10, 20, 30, 40, 95, 100]      # WorldCover classes Fireline treats as fuel
BOX_FILES = ["*.geojson", "osm.json", "openmeteo_hourly.csv", "dem_cop30_box.tif"]   # tied to one box
CANDIDATES = OUT / "box_candidates.json"


def _tile_limits():
    """(W, S, E, N) of the 1-degree DEM tile on disk: a box must not cross its edge (no elevation there)."""
    import re
    for f in OUT.glob("Copernicus_DSM_10_*_DEM.tif"):
        m = re.search(r"_([NS])(\d+)_00_([EW])(\d+)_00_DEM", f.name)
        if m:
            la = int(m[2]) * (1 if m[1] == "N" else -1)
            lo = int(m[4]) * (1 if m[3] == "E" else -1)
            return lo, la, lo + 1, la + 1
    return None


def rank_boxes(bbox=FIRMS_BBOX, top=5, firms_csv=None):
    """Rank 6.4 km boxes by distinct fire cell-days on burnable land (what the ignition model learns from).
    Only boxes fully inside the downloaded FIRMS area and the DEM tile on disk. Overlapping boxes are
    skipped so the top 5 are different places."""
    import numpy as np
    import pandas as pd
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import from_bounds as win_from_bounds

    W0, S0, E0, N0 = map(float, bbox.split(","))
    t = _tile_limits()
    if t:
        W0, S0, E0, N0 = max(W0, t[0]), max(S0, t[1]), min(E0, t[2]), min(N0, t[3])
    df = pd.read_csv(firms_csv or OUT / "firms_viirs.csv")
    df = df[df["confidence"].astype(str).str.lower().str[0].isin(["n", "h"])]
    df = df[(df.longitude >= W0) & (df.longitude < E0) & (df.latitude >= S0) & (df.latitude < N0)]

    # land cover at ~100 m for the whole search area, read once from the WorldCover tile on disk
    lat_mid = (S0 + N0) / 2
    dlat, dlon = 100 / 111_320, 100 / (111_320 * math.cos(math.radians(lat_mid)))
    h, w = int(round((N0 - S0) / dlat)), int(round((E0 - W0) / dlon))
    wc = sorted(OUT.glob("*WorldCover*Map.tif"))[0]
    with rasterio.open(wc) as src:
        win = win_from_bounds(W0, S0, E0, N0, src.transform)
        lc = src.read(1, window=win, out_shape=(h, w), resampling=Resampling.mode, boundless=True, fill_value=0)
    r = np.clip(((N0 - df.latitude.values) / dlat).astype(int), 0, h - 1)
    c = np.clip(((df.longitude.values - W0) / dlon).astype(int), 0, w - 1)
    df = df.assign(r=r, c=c)[np.isin(lc[r, c], BURNABLE_WC)]
    cd = df.drop_duplicates(["acq_date", "r", "c"])           # one per fire cell-day
    la, lo, day = cd.latitude.values, cd.longitude.values, cd.acq_date.values

    hl, step_lat = 3200 / 111_320, 1600 / 111_320
    rows = []
    for clat in np.arange(S0 + hl, N0 - hl + 1e-9, step_lat):
        hw = 3200 / (111_320 * math.cos(math.radians(clat)))
        for clon in np.arange(W0 + hw, E0 - hw + 1e-9, hw / 2):
            m = (la >= clat - hl) & (la < clat + hl) & (lo >= clon - hw) & (lo < clon + hw)
            if not m.any():
                continue
            r0, r1 = int((N0 - clat - hl) / dlat), int((N0 - clat + hl) / dlat)
            c0, c1 = int((clon - hw - W0) / dlon), int((clon + hw - W0) / dlon)
            sub = lc[r0:r1, c0:c1]
            rows.append(dict(center_lat=round(float(clat), 5), center_lon=round(float(clon), 5),
                             fire_cell_days=int(m.sum()), fire_days=int(len(set(day[m]))),
                             fire_years=int(len({d[:4] for d in day[m]})),
                             burnable_pct=round(100 * float(np.isin(sub, BURNABLE_WC).mean())),
                             cropland_pct=round(100 * float((sub == 40).mean())),
                             built_pct=round(100 * float((sub == 50).mean())), hw=hw))
    rows.sort(key=lambda x: -x["fire_cell_days"])
    picked = []
    for x in rows:                                            # skip boxes overlapping a better one
        if all(abs(x["center_lat"] - p["center_lat"]) >= 2 * hl or abs(x["center_lon"] - p["center_lon"]) >= 2 * x["hw"]
               for p in picked):
            picked.append(x)
        if len(picked) == top:
            break
    for i, x in enumerate(picked, 1):
        x.pop("hw"); x["rank"] = i
        x["map"] = f"https://www.openstreetmap.org/?mlat={x['center_lat']}&mlon={x['center_lon']}#map=13/{x['center_lat']}/{x['center_lon']}"
    return picked, dict(search_area=[W0, S0, E0, N0], detections=int(len(df)), fire_cell_days=int(len(cd)))


def _firms():
    import pandas as pd
    df = pd.read_csv(OUT / "firms_viirs.csv")
    return df[df["confidence"].astype(str).str.lower().str[0].isin(["n", "h"])]


def box_stats(lat, lon, df, bbox=FIRMS_BBOX):
    """Exact numbers for one 6.4 km box on its own 64 x 64 grid: the same cells and the same burnable test
    (WorldCover class per 100 m cell) the ignition model uses. Model-ready = the thresholds in model.train."""
    import numpy as np
    from fireline.geo import latlon_to_cell
    from fireline.opendata import _resample
    box = dict(center_lat=lat, center_lon=lon)
    w, s, e, n = bounds(box)
    cls = _resample(sorted(OUT.glob("*WorldCover*Map.tif"))[0], box, "mode", dtype="uint8")
    burn = np.isin(cls, BURNABLE_WC)
    sub = df[(df.latitude >= s) & (df.latitude < n) & (df.longitude >= w) & (df.longitude < e)]
    rc = [latlon_to_cell(box, la, lo) for la, lo in zip(sub.latitude, sub.longitude)]
    sub = sub.assign(r=[x[0] for x in rc], c=[x[1] for x in rc])
    sub = sub[[bool(burn[r, c]) for r, c in zip(sub.r, sub.c)]].drop_duplicates(["acq_date", "r", "c"])
    yr = sub.acq_date.str[:4].astype(int)
    test = int(df.acq_date.str[:4].astype(int).max())            # last fire season = the model's test year
    W0, S0, E0, N0 = map(float, bbox.split(","))
    t = _tile_limits()
    x = dict(center_lat=round(lat, 5), center_lon=round(lon, 5), fire_cell_days=int(len(sub)),
             train=int((yr <= test - 2).sum()), calib=int((yr == test - 1).sum()), test=int((yr == test).sum()),
             test_year=test, fire_days=int(sub.acq_date.nunique()),
             burnable_pct=round(100 * float(burn.mean())), built_pct=round(100 * float((cls == 50).mean())),
             water_pct=round(100 * float((cls == 80).mean())),
             in_dem_tile=bool(t and t[0] <= w and e <= t[2] and t[1] <= s and n <= t[3]),
             in_firms_area=bool(W0 <= w and e <= E0 and S0 <= s and n <= N0))
    x["model_ready"] = bool(x["fire_cell_days"] >= 30 and x["test"] >= 5 and x["calib"] >= 3 and x["train"] >= 10)
    x["map"] = f"https://www.openstreetmap.org/?mlat={x['center_lat']}&mlon={x['center_lon']}#map=13/{x['center_lat']}/{x['center_lon']}"
    return x


def pick_box(area, choice="", extra=()):
    """choice "": list the top 5 boxes + any extra (name, lat, lon) boxes (moves nothing).
    choice "2" / "A" / ...: move the study area to that box from the last list."""
    if not (OUT / "firms_viirs.csv").exists():
        print("pick-box: no FIRMS file yet (run: python scripts/fetch_firms.py --season)"); return
    if not choice:
        import pandas as pd
        df = _firms()
        top, info = rank_boxes()
        rows = sorted((box_stats(x["center_lat"], x["center_lon"], df) for x in top), key=lambda x: -x["fire_cell_days"])
        rows = [dict(box=str(i), **x) for i, x in enumerate(rows, 1)]
        rows += [dict(box=name, **box_stats(lat, lon, df)) for name, lat, lon in extra]
        rows.append(dict(box="current", **box_stats(area["center_lat"], area["center_lon"], df)))
        CANDIDATES.write_text(json.dumps(dict(info, boxes=rows), indent=2), encoding="utf-8")
        t = rows[0]["test_year"]
        tab = pd.DataFrame(rows).rename(columns={"train": f"<= {t - 2}", "calib": str(t - 1), "test": f"{t} (test)"})
        cols = ["box", "center_lat", "center_lon", "fire_cell_days", f"<= {t - 2}", str(t - 1), f"{t} (test)",
                "fire_days", "burnable_pct", "built_pct", "water_pct", "in_dem_tile", "in_firms_area", "model_ready"]
        print(f"FIRMS (confidence n/h, Jan-May) in search area W,S,E,N {info['search_area']}. "
              "Fire cell-days = distinct (day, 100 m burnable cell) inside the box.")
        print(tab[cols].to_string(index=False))
        for r in rows:
            print(f"  {r['box']}: {r['map']}")
        print("Choose one with:  python scripts/fetch_open_data.py --pick-box <box>")
        return
    boxes = json.loads(CANDIDATES.read_text(encoding="utf-8"))["boxes"]
    x = next(b for b in boxes if b["box"].lower() == str(choice).lower())
    moved_km = math.hypot((x["center_lat"] - area["center_lat"]) * 111.32,
                          (x["center_lon"] - area["center_lon"]) * 111.32 * math.cos(math.radians(x["center_lat"])))
    if moved_km > 3:                       # OSM / weather / box DEM belong to the old box: set aside, never delete
        old = OUT / f"old_box_{area['center_lat']}_{area['center_lon']}"
        old.mkdir(exist_ok=True)
        src_note = json.loads((OUT / "sources.json").read_text(encoding="utf-8")) if (OUT / "sources.json").exists() else {}
        kept = {}
        for pat in BOX_FILES:
            for f in OUT.glob(pat):
                f.replace(old / f.name)
                for k, v in list(src_note.items()):
                    if isinstance(v, dict) and v.get("file") == f.name:
                        kept[k] = src_note.pop(k)
                print(f"  set aside {f.name} -> {old.name}/")
        (old / "sources.json").write_text(json.dumps(kept, indent=2), encoding="utf-8")
        (OUT / "sources.json").write_text(json.dumps(src_note, indent=2), encoding="utf-8")
    area.update(center_lat=x["center_lat"], center_lon=x["center_lon"],
                name=f"FIRMS box {x['box']}: {x['fire_cell_days']} fire cell-days, {x['burnable_pct']}% burnable")
    save_area(area)
    print(f"pick-box: study area moved {moved_km:.1f} km to {x['center_lat']}, {x['center_lon']}. "
          "Next: python scripts/fetch_open_data.py   (OSM + weather for the new box), then python run_all.py")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["dem", "worldcover", "weather", "osm", "firms"])
    ap.add_argument("--pick-box", nargs="?", const="", metavar="BOX",
                    help="no BOX: list the top 5 boxes (+ --score-box ones); BOX (1-5, A, ...): move there")
    ap.add_argument("--score-box", nargs="+", default=[], metavar="NAME=LAT,LON",
                    help="extra 6.4 km boxes to score in the list, e.g. A=11.45,76.60")
    a = ap.parse_args()
    os.chdir(ROOT)                                       # all data paths are relative to the project folder
    OUT.mkdir(parents=True, exist_ok=True)
    area = load_area()
    if a.pick_box is not None:
        extra = []
        for i, sb in enumerate(a.score_box):
            name, _, ll = sb.rpartition("=")
            la, lo = map(float, ll.split(","))
            extra.append((name or chr(65 + i), la, lo))
        return pick_box(area, a.pick_box, extra)
    print(f"Study area: {area['name']} centre {area['center_lat']}, {area['center_lon']}")
    print("Keys:", keys.status())
    jobs = dict(dem=fetch_dem, worldcover=fetch_worldcover, weather=fetch_weather, osm=fetch_osm, firms=fetch_firms)
    for name, fn in jobs.items():
        if a.only and a.only != name:
            continue
        try:
            fn(area)
        except Exception as e:                           # one failing source never stops the others
            print(keys.redact(f"{name}: error {e}"))     # errors can quote a URL that holds a key
    print("Done. Next: python run_all.py")


if __name__ == "__main__":
    main()
