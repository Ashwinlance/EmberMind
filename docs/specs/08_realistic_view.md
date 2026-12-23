# Spec 8: Realistic 3D view. BUILT 22 Dec 2026, upgraded 23 Dec (spec 9)

Asked for by Lance ("realistic graphics"), approved as "Full realistic 3D". Results do not change: only the drawing.

| Part | How |
|---|---|
| Ground | Sentinel-2 photo (10 m) on the 30 m DEM; the 3 × 3 boxes around it for the horizon; baked sun shadow and haze; lake outline from the 10 m land cover |
| Fire | flames on burning cells (height = the 4 intensity bins), ember glow, black burnt ground, charred trees, blue-green suppressed ground, bare-earth firebreaks |
| Smoke | rises from burning cells, drifts with the simulated wind |
| Units | small engine, crew and drone models with name plates; a failed unit turns grey and says DOWN; fires A / B / A + B; ★ where the new fire started |
| Controls | Play (a whole run in about 18 s), speed, time slider, Overview / Follow fire / Top / Orbit, drag, wheel (after a click, so the page still scrolls), arrow keys |
| Honesty | SIMULATED on every picture; "fire is computed on 100 m cells · flames, smoke, trees and vehicles are illustrative, not to scale · photo date · heights ×1.6" |
| Offline | three.js 0.159 (MIT) is stored in `fireline/scene3d/`; nothing is loaded from the internet; the photo is on disk |

**Data path:** `World` frames → `realistic.run_data()` (one byte per cell per step, zlib) → Streamlit component →
`scene.js` turns the bytes into a 64 × 64 texture → the graphics card draws every flame, puff and tree from that texture.

**Rules in the code (tested in `tests/test_realistic.py`):** flames exactly on the burning cells; same burned area, wind
and unit positions as the simulation; a real photo is never put on invented terrain; no web addresses in the scene.

**If it is slow or fails:** the Quality button (Auto lowers the sharpness by itself and raises it again); without 3D graphics it says so; 3D and 2D are one click away.
