"""Where the 64 x 64 grid sits on Earth. The study area is set once in configs/study_area.json."""
from __future__ import annotations

import json
import math
from pathlib import Path

H = W = 64
CELL_M = 100.0
AREA_FILE = Path("configs/study_area.json")
DEFAULT_AREA = dict(name="Ooty test box (change after choosing the box from FIRMS)",
                    center_lat=11.41, center_lon=76.70)


def load_area(path=AREA_FILE) -> dict:
    if Path(path).exists():
        return {**DEFAULT_AREA, **json.loads(Path(path).read_text(encoding="utf-8"))}
    return dict(DEFAULT_AREA)


def save_area(area: dict, path=AREA_FILE):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(area, indent=2), encoding="utf-8")


def bounds(area: dict, buffer_m: float = 0.0):
    """(west, south, east, north) in degrees for the 6.4 km x 6.4 km grid (+ optional buffer)."""
    half = H * CELL_M / 2 + buffer_m
    dlat = half / 111_320.0
    dlon = half / (111_320.0 * math.cos(math.radians(area["center_lat"])))
    return (area["center_lon"] - dlon, area["center_lat"] - dlat,
            area["center_lon"] + dlon, area["center_lat"] + dlat)


def cell_to_latlon(area: dict, r, c):
    w, s, e, n = bounds(area)
    lat = n - (r + 0.5) * (n - s) / H
    lon = w + (c + 0.5) * (e - w) / W
    return lat, lon


def latlon_to_cell(area: dict, lat, lon):
    w, s, e, n = bounds(area)
    r = int((n - lat) / (n - s) * H)
    c = int((lon - w) / (e - w) * W)
    return r, c


def inside(area: dict, lat, lon) -> bool:
    w, s, e, n = bounds(area)
    return s <= lat < n and w <= lon < e
