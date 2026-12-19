"""Shared helpers so the UI and run_all.py use the same grid and risk map."""
from pathlib import Path
import pickle

from .grid import synthetic_nilgiris

DRY_DAY = dict(temp_max=29, rh_min=20, wind_max=9, days_since_rain=14)   # demo day for the risk map


def data_source():
    """Which raw data to use: organisers' core data > built open data > synthetic stand-in."""
    core = Path("data/raw/core")
    if any(core.glob("*.csv")) and not (core / "SYNTHETIC").exists():
        return "core", core
    from .opendata import available
    if available():
        return "open", Path("data/raw/open_core")
    return "synthetic", core


def current_grid():
    p = Path("data/processed/grid_stack.npz")
    if p.exists():
        from .preprocess import load_grid_stack
        return load_grid_stack()
    return synthetic_nilgiris()


def current_risk(g):
    """(risk 0-1 for the optimiser, (ignition_prob, risk_class)) from the trained model,
    or (None, None) -> the optimiser falls back to the rule-based index."""
    p = Path("models/ignition_model.pkl")
    if not p.exists():
        return None, None
    from .model import ignition_prob_map, risk_class, risk_from_prob
    m = pickle.load(open(p, "rb"))["model"]
    prob = ignition_prob_map(m, g, DRY_DAY)
    return risk_from_prob(prob, g), (prob, risk_class(prob, g))
