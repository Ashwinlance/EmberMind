"""Blackout: score CAL01 (the only scenario with a truth file). About a minute. Needs data/raw/organisers/ and the map built by run_all.py.

    python run_blackout.py               # -> reports/organisers/blackout.md
"""
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

if __name__ == "__main__":               # the guard is needed on Windows: the scoring runs in several processes
    from fireline.blackout_score import build
    t0 = time.time()
    build()
    print(open("reports/organisers/blackout.md", encoding="utf-8").read())
    print(f"[{time.time() - t0:.0f} s] -> reports/organisers/blackout.md")
