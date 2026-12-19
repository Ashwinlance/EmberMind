"""Download NASA FIRMS VIIRS fire detections for the Nilgiris box via the FIRMS area API.

Run on your laptop (needs internet once; Fireline itself stays offline):
    Windows :  set FIRMS_MAP_KEY=your_key      then   python scripts/fetch_firms.py
    Mac/Linux: export FIRMS_MAP_KEY=your_key   then   python scripts/fetch_firms.py

Options:
    --bbox W,S,E,N        default 76.2,11.2,77.1,11.7 (Nilgiris)
    --start YYYY-MM-DD    default: earliest date each source has
    --end   YYYY-MM-DD    default: latest date each source has
    --season              only Jan-May (the main fire season) -> far fewer calls

Output: data/raw/supplementary/firms_viirs_nilgiris.csv (+ firms_source_note.txt)
The key is read from the environment only; it is never written to any file.
"""
import argparse
import io
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import requests

API = "https://firms.modaps.eosdis.nasa.gov/api"
SOURCES = ["VIIRS_SNPP_SP", "VIIRS_NOAA20_SP", "VIIRS_NOAA21_SP",      # archive (standard processing)
           "VIIRS_SNPP_NRT", "VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT"]   # recent (near real time)
DAYS_PER_CALL = 10          # FIRMS area API allows 1-10 days per call
PAUSE_S = 0.4               # stay well under the per-key rate limit


def get(url, tries=4):
    for k in range(tries):
        try:
            r = requests.get(url, timeout=60)
            if r.status_code == 200:
                return r.text
            if r.status_code in (429, 500, 502, 503):
                time.sleep(5 * (k + 1)); continue
            sys.exit(f"FIRMS error {r.status_code}: {r.text[:200]}")
        except requests.RequestException as e:
            time.sleep(5 * (k + 1)); err = e
    sys.exit(f"network error: {err}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", default="76.2,11.2,77.1,11.7")
    ap.add_argument("--start"); ap.add_argument("--end")
    ap.add_argument("--season", action="store_true")
    a = ap.parse_args()
    key = os.environ.get("FIRMS_MAP_KEY")
    if not key:
        sys.exit("Set FIRMS_MAP_KEY first (see the top of this file).")

    avail = pd.read_csv(io.StringIO(get(f"{API}/data_availability/csv/{key}/all")))
    avail = avail[avail["data_id"].isin(SOURCES)]
    print("available sources:\n", avail[["data_id", "min_date", "max_date"]].to_string(index=False))

    out_dir = Path("data/raw/supplementary"); out_dir.mkdir(parents=True, exist_ok=True)
    frames, calls = [], 0
    for _, row in avail.iterrows():
        src = row["data_id"]
        d0 = max(datetime.fromisoformat(row["min_date"]).date(),
                 date.fromisoformat(a.start) if a.start else date.min)
        d1 = min(datetime.fromisoformat(row["max_date"]).date(),
                 date.fromisoformat(a.end) if a.end else date.max)
        d = d0
        while d <= d1:
            if a.season and d.month > 5:
                d = date(d.year + 1, 1, 1); continue
            n = min(DAYS_PER_CALL, (d1 - d).days + 1)
            txt = get(f"{API}/area/csv/{key}/{src}/{a.bbox}/{n}/{d.isoformat()}")
            calls += 1
            if txt.strip() and "latitude" in txt.splitlines()[0]:
                df = pd.read_csv(io.StringIO(txt))
                if len(df):
                    df["source"] = src
                    frames.append(df)
            print(f"\r{src} {d} ... calls {calls}, detections {sum(len(f) for f in frames)}", end="")
            d += timedelta(days=n)
            time.sleep(PAUSE_S)
        print()

    if not frames:
        sys.exit("No detections returned. Check the bbox (W,S,E,N) and dates.")
    df = pd.concat(frames, ignore_index=True)
    # SP and NRT can overlap in time: keep one copy of each detection
    df = df.drop_duplicates(subset=["latitude", "longitude", "acq_date", "acq_time"])
    out = out_dir / "firms_viirs_nilgiris.csv"
    df.to_csv(out, index=False)
    (out_dir / "firms_source_note.txt").write_text(
        f"Source: NASA FIRMS area API, VIIRS 375 m ({', '.join(sorted(df['source'].unique()))})\n"
        f"Bbox W,S,E,N: {a.bbox}\nDownloaded: {date.today().isoformat()}\n"
        f"Rows: {len(df)}  Date range: {df['acq_date'].min()} to {df['acq_date'].max()}\n"
        "Citation: see https://www.earthdata.nasa.gov/data/tools/firms (Acknowledgements & Citation)\n", encoding="utf-8")
    print(f"saved {len(df)} detections -> {out}")
    print(df.groupby(df["acq_date"].str[:4]).size().rename("detections per year").to_string())


if __name__ == "__main__":
    main()
