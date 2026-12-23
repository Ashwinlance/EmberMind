# Spec 9: More realistic 3D and 2D. BUILT 23 Dec 2026

Asked for by Lance ("increase the realistic 3D and 2D"), approved with "Build it". Results do not change: only the drawing.
Everything is painted in code: no new downloads, no picture files, no new packages.

| Part | How |
|---|---|
| Ground, light, sky | close-up grain by land cover, sun, soft tree and hill shadows, haze, clouds, water that reflects the sky; a film-like colour curve |
| Organisers' map | has no photo, so its ground is painted from the supplied land cover, fuel density and moisture. The hills outside the white line are our own hills mirrored outward: **invented, and the view says so** |
| Plants | broadleaf trees, pines, shrubs and grass tufts painted in code; more plants where the fuel density is higher; they sway with the simulated wind; burnt trees stay as black trunks |
| Units | more detailed engines, crews and drones; name plates move apart when they would overlap |
| Water and digging | drawn only in a step where the simulation treated a cell with that unit, from the unit to that cell |
| Fire and smoke | fuller flames with sparks, firelight on the ground nearby, thicker smoke lit by the fire, smoke shadow on the ground |
| Realistic 2D map | `paint.py`: the photo (Nilgiris) or the painted ground (organisers), 12 pixels per cell, black burnt ground, glowing cells, smoke. **"Exact cells"** switches to the plain squares |
| Camera | after a new fire starts, the overview moves so that all fires stay in the picture (until you turn it yourself) |
| Quality button | Auto (default): fewer pixels while the computer is slow, more again when it is fast. High: always sharp. Fast: fewer pixels, plants, flames and smoke puffs. Remembered in the browser |

**What was wrong before:** the view lowered its sharpness while the page was still loading and never raised it again.
That was the main reason for the blurry picture. Auto now waits for the page to load and goes back up.

**Speed (two maps side by side, 1400 × 650, this laptop's Intel graphics, on battery; old and new measured right after
each other):** Nilgiris overview / fire / near view 23.0 / 25.4 / 18.4 ms per picture before, 27.4 / 25.7 / 20.2 ms
now, 16.4 / 17.2 / 12.5 ms with "Fast"; organisers' map 22.1 / 26.0 / 25.9 ms before, 30.0 / 35.5 / 24.3 ms now, 21.0 / 23.0 / 17.4 ms with "Fast".
So at the same sharpness the new scene costs up to 37 % more time per picture, and "Fast" is faster than the old one. In
the app (Wind shift tab, two maps, 930 × 520, full sharpness) it ran at 17 ms, about 60 pictures a second. The realistic
2D map takes about 0.12 s per picture.

**Honesty:** the organisers' land cover changes at random from cell to cell and the fire spreads by it, so it is drawn as
supplied, not smoothed. Cell edges in the 2D map wobble by less than 0.4 cell: the middle of every cell always shows that
cell's own state (tested).

**Tests:** `tests/test_paint.py` (9), two more in `tests/test_realistic.py` (water only where a unit works; recording does
not change the run), the exact-cells switch in the app test. 96 tests in all.
