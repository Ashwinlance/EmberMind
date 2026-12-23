"""Blackout: score CAL01 (the only scenario with a truth file) and write the forecasts for BLIND01 and BLIND02.
About a minute and a half. Needs data/raw/organisers/ and the map built by run_all.py.

    python run_blackout.py               # both -> reports/organisers/blackout.md and the blind predictions
    python run_blackout.py --export      # only the blind predictions
"""
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

if __name__ == "__main__":               # the guard is needed on Windows: the work runs in several processes
    from fireline.blackout_export import ANSWERS, export
    from fireline.blackout_score import build
    t0 = time.time()
    if "--export" not in sys.argv:
        build()
        print(Path("reports/organisers/blackout.md").read_text(encoding="utf-8"))
    table, path = export()
    print(f"\nBlind forecasts, cells named per checkpoint (there is no truth, so no accuracy) -> {path.as_posix()}")
    print(table.groupby(["scenario_id", "cutoff_step"])[ANSWERS].sum().to_string())
    print(f"[{time.time() - t0:.0f} s]")
