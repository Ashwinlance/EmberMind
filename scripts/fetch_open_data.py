"""Download every open dataset for the study area ONCE (run on your laptop, needs internet).
Fireline itself then runs offline from the saved files.

    python scripts/fetch_open_data.py                 # everything that is missing
    python scripts/fetch_open_data.py --only weather  # one source: dem, worldcover, weather, osm, firms
    python scripts/fetch_open_data.py --pick-box      # after FIRMS: move the box to where most fires were

Keys are read automatically from keys.env (or the app's Data setup tab):
    FIRMS_MAP_KEY     required for fire history
    OPENTOPO_API_KEY  optional (the DEM tile is downloaded without a key by default)
Sources without a required key are skipped with a message; everything else still runs.
Everything is saved to data/raw/open/ with a sources.json note (source, licence, date).
"""
import argparse
import json
import math
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import requests  # noqa: E402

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
            if r.status_code == 200:
                target.write_text(r.text, encoding="utf-8")
                note("osm", file=target.name, source=f"OpenStreetMap via Overpass ({url})",
                     licence="ODbL; © OpenStreetMap contributors")
                print("OSM: saved from", url); return
        except requests.RequestException:
            pass
    print("OSM: all Overpass servers failed; export a GeoJSON from overpass-turbo.eu instead")


# ---------------------------------------------------------------- FIRMS
def fetch_firms(area, district_bbox="76.2,11.2,77.1,11.7"):
    if not keys.get("FIRMS_MAP_KEY"):
        print("FIRMS: skipped, FIRMS_MAP_KEY not set (add it to keys.env or the app's Data setup tab)")
        return
    if (OUT / "firms_viirs.csv").exists():
        print("FIRMS: already have it"); return
    import os
    import subprocess
    env = dict(os.environ, FIRMS_MAP_KEY=keys.get("FIRMS_MAP_KEY"))
    script = Path(__file__).with_name("fetch_firms.py")
    subprocess.run([sys.executable, str(script), "--bbox", district_bbox, "--season"], env=env, check=False)
    src = Path("data/raw/supplementary/firms_viirs_nilgiris.csv")
    if src.exists():
        src.replace(OUT / "firms_viirs.csv")
        note("firms", file="firms_viirs.csv", source="NASA FIRMS VIIRS 375 m active fire (S-NPP, NOAA-20, NOAA-21)",
             licence="NASA open data; cite FIRMS (see earthdata.nasa.gov FIRMS citation)", bbox=district_bbox)


def pick_box(area):
    """Move the study area to the 6.4 km box with the most FIRMS detections."""
    import pandas as pd
    p = OUT / "firms_viirs.csv"
    if not p.exists():
        print("pick-box: no FIRMS file yet"); return
    df = pd.read_csv(p)
    df = df[df["confidence"].astype(str).str.lower().str[0].isin(["n", "h"])]
    step_lat = 6400 / 111_320
    best, cnt = None, -1
    for la in [11.2 + i * step_lat / 4 for i in range(int(0.5 / step_lat * 4))]:
        step_lon = 6400 / (111_320 * math.cos(math.radians(la)))
        for lo in [76.2 + j * step_lon / 4 for j in range(int(0.9 / step_lon * 4))]:
            k = ((df.latitude >= la) & (df.latitude < la + step_lat) &
                 (df.longitude >= lo) & (df.longitude < lo + step_lon)).sum()
            if k > cnt:
                best, cnt = (la + step_lat / 2, lo + step_lon / 2), k
    area.update(center_lat=round(best[0], 5), center_lon=round(best[1], 5),
                name=f"Most-fires box from FIRMS ({cnt} detections)")
    save_area(area)
    print(f"pick-box: study area moved to {area['center_lat']}, {area['center_lon']} ({cnt} detections). "
          "Re-run this script so DEM / weather / OSM match the new box.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", choices=["dem", "worldcover", "weather", "osm", "firms"])
    ap.add_argument("--pick-box", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    area = load_area()
    if a.pick_box:
        return pick_box(area)
    print(f"Study area: {area['name']} centre {area['center_lat']}, {area['center_lon']}")
    print("Keys:", keys.status())
    jobs = dict(dem=fetch_dem, worldcover=fetch_worldcover, weather=fetch_weather, osm=fetch_osm, firms=fetch_firms)
    for name, fn in jobs.items():
        if a.only and a.only != name:
            continue
        try:
            fn(area)
        except Exception as e:                           # one failing source never stops the others
            print(f"{name}: error {e}")
    print("Done. Next: python run_all.py")


if __name__ == "__main__":
    main()
