"""One command: data -> preprocessing -> model -> simulation experiments -> reports.

    python run_all.py            # full run (about 2-4 minutes)
    python run_all.py --quick    # fewer seeds, for a fast check

If data/raw/core/ is empty, SYNTHETIC stand-in data is generated first (clearly labelled).
Put the organisers' core datasets in data/raw/core/ and adapt the loaders in fireline/preprocess.py.
"""
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles default to cp1252
t0 = time.time()
quick = "--quick" in sys.argv
seeds = 3 if quick else 10


def say(msg):
    print(f"[{time.time() - t0:6.1f}s] {msg}", flush=True)


from fireline.pipeline import data_source
kind, raw = data_source()
if kind == "open":
    from fireline.opendata import build
    man = build()
    say("OPEN DATA: built Fireline inputs from data/raw/open/\n" +
        "\n".join(f"   {k}: {v}" for k, v in man["layers"].items()))
elif kind == "synthetic" and not any(raw.glob("*.csv")):
    from fireline.datagen import write_raw
    write_raw()
    say("no core or open datasets found -> wrote SYNTHETIC stand-in data to data/raw/core/")
else:
    say(f"using {kind} data in {raw}/")

from fireline.preprocess import run_pipeline
grid, weather, rep = run_pipeline(raw=raw)
say(f"G1-G3 preprocessing done: grid {grid.elevation.shape}, {len(weather)} weather steps of 10 min "
    "-> reports/data_quality_report.md")

from fireline.model import train
model, met, _ = train(grid, raw=raw) if (raw / "historical_ignitions.csv").exists() and \
    (raw / "daily_weather.csv").exists() else (None, None, None)
if model is None:
    if not ((raw / "historical_ignitions.csv").exists() and (raw / "daily_weather.csv").exists()):
        Path("models/ignition_model.pkl").unlink(missing_ok=True)
        Path("reports/model_metrics.md").write_text("# Ignition-probability model\n\nNot trained: no fire "
                                                    "history file yet. The optimiser uses the rule-based risk index.\n", encoding="utf-8")
    say("G8 model: not trained (see reports/model_metrics.md); rule-based risk index used")
else:
    say("G8 model trained -> reports/model_metrics.md\n" + met.round(4).to_string(index=False))

from fireline.pipeline import current_risk
risk, _ = current_risk(grid)

from fireline.evaluate import ablation, compare
df = compare(grid, seeds=seeds, risk=risk)
say(f"G6/G7/G10 comparison: {len(df)} runs -> reports/comparison.md")
print(Path("reports/comparison.md").read_text(encoding="utf-8").split("## Optimised vs baseline")[1])
t = ablation(grid, seeds=max(3, seeds // 2), risk=risk)
say("ablation -> reports/ablation.md\n" + t.to_string())

from fireline.belief import compare_fog
f = compare_fog(grid, seeds=2 if quick else 4)
say("fog of war -> reports/fog_of_war.md\n" + f.to_string())
say("done. Launch the UI with:  streamlit run app.py")
