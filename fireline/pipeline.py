"""Which map: shared by the UI, run_all.py and the scripts, so they all use the same grid and risk map.

Two maps: the organisers' core data (default) and our open data for the Nilgiris box (second map). Without either,
the synthetic test grid stands in, clearly labelled."""
from pathlib import Path
import pickle

from . import organisers
from .grid import rule_risk_index, synthetic_nilgiris

DRY_DAY = dict(temp_max=29, rh_min=20, wind_max=9, days_since_rain=14)   # demo day for the risk map
MAPS = {"organisers": "Organisers' core data", "nilgiris": "Nilgiris open data (Pykara, box A)",     # first = default
        "synthetic": "Synthetic test grid"}


def map_of(grid):
    """Name in MAPS of a loaded grid."""
    return {"organisers_core": "organisers", "processed_open_data": "nilgiris"}.get(grid.name, "synthetic")


def grid_path(name):
    return Path("data/processed", name, "grid_stack.npz")


def reports_dir(name):
    return Path("reports", name)


def raw_maps():
    """Maps whose raw files are on this computer, default first (synthetic only if there is no other)."""
    from .opendata import available
    have = dict(organisers=organisers.available(), nilgiris=available())
    return [m for m in have if have[m]] or ["synthetic"]


def built_maps():
    """Maps run_all.py has already processed, default first."""
    return [m for m in MAPS if grid_path(m).exists()] or ["synthetic"]


def build_map(name):
    """Raw files -> processed map and its data quality report. Returns (grid, weather, folder of the raw files)."""
    from .preprocess import run_pipeline
    out, reports = grid_path(name).parent, reports_dir(name)
    if name == "organisers":
        grid, weather, _ = organisers.build(out=out, reports=reports)
        return grid, weather, organisers.RAW / "core_reference"
    if name == "nilgiris":
        from .opendata import build
        build()
        raw = Path("data/raw/open_core")
    else:
        from .datagen import write_raw
        raw = Path("data/raw/core")
        if not any(raw.glob("*.csv")):
            write_raw()
    grid, weather, _ = run_pipeline(raw=raw, out=out, reports=reports)
    return grid, weather, raw


def current_grid(name=None):
    """The processed map `name` (default: the first one built), or the synthetic grid if it is not built."""
    p = grid_path(name or built_maps()[0])
    if p.exists():
        from .preprocess import load_grid_stack
        return load_grid_stack(p)
    return synthetic_nilgiris()


def current_risk(g, weather=None):
    """(risk 0-1 for the optimiser, (ignition_prob, risk_class)) from the trained model,
    or (None, None) -> the optimiser falls back to the rule-based index.
    The model learned from past fires in the Nilgiris, so the organisers' map (no past ignitions) never uses it.
    With `weather` (a 10-min weather row), the day's max wind is the current wind speed and the
    blended rule index is weather-aware: used for predictive reassessment after a disruption."""
    p = Path("models/ignition_model.pkl")
    if g.spread or not p.exists():
        return None, None
    from .model import ignition_prob_map, risk_class, risk_from_prob
    m = pickle.load(open(p, "rb"))["model"]
    day = dict(DRY_DAY, wind_max=float(weather["wind_speed"])) if weather else DRY_DAY
    prob = ignition_prob_map(m, g, day)
    return risk_from_prob(prob, g, weather), (prob, risk_class(prob, g))


def risk_map(g):
    """The risk map to show and plan with: the trained model if this map has one, else the rule-based index."""
    risk, pack = current_risk(g)
    return (rule_risk_index(g) if risk is None else risk), pack
