# Spec 7: Graphics (3D terrain view, 2D polish, backup video). BUILT 22 Dec 2026

**As built, where it differs from the plan below:** the terrain is a `go.Mesh3d` with one colour per cell
(`intensitymode="cell"`), not a `go.Surface`, because a surface blends colours between neighbouring cells and drew
false fringes. Play is one figure with the runs side by side in their own 3D scenes; the frame stride is picked so
runs × frames ≤ 160 (< 3 MB). Cameras: oblique, top, follow fire. The fire-front outline is 2D only. Trails are
in 2D and 3D. The default view and the video were replaced later the same day by `08_realistic_view.md`. The Results bars show best and worst seed as whiskers. Video: 39 s, long_burn on box A.

Goal: make the 12th-hour story easy to see: the terrain, the fire turning with the wind, units re-assigning,
fire B. Everything stays offline (Streamlit's bundled plotly.js, no map tiles, no CDN). Labels stay: the
SIMULATION banner on every page; terrain/vegetation REAL or ASSUMED from the data manifest; video watermark.

## 1. 3D terrain view (`fireline/render3d.py`, new)
- **Surface:** `go.Surface(z=grid.elevation)` built once per grid (cached). Height exaggeration (slider 1–4,
  default 2.5) is applied as `scene.aspectratio.z = elevation range / 6.4 km × factor`, so markers use real
  heights and nothing is recomputed when the slider moves. Plotly lighting gives the hillshade.
- **Colour layers** (selector): fire state on vegetation · vegetation · risk · newly at risk (after a
  disruption) · radio coverage (line of sight from the command post + towers, `belief.viewshed`, cached).
  One scalar `surfacecolor` per layer with a combined colour scale: the lower part is the layer's ramp,
  the top bins are fire states, so the fire shows on every layer:
  burning = glow by intensity (4 bins dark orange → yellow, intensity = water still needed per cell,
  `state.heat`, which scales with fuel load × density), burned = near-black, suppressed = blue, firebreak = light grey.
- **Units:** `Scatter3d` markers 15 m above the ground (drone 120 m), engine square, crew diamond, drone
  cross; failed unit = grey ✕ with "E2 DOWN"; trails = the last 6 positions as thin lines.
- **Wind:** one `go.Cone` above the highest corner pointing where the wind blows to, sized by speed; it flips
  at the disruption. Wind text in the title.
- **Labels:** fires A/B (text at the burning centroid, from the same `fire_labels` as 2D), new fire ★.
- **Camera presets:** Top · Oblique (default) · Follow fire (centre on the burning centroid).
- **Time:** step slider (server side, per rerun) + **Play** as client-side Plotly frames (no rerun per step).
  Each frame carries only `surfacecolor` (small ints), unit/label/trail coordinates and the cone, never the
  64 × 64 geometry; `uirevision` keeps the camera while playing. Budget: < 3 MB of figure JSON for 144 steps.
- **Where:** a 2D/3D toggle (2D default) in Simulation, Wind shift (original vs adapted side by side, or one
  3D view with a strategy switch if two WebGL scenes are slow) and Command (live incident, after ⚡ Disrupt now).
- Caption under each 3D view: "Terrain: REAL Copernicus DEM, height ×2.5" (or "SYNTHETIC terrain") and the
  vegetation/fuel labels from `open_manifest.json`.

## 2. 2D polish (`fireline/render.py`, `app.py`)
- **One palette** (`render.PALETTE`) used by 2D, 3D, legend and video; one legend block (fire states, unit
  symbols, ★, ✕, A/B, overlays) shown under every map. Light and dark: Plotly templates `fireline_light` /
  `fireline_dark` picked from `st.context.theme.type`; map colours identical in both, only text/background change.
- **Fire intensity as brightness** (same 4 bins as 3D); **fire-front outline** = a contour line around the
  burnt area (`go.Contour` at 0.5 on the burnt mask); **unit trails** (last 6 positions). Trails come from a
  small per-unit history the world keeps (`World.trails`, 6 positions), so they also work in the live Command tab.
- **KPI header** above the maps in Simulation, Command and Wind shift: burned ha · contained (time or "no") ·
  units active / total (failed and cooling-down excluded) · wind now (speed, from, arrow).
- **Charts:** replace the 5 `st.line_chart` calls with Plotly lines in the template (burned area over time,
  burned after the disruption, fog-of-war learning curves); Results tab gets a bar chart (mean ± spread) of
  additional burned ha: original vs adapted vs baseline per case, from `reports/wind_shift.csv`.

## 3. Backup video (`scripts/make_video.py`, new)
- Runs the `long_burn` wind-shift comparison once (seed 0, `record=True`), draws each frame with the same
  `render3d` figure, exports PNGs and writes `reports/video/long_burn_wind_shift.mp4` (1280 × 720, H.264)
  + `poster.png`.
- Storyboard (~40 s): slow orbit over the terrain with fire A burning (4 s) → hours 0–12 sped up (8 s) →
  hold at the disruption with captions "wind reverses ×1.8 · E2 fails · fire B starts" (3 s) → adapted
  response, units re-assigning, fire turning (20 s) → end card: original vs adapted additional burned ha (4 s).
  Burned-in "SIMULATED" watermark and the REAL/ASSUMED terrain line.
- Tools: PNG export with **kaleido** (one `pip install kaleido`; it drives the Chrome already on this
  laptop) so the clip looks exactly like the app; MP4 with **imageio-ffmpeg** (already installed, bundles
  ffmpeg). If kaleido's 3D export is too slow or fails: render the same frames with matplotlib 3D
  (installed). Last resort: screen-record the app (Win + Alt + R).

## Files
| file | change |
|---|---|
| `fireline/render3d.py` (new) | surface, colour layers, frame updates, Plotly animation frames, camera presets |
| `fireline/render.py` | `PALETTE`, intensity bins, fire-front outline, trails in `snapshot`, templates, legend |
| `fireline/world.py` | `trails`: last 6 positions per unit (a few lines in `tick`) |
| `app.py` | 2D/3D toggle in 3 tabs, KPI header, legend, Plotly charts, Results bar chart |
| `scripts/make_video.py` (new) | backup MP4 + poster |
| `tests/test_render.py` (new) | see tests below |
| `requirements.txt` | `kaleido` (video script only) |
| docs | ROADMAP, DEMO.md (3D moment + backup video), STATUS, CLAUDE.md (architecture row, test count) |

## Time estimate (≈ 5 h)
3D view ≈ 2.5 h (surface + layers + fire colours 45 min, units/trails/cone/labels 30 min, cameras + slider +
play frames 30 min, toggles in 3 tabs 30 min, tests 15 min) · 2D polish ≈ 1.5 h · video ≈ 45 min
(of which ~10 min is unattended rendering) · screenshots + fixes 15 min.

## Build order (most demo value first)
1. 3D core: surface, fire-state layer, units, failed ✕, ★, A/B, wind cone, step slider, toggle in the
   **Wind shift** tab.
2. Backup video (built on 1).
3. KPI header + one palette/legend + light/dark.
4. Play (client-side frames), camera presets, toggle in Simulation and Command.
5. Other colour layers, trails, fire-front outlines, intensity brightness in 2D, chart restyling, Results bars.

No deadline: all five steps are built (Lance, 21 Dec). Tasks 2 (Data setup tab) and 3 (Comms tab) stay
skipped; the radio-coverage layer covers part of task 3's dead-zone map.

## Tests
- **pytest (`tests/test_render.py`, offline):** palette covers every cell state and unit kind; 3D figure
  builds for the synthetic grid; a frame update changes only colours/markers, never the geometry; the wind
  cone points to wind_from + 180 and flips after `disrupt.apply`; a failed unit is drawn as a grey ✕ at its
  last cell; burning intensity bins are ordered; figure JSON for 144 frames < 3 MB; no `http` URLs in the
  figure JSON (offline).
- **AppTest (headless):** each of the 3 tabs in 2D and 3D, every colour layer, every camera preset, step
  slider, Play button present, ⚡ Disrupt now then 3D: no exceptions; KPI metrics present with sane values.
- **Screenshots (in-app browser, `fireline-ui` launch config):** each tab in 2D and 3D, light and dark;
  check legend readability, labels not overlapping, fire visible on every layer. Network panel shows only
  localhost requests (the real Wi-Fi-off run is task 6). Step-slider update < 0.5 s on this laptop.
- **Video:** duration 30–60 s, 1280 × 720; pull 3 frames back out with imageio (before, at, after the
  disruption) and look at them.
