# Datasets

# 1. Organisers' data (default map, arrived 22 Dec 2026)
`PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip`, unzipped into `data/raw/organisers/`. Read-only, gitignored, not published:
the zip has no licence or README, so ask the organisers before sharing it.

| File | Rows | Used for |
|---|---|---|
| `core_reference/terrain.csv` | 4,186 (90 duplicates) | elevation, land cover, fuel density and moisture |
| `core_reference/weather.csv` | 1,571 (35 duplicates) | one weather series: vector mean of 64 stations, hourly → 10 min |
| `core_reference/resources.csv` | 6 | the 6 units: start cell, speed, capacity in cells, cooldown |
| `core_reference/historical_transitions.csv` | 12,120 (120 duplicates) | the fire-spread rule (split by `scenario_id`) |
| `calibration_truth.csv` | 20,480 | CAL01 only: map direction and burn time (cutoffs 18, 30, 42); scoring in phase 2 |
| `thermal_packets.csv`, `weather_packets.csv`, `checkpoints.csv`, `scenario_catalog.csv`, `sensor_sources.csv` | 60,533 / 4,087 / … | the Blackout (phase 2, not used yet) |

- **Direction:** `cell_id = (y_m/100)*64 + x_m/100` and y grows to the **north**, so our `row = 63 - y_m/100`. Checked on
  CAL01: with y = north the fitted spread explains the real spread better (log loss 0.097 against 0.160 with y = south).
- **Labels:** these layers are marked SUPPLIED, not REAL. Fuel density and moisture have no spatial pattern at all
  (correlation between neighbours 0.0), so they look computer-generated.
- Every problem found and what was done: `reports/organisers/data_quality_report.md`.
- Not in the files: roads, water, villages, a command post (ASSUMED: U6's start cell), past ignitions.

# 2. Nilgiris open data (second map)
**Study area (since 21 Dec 2026): box A, Pykara–Pine Forest–Kadasholai, centre 11.455 N 76.655 E, chosen with `--pick-box` from FIRMS (232 fire cell-days on burnable cells, balanced years: 141 train ≤ 2024 / 55 calibration 2025 / 36 test 2026). All 5 open datasets are downloaded. The OSM and weather files of the old Ooty box are kept in `data/raw/open/old_box_11.41_76.7/`.**

Without either dataset the app and the tests run on a synthetic map.
All downloads are one-off; Fireline runs offline from disk.

| # | Dataset | File name in `data/raw/open/` | Status | Licence / credit |
|---|---|---|---|---|
| 1 | Copernicus GLO-30 DEM (30 m, tile N11 E076, covers 11–12°N 76–77°E; box A 1,454–2,308 m) | `Copernicus_DSM_10_N11_00_E076_00_DEM.tif` | ✅ | Copernicus DEM licence; © DLR 2010-2014, © Airbus 2014-2018; via OpenTopography |
| 2 | ESA WorldCover 2021 v200 (10 m, tile N09E075) | `ESA_WorldCover_10m_2021_v200_N09E075_Map.tif` | ✅ | CC BY 4.0; "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium" |
| 3 | OpenStreetMap via Overpass, box A + 1 km (195 elements: 73 roads, 7 water, 34 buildings, 2 villages) | `osm.json` | ✅ 21 Dec | ODbL; © OpenStreetMap contributors |
| 4 | Open-Meteo historical (ERA5-seamless), box A centre 11.455N 76.655E, hourly 2012-01-20 → 2026-12-15, 130,656 rows, 7 variables, m/s | `openmeteo_hourly.csv` | ✅ 21 Dec | CC BY 4.0; Open-Meteo; Hersbach et al. 2023 (ERA5) |
| 5 | NASA FIRMS VIIRS 375 m (S-NPP, NOAA-20, NOAA-21), Nilgiris 76.2–77.1E 11.2–11.7N, Jan–May 2012–2026, 11,124 vegetation detections (8 non-vegetation dropped); 237 cell-days (confidence n/h) inside box A | `firms_viirs.csv` | ✅ 20 Dec | NASA open data; cite FIRMS |
| 6 | Sentinel-2 L2A true-colour photo, tile 43PFN, 22 Jan 2026 (scene S2B_43PFN_20260122_0_L2A, 0.82 % cloud): box A at 10 m and the 3 × 3 boxes around it at 30 m. **Drawing only** (Realistic view), never an input to the simulation. `python scripts/fetch_satellite.py` | `satellite_box.jpg`, `satellite_around.jpg`, `satellite_box.json` | ✅ 22 Dec | free and open Copernicus Sentinel data; "Contains modified Copernicus Sentinel data 2026" |
| — | Sentinel-2 NDMI (fuel moisture), optional | `*ndmi*.tif` | optional | "Contains modified Copernicus Sentinel data [year]" |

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
- ERA5 is ~10 km resolution: one weather series for the 6.4 km grid; wind gusts are smoothed (max ~6 m/s).
- Box A land cover (WorldCover, 100 m mode): tree cover 56 % (→ plantation/shola, not separable), grassland 28 %, cropland 10 % (→ scrub), water 4 % (OSM names Pykara reservoir, Kamarajar Dam, Sandynulla Lake), built-up 2 %.
- Fire season confirmed by data: Feb–Mar driest (RH ≈ 62 %, 18–40 mm/month); Jun–Aug RH ≈ 87 %, > 200 mm.
- FIRMS 375 m pixel ≈ 4 × 4 Fireline cells; detections can include non-wildfire burns (filtered by land cover).
- Not used (by decision): Copernicus burned area (downloads paused, continent-sized files), WeatherNext 2
  (needs TPU/H100, 30 km forecasts), CDS ERA5-Land (slower; Open-Meteo used instead).
