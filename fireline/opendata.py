"""Turn the downloaded open datasets (data/raw/open/) into Fireline's raw input format
(data/raw/open_core/), which the normal preprocessing pipeline then cleans and checks.

Every layer records whether it is REAL (from a dataset) or ASSUMED (fallback) in
data/raw/open_core/open_manifest.json, so the reports and the UI can say so honestly.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .geo import H, W, bounds, cell_to_latlon, latlon_to_cell, load_area, inside

OPEN = Path("data/raw/open")
OUT = Path("data/raw/open_core")

# WorldCover class -> Fireline label (understood by preprocess.VEG_MAP)
WC = {10: "tree cover", 20: "shrubland", 30: "grassland", 40: "cropland", 50: "built-up",
      60: "bare", 70: "bare", 80: "water", 90: "wetland", 95: "tree cover", 100: "grassland"}
VEGETATED = [10, 20, 30, 40, 90, 95, 100]
# ASSUMED base fuel moisture (%) per label, used only when no NDMI layer is available
BASE_MOIST = {"grassland": 7.0, "tree cover": 15.0, "shrubland": 9.0, "cropland": 12.0,
              "built-up": 30.0, "bare": 30.0, "water": 40.0, "wetland": 35.0}


def _transform(area):
    from rasterio.transform import from_bounds
    w, s, e, n = bounds(area)
    return from_bounds(w, s, e, n, W, H)


def _resample(path, area, method, dtype="float32", src_band=1, mask_values=None):
    import rasterio
    from rasterio.warp import Resampling, reproject
    from rasterio.windows import from_bounds as win_from_bounds
    out = np.zeros((H, W), dtype="float32" if mask_values is not None else dtype)
    with rasterio.open(path) as src:
        # read only the study box (+1 km), never the whole tile (a WorldCover tile is 1.3 GB in memory)
        w, s, e, n = bounds(area, buffer_m=1000)
        if src.crs and not src.crs.is_geographic:
            from rasterio.warp import transform_bounds
            w, s, e, n = transform_bounds("EPSG:4326", src.crs, w, s, e, n)
        win = win_from_bounds(w, s, e, n, src.transform).round_offsets().round_lengths()
        data = src.read(src_band, window=win, boundless=True, fill_value=0)
        tr = src.window_transform(win)
        if mask_values is not None:
            data = np.isin(data, mask_values).astype("float32")
        elif src.nodata is not None and np.issubdtype(data.dtype, np.floating):
            data = np.where(data == src.nodata, np.nan, data)
        reproject(data, out, src_transform=tr, src_crs=src.crs,
                  dst_transform=_transform(area), dst_crs="EPSG:4326",
                  resampling=getattr(Resampling, method))
    return out


def _find(patterns):
    for p in patterns:
        hits = sorted(OPEN.glob(p))
        if hits:
            return hits[0]
    return None


# ------------------------------------------------------------------ OSM
def _osm_features():
    """Yield (tags, geojson-geometry) from overpass-turbo GeoJSON or raw Overpass JSON."""
    gj = _find(["*.geojson"])
    if gj:
        for f in json.loads(gj.read_text(encoding="utf-8"))["features"]:
            yield f.get("properties", {}), f["geometry"]
    raw = OPEN / "osm.json"
    if raw.exists():
        for el in json.loads(raw.read_text(encoding="utf-8")).get("elements", []):
            tags = el.get("tags", {})
            if el["type"] == "node":
                yield tags, dict(type="Point", coordinates=[el["lon"], el["lat"]])
            elif el["type"] == "way" and el.get("geometry"):
                co = [[p["lon"], p["lat"]] for p in el["geometry"]]
                closed = len(co) > 3 and co[0] == co[-1]
                area_like = any(k in tags for k in ("building", "landuse")) or tags.get("natural") == "water"
                yield tags, (dict(type="Polygon", coordinates=[co]) if closed and area_like
                             else dict(type="LineString", coordinates=co))


# roads a fire engine would use (footways, steps, service lanes and small residential streets excluded)
MAJOR_ROADS = {"motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "track", "road"}


def osm_layers(area):
    from rasterio.features import rasterize
    tr = _transform(area)
    roads, water, built, settle, villages, towers = [], [], [], [], [], []
    for tags, g in _osm_features():
        t = g["type"]
        if tags.get("highway") in MAJOR_ROADS and t == "LineString":
            roads.append(g)
        elif (tags.get("natural") == "water" or tags.get("landuse") == "reservoir") and t != "Point":
            water.append(g)
        elif tags.get("waterway") in ("river", "canal") and t == "LineString":
            water.append(g)
        elif "building" in tags and t == "Polygon":
            built.append(g)
        elif tags.get("landuse") == "residential" and t == "Polygon":
            settle.append(g)
        elif "place" in tags and t == "Point":
            lon, lat = g["coordinates"]
            if inside(area, lat, lon):
                villages.append(dict(name=tags.get("name", "unnamed"), place=tags["place"],
                                     cell=latlon_to_cell(area, lat, lon)))
        elif tags.get("man_made") in ("tower", "mast"):
            lon, lat = g["coordinates"] if t == "Point" else g["coordinates"][0][0] if t == "Polygon" \
                else g["coordinates"][0]
            if inside(area, lat, lon):
                towers.append(latlon_to_cell(area, lat, lon))

    def ras(geoms, all_touched):
        if not geoms:
            return np.zeros((H, W), bool)
        return rasterize([(g, 1) for g in geoms], out_shape=(H, W), transform=tr,
                         all_touched=all_touched, fill=0).astype(bool)

    # built-up share per cell: rasterise at 10x resolution then average
    from rasterio.transform import from_bounds
    w, s, e, n = bounds(area)
    fine = np.zeros((H * 10, W * 10), "uint8")
    if built:
        fine = rasterize([(g, 1) for g in built], out_shape=fine.shape,
                         transform=from_bounds(w, s, e, n, W * 10, H * 10), fill=0)
    built_share = fine.reshape(H, 10, W, 10).mean(axis=(1, 3))
    return dict(road=ras(roads, False), water=ras(water, False), built_share=built_share,
                settlement=ras(settle, False),
                villages=villages, towers=towers, n=dict(roads=len(roads), water=len(water), built=len(built)))


# ------------------------------------------------------------------ weather
def read_openmeteo(path):
    txt = Path(path).read_text(encoding="utf-8")
    i = txt.find("time,")
    df = pd.read_csv(io.StringIO(txt[i:]))
    ren = {}
    for c in df.columns:
        base = c.split(" (")[0]
        ren[c] = dict(time="time", temperature_2m="temp", relative_humidity_2m="rh", wind_speed_10m="wind_speed",
                      wind_direction_10m="wind_dir", precipitation="rain_mm", vapour_pressure_deficit="vpd",
                      soil_moisture_0_to_7cm="soil_moisture").get(base, base)
    df = df.rename(columns=ren)
    df["time"] = pd.to_datetime(df["time"])
    if df["wind_speed"].median() > 10:            # downloaded in km/h from the web form
        df["wind_speed"] = df["wind_speed"] / 3.6
    return df.dropna(subset=["temp"]).drop_duplicates("time").sort_values("time")


def daily_from_hourly(hw):
    d = hw.set_index("time").resample("D").agg(dict(temp="max", rh="min", wind_speed="max", rain_mm="sum"))
    d = d.rename(columns=dict(temp="temp_max", rh="rh_min", wind_speed="wind_max")).dropna().reset_index()
    d["date"] = d["time"].dt.strftime("%Y-%m-%d")
    return d[["date", "temp_max", "rh_min", "wind_max", "rain_mm"]]


# ------------------------------------------------------------------ FIRMS
def read_firms(area):
    p = _find(["firms_viirs.csv", "firms*.csv"]) or Path("data/raw/supplementary/firms_viirs_nilgiris.csv")
    if not p or not p.exists():
        return None
    df = pd.read_csv(p)
    df = df[df["confidence"].astype(str).str.lower().str[0].isin(["n", "h"])]
    df = df[[inside(area, la, lo) for la, lo in zip(df.latitude, df.longitude)]]
    rc = [latlon_to_cell(area, la, lo) for la, lo in zip(df.latitude, df.longitude)]
    df = df.assign(row=[x[0] for x in rc], col=[x[1] for x in rc], date=df["acq_date"])
    return df.drop_duplicates(["date", "row", "col"])[["date", "row", "col", "frp"]]


# ------------------------------------------------------------------ build
def build(area=None) -> dict:
    area = area or load_area()
    OUT.mkdir(parents=True, exist_ok=True)
    man = dict(area=area, layers={})
    rr, cc = np.mgrid[0:H, 0:W]

    # elevation
    dem = _find(["dem_cop30_box.tif", "Copernicus_DSM*.tif", "*DEM*.tif", "*dem*.tif"])
    if dem:
        elev = _resample(dem, area, "average")
        man["layers"]["elevation"] = f"REAL: {dem.name} averaged to 100 m"
    else:
        from .grid import synthetic_nilgiris
        elev = synthetic_nilgiris().elevation
        man["layers"]["elevation"] = "ASSUMED: synthetic terrain (no DEM downloaded yet)"
    pd.DataFrame(dict(row=rr.ravel(), col=cc.ravel(), elevation=np.round(elev.ravel(), 1), unit="m")) \
        .to_csv(OUT / "terrain.csv", index=False)

    # vegetation / fuel
    wc = _find(["*WorldCover*Map.tif"])
    osm = osm_layers(area)
    if wc:
        cls = _resample(wc, area, "mode", dtype="uint8")
        dens = _resample(wc, area, "average", mask_values=VEGETATED)
        water_share = _resample(wc, area, "average", mask_values=[80])
        labels = np.vectorize(lambda v: WC.get(int(v), "grassland"))(cls)
        man["layers"]["vegetation"] = f"REAL: {wc.name} (mode class per 100 m cell)"
        man["layers"]["density"] = "REAL: share of vegetated 10 m WorldCover pixels per cell"
    else:
        labels = np.full((H, W), "grassland", dtype=object)
        dens, water_share = np.full((H, W), 0.7), np.zeros((H, W))
        man["layers"]["vegetation"] = "ASSUMED: all grassland (no WorldCover yet)"
    # non-burnable built-up: WorldCover says built-up, or OSM building footprints cover >25% of the cell
    built = (labels == "built-up") | (osm["built_share"] > 0.25)
    labels = np.where(built & ~np.isin(labels, ["water", "wetland"]), "built-up", labels)
    np.save(OUT / "settlement.npy", osm["settlement"] | built)       # high-value areas for comms advisories
    water = (water_share > 0.5) | osm["water"]
    labels = np.where(water, "water", labels)
    moist = np.vectorize(lambda l: BASE_MOIST.get(l, 12.0))(labels).astype(float)
    ndmi = _find(["*ndmi*.tif", "*NDMI*.tif"])
    if ndmi:
        v = _resample(ndmi, area, "average")
        ok = np.isfinite(v) & (v != 0)
        moist = np.where(ok & ~water, np.clip(8 + 40 * (v + 0.1), 3, 35), moist)
        man["layers"]["fuel_moisture"] = f"REAL-DERIVED: {ndmi.name} (Sentinel-2 NDMI -> moisture %)"
    else:
        man["layers"]["fuel_moisture"] = "ASSUMED: per-class base values (add Sentinel-2 NDMI to replace)"
    pd.DataFrame(dict(row=rr.ravel(), col=cc.ravel(), veg_class=labels.ravel(), density=np.round(dens.ravel(), 3),
                      fuel_moisture=np.round(moist.ravel(), 1), road=osm["road"].ravel().astype(int),
                      water=water.ravel().astype(int))).to_csv(OUT / "vegetation.csv", index=False)
    man["layers"]["roads/water/buildings"] = (f"REAL: OpenStreetMap ({osm['n']})" if sum(osm["n"].values())
                                              else "MISSING: no OSM file")
    (OUT / "villages.json").write_text(json.dumps(dict(villages=osm["villages"], towers=osm["towers"]), indent=2), encoding="utf-8")

    # weather + fire history
    wpath = _find(["openmeteo_hourly.csv", "open-meteo*.csv", "openmeteo*.csv"])
    fires = read_firms(area)
    scen = None
    if wpath:
        hw = read_openmeteo(wpath)
        daily_from_hourly(hw).to_csv(OUT / "daily_weather.csv", index=False)
        man["layers"]["weather"] = f"REAL: {wpath.name} ({hw.time.min():%Y-%m-%d} to {hw.time.max():%Y-%m-%d})"
        # scenario day: the biggest real fire day in the box, else the driest fire-season day
        dry = hw[hw.time.dt.month <= 4]
        if fires is not None and len(fires):
            day = pd.to_datetime(fires.groupby("date").size().idxmax())
            ig = fires[fires.date == day.strftime("%Y-%m-%d")].sort_values("frp", ascending=False).iloc[0]
            scen = dict(kind="real fire replay", date=f"{day:%Y-%m-%d}", ignition=[int(ig.row), int(ig.col)])
        else:
            score = dry.set_index("time").resample("D").agg(dict(temp="max", rh="min", wind_speed="max"))
            score = (score.temp - score.rh / 2 + 2 * score.wind_speed).dropna()
            day = score.idxmax() if len(score) else hw.time.iloc[-48]
            scen = dict(kind="driest fire-season day", date=f"{day:%Y-%m-%d}", ignition=None)
        win = hw[(hw.time >= day.normalize() + pd.Timedelta(hours=10)) &
                 (hw.time < day.normalize() + pd.Timedelta(hours=34))]
        st = pd.DataFrame(dict(station="OPEN_METEO", srow=32, scol=32, timestamp=win.time.dt.strftime("%Y-%m-%d %H:%M"),
                               temp=win.temp.round(1), rh=win.rh.round(1), wind_speed=win.wind_speed.round(2),
                               wind_dir=win.wind_dir.round(), rain_mm=win.rain_mm.round(2)))
        st.to_csv(OUT / "weather_stations.csv", index=False)
        scen["weather"] = [dict(hour=i, wind_from=float(r.wind_dir), wind_speed=float(r.wind_speed),
                                rain_mm=float(r.rain_mm), temp_c=float(r.temp), rh_pct=float(r.rh))
                           for i, r in enumerate(win.itertuples())]
    else:
        man["layers"]["weather"] = "MISSING: no Open-Meteo file (synthetic weather is used)"
    if fires is not None:
        fires[["date", "row", "col"]].assign(cause="FIRMS VIIRS detection").to_csv(
            OUT / "historical_ignitions.csv", index=False)
        man["layers"]["fire_history"] = f"REAL: FIRMS VIIRS, {len(fires)} cell-day detections inside the box"
    else:
        man["layers"]["fire_history"] = "MISSING: no FIRMS file (model falls back to the rule index)"
    if scen:
        Path("configs").mkdir(exist_ok=True)
        Path("configs/real_scenario.json").write_text(json.dumps(scen, indent=2), encoding="utf-8")
        man["scenario"] = {k: v for k, v in scen.items() if k != "weather"}
    (OUT / "open_manifest.json").write_text(json.dumps(man, indent=2), encoding="utf-8")
    return man


def available() -> bool:
    return OPEN.exists() and any(OPEN.iterdir())
