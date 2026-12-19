# Datasets

**The 4 open datasets are included in this package in `data/raw/open/` (ready to use). FIRMS is the only one still to download.**

Priority: organisers' core data (mandatory, `data/raw/core/`) > open data (`data/raw/open/`) > synthetic.
All downloads are one-off; Fireline runs offline from disk.

| # | Dataset | File name in `data/raw/open/` | Status | Licence / credit |
|---|---|---|---|---|
| 1 | Copernicus GLO-30 DEM (30 m, tile N11 E076, covers 11–12°N 76–77°E; Ooty box 1,914–2,633 m) | `Copernicus_DSM_10_N11_00_E076_00_DEM.tif` | ✅ | Copernicus DEM licence; © DLR 2010-2014, © Airbus 2014-2018; via OpenTopography |
| 2 | ESA WorldCover 2021 v200 (10 m, tile N09E075) | `ESA_WorldCover_10m_2021_v200_N09E075_Map.tif` | ✅ | CC BY 4.0; "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium" |
| 3 | OpenStreetMap (roads, water, buildings, 19 villages) via Overpass | `osm_nilgiris.geojson` | ✅ | ODbL; © OpenStreetMap contributors |
| 4 | Open-Meteo historical (ERA5-seamless), Ooty 11.40N 76.70E, hourly 2012-01-20 → 2026-12-14, 130,632 rows, 7 variables, m/s | `openmeteo_hourly.csv` (rename from `open-meteo-11.40N76.70E2231m.csv`) | ✅ | CC BY 4.0; Open-Meteo; Hersbach et al. 2023 (ERA5) |
| 5 | NASA FIRMS VIIRS 375 m (S-NPP, NOAA-20, NOAA-21), Nilgiris 76.2–77.1E 11.2–11.7N, fire season | `firms_viirs.csv` | ❌ key ready, not downloaded | NASA open data; cite FIRMS |
| — | Sentinel-2 NDMI (fuel moisture), optional | `*ndmi*.tif` | optional | "Contains modified Copernicus Sentinel data [year]" |
| — | Organisers' core datasets | `data/raw/core/*.csv` | ⏳ not released | per organisers |

## Layer mapping
| Fireline layer | Source | Method |
|---|---|---|
| elevation, slope, aspect | DEM | average to 100 m; slope by central differences |
| vegetation class | WorldCover | mode per cell: tree→plantation/shola (not separable), grass→grassland, crop/shrub→scrub, built/bare→non-burnable, water/wetland→water |
| vegetation density | WorldCover | share of vegetated 10 m pixels per cell (REAL, not assumed) |
| fuel moisture | per-class ASSUMED; NDMI if provided | `8 + 40 × (NDMI + 0.1)`, clipped 3–35 % |
| roads, water, buildings, villages | OSM | rasterised; buildings > 25 % of cell → non-burnable (passable); villages → evacuation advisories |
| weather (scenario) | Open-Meteo | hourly → 10-min; scenario day = biggest FIRMS fire day, else driest fire-season day |
| daily ML features | Open-Meteo | max temp, min RH, max wind, rain, days since rain, dryness |
| ignition labels | FIRMS | confidence n/h, inside box, one label per cell-day |

## Notes for the methods/limitations section
- DEM is a surface model (includes canopy and buildings): forest heights read a few metres high; slope OK.
  Vertical accuracy < 4 m absolute (90 %), EGM2008 heights (Copernicus DEM handbook v6.1).
- ERA5 is ~10 km resolution: one weather series for the 6.4 km grid; wind gusts are smoothed (max 6.3 m/s).
- Fire season confirmed by data: Feb–Mar driest (RH ≈ 62 %, 18–40 mm/month); Jun–Aug RH ≈ 87 %, > 200 mm.
- FIRMS 375 m pixel ≈ 4 × 4 Fireline cells; detections can include non-wildfire burns (filtered by land cover).
- Not used (by decision): Copernicus burned area (downloads paused, continent-sized files), WeatherNext 2
  (needs TPU/H100, 30 km forecasts), CDS ERA5-Land (slower; Open-Meteo used instead).
