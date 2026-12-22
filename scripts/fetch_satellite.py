"""Download a real satellite photo of the study area ONCE, for the Realistic 3D view (needs internet, no key).

    python scripts/fetch_satellite.py                      # clearest Sentinel-2 photo, January to April 2026
    python scripts/fetch_satellite.py --dates 2025-01-01/2025-04-30

Only the few image tiles that cover the 6.4 km box are read, not the whole 110 km scene. Saves, in data/raw/open/:
    satellite_box.jpg    true-colour photo on exactly the grid's box (row 0 = north), 10 m pixels
    satellite_around.jpg the 3 x 3 boxes around it, 30 m pixels (only for the horizon)
    satellite_box.json   scene id, date, cloud cover and the box it was cut for
    sources.json         + source, licence and date, like every other dataset
The photo is only drawn. It is never an input to the simulation, so no result depends on it.
"""
import argparse
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform_bounds
from rasterio.windows import from_bounds as from_bounds_window

from fetch_open_data import OUT, UA, note, requests          # also sets up the certificate store
from fireline.geo import bounds, load_area

SEARCH = "https://earth-search.aws.element84.com/v1/search"   # public catalogue of Sentinel-2 on AWS
SIZE = 640                                                    # 6.4 km / 10 m
CHUNK = 1 << 18                                               # download in 256 kB pieces, 16 at a time


def get_range(url, a, n):
    """n bytes of a remote file starting at byte a (a few retries: the server is far away)."""
    for _ in range(4):
        try:
            r = requests.get(url, timeout=30, headers={**UA, "Range": f"bytes={a}-{a + n - 1}"})
            if r.status_code == 206:
                return a, r.content
        except requests.RequestException:
            pass
    raise SystemExit("download failed: check the connection and run this again")


def cut(url, box, level, tmp):
    """The photo resampled onto SIZE x SIZE pixels of `box`. `tmp` starts as just the file's header; rasterio reads
    from it where each image tile sits, and only the tiles under the box are downloaded into place."""
    with rasterio.open(tmp) as full, rasterio.open(tmp, **level) as src:
        ovr = level.get("overview_level")
        win = from_bounds_window(*transform_bounds("EPSG:4326", src.crs, *box, densify_pts=21), src.transform)
        bh, bw = src.block_shapes[0]
        rows = range(int(win.row_off - 4) // bh, int(win.row_off + win.height + 4) // bh + 1)
        cols = range(int(win.col_off - 4) // bw, int(win.col_off + win.width + 4) // bw + 1)
        tile = lambda what, r, c: int(full.get_tag_item(f"BLOCK_{what}_{c}_{r}", "TIFF", bidx=1, ovr=ovr))
        parts = [(tile("OFFSET", r, c), tile("SIZE", r, c)) for r in rows for c in cols]
    jobs = [(a + k, min(CHUNK, n - k)) for a, n in parts for k in range(0, n, CHUNK)]
    print(f"  {len(parts)} tiles, {sum(n for _, n in parts) / 1e6:.1f} MB", flush=True)
    with ThreadPoolExecutor(16) as pool, open(tmp, "r+b") as f:
        for a, data in pool.map(lambda job: get_range(url, *job), jobs):
            f.seek(a)
            f.write(data)
    with rasterio.open(tmp, **level) as src, WarpedVRT(src, crs="EPSG:4326", transform=from_bounds(*box, SIZE, SIZE),
                                                       width=SIZE, height=SIZE, resampling=Resampling.cubic) as v:
        return v.read([1, 2, 3])


def inside(x, y, ring):
    """Is the point inside the polygon? (count how many edges lie to its right)"""
    hits = [(y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1
            for (x1, y1), (x2, y2) in zip([p[:2] for p in ring], [p[:2] for p in ring[1:]])]
    return sum(hits) % 2 == 1


def best_scene(box, dates):
    """The least cloudy scene whose photographed strip covers the whole box."""
    w, s, e, n = box
    r = requests.post(SEARCH, timeout=60, headers=UA, json={
        "collections": ["sentinel-2-l2a"], "bbox": box, "datetime": "/".join(d + "T00:00:00Z" for d in dates.split("/")),
        "limit": 100, "query": {"eo:cloud_cover": {"lt": 10}}})
    r.raise_for_status()
    full = [f for f in r.json()["features"]
            if all(inside(x, y, f["geometry"]["coordinates"][0]) for x in (w, e) for y in (s, n))]
    if not full:
        raise SystemExit("no clear scene in those dates: try --dates with another dry season")
    return min(full, key=lambda f: f["properties"]["eo:cloud_cover"])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dates", default="2026-01-01/2026-04-30")
    a = ap.parse_args()
    area = load_area()
    box = list(bounds(area))
    w, south, e, n = box
    around = [w - (e - w), south - (n - south), e + (e - w), n + (n - south)]
    sc = best_scene(around, a.dates)
    day, cloud = sc["properties"]["datetime"][:10], sc["properties"]["eo:cloud_cover"]
    print(f"{sc['id']} · {day} · {cloud:.2f}% cloud in the whole scene")
    url = sc["assets"]["visual"]["href"]
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp()) / "scene.tif"
    tmp.write_bytes(get_range(url, 0, 1 << 19)[1])                       # the header: size, position, list of tiles
    for name, b, level in (("satellite_box", box, {}), ("satellite_around", around, dict(overview_level=0))):
        rgb = cut(url, b, level, tmp)
        empty = float((rgb.max(0) == 0).mean())
        if empty > 0.001:
            raise SystemExit(f"{empty:.1%} of {name} is empty: try --dates with another period")
        with rasterio.open(OUT / f"{name}.jpg", "w", driver="JPEG", width=SIZE, height=SIZE, count=3, dtype="uint8",
                           quality=92) as d:
            d.write(rgb)
        (OUT / f"{name}.jpg.aux.xml").unlink(missing_ok=True)
        print(f"saved {OUT / name}.jpg · mean RGB {np.round(rgb.reshape(3, -1).mean(1)).astype(int)}", flush=True)
    info = dict(scene=sc["id"], date=day, scene_cloud_pct=round(cloud, 2), bounds=box, pixels=SIZE)
    (OUT / "satellite_box.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    note("satellite", file="satellite_box.jpg, satellite_around.jpg",
         source=f"Copernicus Sentinel-2 L2A true colour, scene {sc['id']} ({day}), via Earth Search on AWS",
         licence=f"free and open Copernicus Sentinel data; contains modified Copernicus Sentinel data {day[:4]}",
         used_for="drawing only (Realistic 3D view)")
    tmp.unlink()


if __name__ == "__main__":
    main()
