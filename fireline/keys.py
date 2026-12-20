"""API keys: enter once in keys.env (or the app's Data setup tab), used automatically everywhere.

keys.env (project folder, never committed, never zipped):
    FIRMS_MAP_KEY=...
    OPENTOPO_API_KEY=...        # optional: the DEM tile can also be downloaded without a key

An environment variable with the same name overrides the file. Keys are never printed in full.
"""
from __future__ import annotations

import os
from pathlib import Path

KEYS_FILE = Path(__file__).resolve().parents[1] / "keys.env"     # project folder, wherever you run from
KNOWN = {"FIRMS_MAP_KEY": "NASA FIRMS (fire history)",
         "OPENTOPO_API_KEY": "OpenTopography (DEM, optional)"}


def load(path: Path = KEYS_FILE) -> dict:
    keys = {}
    if Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if v.strip():
                    keys[k.strip()] = v.strip()
    for k in KNOWN:
        if os.environ.get(k):
            keys[k] = os.environ[k]
    return keys


def get(name: str, path: Path = KEYS_FILE):
    return load(path).get(name)


def save(updates: dict, path: Path = KEYS_FILE):
    """Merge non-empty values into keys.env; an empty string removes that key."""
    keys = {}
    if Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                keys[k.strip()] = v.strip()
    for k, v in updates.items():
        if v is None:
            continue
        if v == "":
            keys.pop(k, None)
        else:
            keys[k] = v.strip()
    body = "# Fireline API keys. Private: never commit or share this file.\n" + \
        "".join(f"{k}={v}\n" for k, v in keys.items())
    Path(path).write_text(body, encoding="utf-8")


def mask(value) -> str:
    return "not set" if not value else f"set (••••{value[-4:]})"


def redact(text, path: Path = KEYS_FILE, extra=()) -> str:
    """Replace every known key value in `text` (e.g. an error that quotes a URL) with ••••last4."""
    text = str(text)
    for v in [*load(path).values(), *extra]:
        if v and len(v) >= 6:
            text = text.replace(v, f"••••{v[-4:]}")
    return text


def status(path: Path = KEYS_FILE) -> dict:
    k = load(path)
    return {name: mask(k.get(name)) for name in KNOWN}
