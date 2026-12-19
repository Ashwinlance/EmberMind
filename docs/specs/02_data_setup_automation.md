# Spec 2: Data setup tab (enter key once → everything automatic)

User does ONE thing: paste the FIRMS key into the app and click **Save & run**.

## UI: new tab "⚙ Data setup" in `app.py`
- Password inputs: `FIRMS_MAP_KEY` (required for fire history), `OPENTOPO_API_KEY` (optional).
- Status line per key from `keys.status()`: `set (••••1a2b)` / `not set`. Buttons: **Save & run**, **Remove key**.
- Study area: centre lat/lon (default 11.41, 76.70) → `geo.save_area`. Button **Pick box from FIRMS**.
- Progress list with ✅ / ❌ per step and the last lines of output.

## Save & run pipeline (runs on the laptop, in this order)
1. Validate key: GET `https://firms.modaps.eosdis.nasa.gov/api/data_availability/csv/{key}/all`.
   Bad key → stop with a clear message (no key echoed).
2. `keys.save({"FIRMS_MAP_KEY": key})` → `keys.env` (gitignored, never zipped).
3. FIRMS download: `scripts/fetch_firms.py --bbox 76.2,11.2,77.1,11.7 --season` (reads key from `keys.env`;
   resume-safe; skips if `data/raw/open/firms_viirs.csv` exists unless "Refresh").
4. `fetch_open_data.py --pick-box` → moves the 6.4 km box to the most-fires area.
5. If the box moved > 3 km: re-download weather + OSM for the new centre (`fetch_open_data.py --only weather|osm`);
   DEM + WorldCover are re-cut from tiles already on disk.
6. `python run_all.py` (rebuild, retrain ML on real fires, reports).
7. Show: detections per year, model metrics table, REAL/ASSUMED table, "real_day" scenario ready.
Run long steps in a subprocess with live output (`subprocess.Popen` + `st.status`). One failing step must
not stop the rest; show it as ❌ with the reason.

## Script change
`scripts/fetch_firms.py`: if `FIRMS_MAP_KEY` env var is missing, read it from `keys.env` via `fireline.keys`.
Move output to `data/raw/open/firms_viirs.csv` (keep a copy note in `sources.json`).

## Acceptance
- With a valid key and internet: one click produces FIRMS CSV, moved box, rebuilt reports, model trained
  (or the honest "too few fires" fallback).
- With Wi-Fi off afterwards: app and simulation still run from saved files.
- Key never appears in logs, UI (except masked), git, or the zip.
- Test: `keys.save/load/mask` round trip (no network).
