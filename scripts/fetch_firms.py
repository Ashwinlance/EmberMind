"""Download NASA FIRMS VIIRS fire detections for the Nilgiris box via the FIRMS area API.

Run on your laptop (needs internet once; Fireline itself stays offline):
    1. put  FIRMS_MAP_KEY=your_key  in keys.env (project folder; or the app's Data setup tab)
    2. python scripts/fetch_firms.py --season
An environment variable FIRMS_MAP_KEY overrides keys.env. The key is never printed or written
anywhere else: every message that could quote a URL shows it only as ••••last4.

Options:
    --bbox W,S,E,N        default 76.2,11.2,77.1,11.7 (Nilgiris)
    --start YYYY-MM-DD    default: earliest date each source has
    --end   YYYY-MM-DD    default: latest date each source has
    --season              only Jan-May (the main fire season) -> far fewer calls

Output: data/raw/open/firms_viirs.csv + a "firms" entry in data/raw/open/sources.json
"""
import argparse
import io
import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
import requests  # noqa: E402

try:                       # trust the OS certificate store (e.g. antivirus HTTPS scanning re-signs traffic);
    import truststore      # certificates are still verified, just against the same roots the browser uses
    truststore.inject_into_ssl()
except ImportError:
    pass

from fireline import keys  # noqa: E402

API = "https://firms.modaps.eosdis.nasa.gov/api"
SOURCES = ["VIIRS_SNPP_SP", "VIIRS_NOAA20_SP", "VIIRS_NOAA21_SP",      # archive (standard processing)
           "VIIRS_SNPP_NRT", "VIIRS_NOAA20_NRT", "VIIRS_NOAA21_NRT"]   # recent (near real time)
DAYS_PER_CALL = 5           # FIRMS area API allows 1-5 days per call (was 10 until 2026)
PAUSE_S = 0.4               # stay well under the per-key rate limit
OUT = ROOT / "data" / "raw" / "open"


def get(url, key, tries=4):
    """GET with retries. Every error message goes through keys.redact, because the URL holds the key."""
    last = "no response"
    for k in range(tries):
        try:
            r = requests.get(url, timeout=60)
            if r.status_code == 200:
                return r.text
            last = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code in (429, 500, 502, 503):
                time.sleep(5 * (k + 1)); continue
            sys.exit(keys.redact(f"FIRMS error {last}", extra=[key]))
        except requests.RequestException as e:
            last = f"network error: {e}"
            time.sleep(5 * (k + 1))
    sys.exit(keys.redact(f"FIRMS gave up after {tries} tries ({last})", extra=[key]))


def vegetation_only(df):
    """VIIRS archive rows carry `type`: 0 = presumed vegetation fire, 1 volcano, 2 static land source
    (industry), 3 offshore. Near-real-time rows have no type: kept."""
    if "type" in df.columns:
        df = df[df["type"].isna() | (df["type"] == 0)]
    return df


def note(df, bbox):
    p = OUT / "sources.json"
    d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    d["firms"] = dict(file="firms_viirs.csv",
                      source="NASA FIRMS area API, VIIRS 375 m (" + ", ".join(sorted(df["source"].unique())) + ")",
                      bbox=bbox, rows=int(len(df)), date_range=f"{df['acq_date'].min()} to {df['acq_date'].max()}",
                      filter="presumed vegetation fires (type 0) where FIRMS gives the type",
                      licence="NASA open data; cite FIRMS (earthdata.nasa.gov/data/tools/firms)",
                      downloaded=date.today().isoformat())
    p.write_text(json.dumps(d, indent=2), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", default="76.2,11.2,77.1,11.7")
    ap.add_argument("--start"); ap.add_argument("--end")
    ap.add_argument("--season", action="store_true")
    a = ap.parse_args()
    key = keys.get("FIRMS_MAP_KEY")
    if not key:
        sys.exit("FIRMS_MAP_KEY not set: add it to keys.env in the project folder (see the top of this file).")
    print("FIRMS key:", keys.mask(key))

    avail = pd.read_csv(io.StringIO(get(f"{API}/data_availability/csv/{key}/all", key)))
    avail = avail[avail["data_id"].isin(SOURCES)]
    print("available sources:\n", avail[["data_id", "min_date", "max_date"]].to_string(index=False))

    OUT.mkdir(parents=True, exist_ok=True)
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
            if a.season:                                   # don't run past 31 May
                n = min(n, (date(d.year, 5, 31) - d).days + 1)
            txt = get(f"{API}/area/csv/{key}/{src}/{a.bbox}/{n}/{d.isoformat()}", key)
            calls += 1
            if txt.strip() and "latitude" in txt.splitlines()[0]:
                df = pd.read_csv(io.StringIO(txt))
                if len(df):
                    df["source"] = src
                    frames.append(df)
            print(f"\r{src} {d} ... calls {calls}, detections {sum(len(f) for f in frames)}", end="", flush=True)
            d += timedelta(days=n)
            time.sleep(PAUSE_S)
        print()

    if not frames:
        sys.exit("No detections returned. Check the bbox (W,S,E,N) and dates.")
    df = pd.concat(frames, ignore_index=True)
    # SP and NRT can overlap in time: keep one copy of each detection
    df = df.drop_duplicates(subset=["latitude", "longitude", "acq_date", "acq_time"])
    n_all = len(df)
    df = vegetation_only(df)
    out = OUT / "firms_viirs.csv"
    df.to_csv(out, index=False)
    note(df, a.bbox)
    print(f"saved {len(df)} detections ({n_all - len(df)} non-vegetation dropped) -> {out}")
    print(df.groupby(df["acq_date"].str[:4]).size().rename("detections per year").to_string())


if __name__ == "__main__":
    main()
