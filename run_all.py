"""One command: data -> preprocessing -> models -> simulation experiments -> reports.

    python run_all.py                    # the default map: the organisers' data if it is here (a few minutes)
    python run_all.py --map nilgiris     # the second map (our open data)
    python run_all.py --build            # only clean the data and build the maps, no experiments (about 20 s)
    python run_all.py --quick            # fewer seeds, for a fast check

Organisers' data: unzip it into data/raw/organisers/ (it is not in the repository). Without any dataset, a SYNTHETIC
stand-in is generated first and clearly labelled. Reports go to reports/<map>/.
"""
import argparse
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles default to cp1252
from fireline.pipeline import MAPS, build_map, current_risk, grid_path, raw_maps, reports_dir


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", choices=list(MAPS), default=raw_maps()[0])
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--workers", type=int, default=6, help="runs at the same time (the results do not depend on it)")
    a = ap.parse_args()
    t0 = time.time()
    seeds = 3 if a.quick else 10


    def say(msg):
        print(f"[{time.time() - t0:6.1f}s] {msg}", flush=True)


    for other in raw_maps():                     # the app offers every map that is built
        if other != a.map and (a.build or not grid_path(other).exists()):
            build_map(other)
            say(f"built the map '{other}': {MAPS[other]}")
    grid, weather, raw = build_map(a.map)
    out = reports_dir(a.map)
    say(f"G1-G3 '{a.map}' ({MAPS[a.map]}): grid {grid.elevation.shape}, {len(weather)} weather steps of 10 min "
        f"-> {(out / 'data_quality_report.md').as_posix()}")

    if grid.spread:
        say(f"spread fitted on the supplied history -> {(out / 'spread_model.md').as_posix()}; no past ignitions in these files, "
            "so the rule-based risk index is used")
    elif (raw / "historical_ignitions.csv").exists() and (raw / "daily_weather.csv").exists():
        from fireline.model import train
        model, met, _ = train(grid, raw=raw, out_reports=out)
        say("G8 model trained -> model_metrics.md\n" + met.round(4).to_string(index=False) if model is not None else
            "G8 model: not trained (see model_metrics.md); rule-based risk index used")
    else:
        (out / "model_metrics.md").write_text("# Relative fire-risk ranking model\n\nNot trained: no fire history file yet. "
                                              "The optimiser uses the rule-based risk index.\n", encoding="utf-8")
        say("G8 model: no fire history file, rule-based risk index used")
    if a.build:
        sys.exit(say("maps are ready. Launch the UI with:  python -m streamlit run app.py"))
    risk, _ = current_risk(grid)

    from fireline.evaluate import ablation, compare, delay_sweep, grid_delay
    df = compare(grid, seeds=seeds, risk=risk, out_dir=out, workers=a.workers)
    if grid_delay(grid):
        delay_sweep(grid, seeds=seeds, risk=risk, out_dir=out, workers=a.workers)
        say("delay before the units leave: 0 to 120 min -> delay.md")
    say(f"G6/G7/G10 comparison: {len(df)} runs -> comparison.md")
    print((out / "comparison.md").read_text(encoding="utf-8").split("## Optimised vs baseline", 1)[1])
    t = ablation(grid, seeds=max(3, seeds // 2), risk=risk, out_dir=out, workers=a.workers)
    say("ablation -> ablation.md\n" + t.to_string())

    from fireline.belief import compare_fog
    f = compare_fog(grid, seeds=2 if a.quick else 10 if grid.units else 4, out=out / "fog_of_war.md", workers=a.workers)
    say("fog of war -> fog_of_war.md\n" + f.to_string())

    from fireline.disrupt import compare_wind_shift
    compare_wind_shift(grid, seeds=seeds, risk=risk, ablation=not a.quick, out_dir=out, workers=a.workers)
    md = (out / "wind_shift.md").read_text(encoding="utf-8")
    say("12th-hour wind shift -> wind_shift.md\n" +
        "\n".join(l for l in md.splitlines() if l.startswith(("## ", "| adapted vs"))))

    from fireline.comms import Comms, compare_relay
    t = compare_relay(grid, seeds=2 if a.quick else 4, risk=risk, out=out / "comms.md")
    say("comms: drone relay on vs off -> comms.md\n" + t.to_string())
    from fireline.world import World
    w = World(grid, "wind_shift", "optimised", seed=0, risk=risk)
    w.comms = Comms(w, relay=True)
    w.run()
    w.comms.save(out / "comms_demo")
    say(f"sample comms run -> comms_demo/ ({len(w.comms.msgs)} messages, "
        f"{w.comms.metrics()['cap_files']} CAP files, status Exercise)")
    say(f"done, everything is in {out.as_posix()}/. Launch the UI with:  python -m streamlit run app.py")


if __name__ == "__main__":                   # needed: the parallel runs start this file again
    main()
