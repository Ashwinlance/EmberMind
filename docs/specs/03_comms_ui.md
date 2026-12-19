# Spec 3: Comms tab (the logic already exists in `fireline/comms.py`)

## Simulation call (cached)
`World(grid, scenario, "optimised", seed, steps, risk)`; attach `w.comms = Comms(w, relay=toggle)`;
`w.run(record=True)`. Add to `render.snapshot`: comms drone position, queued message count,
per-unit link status (direct / relay / none).

## Layout
1. Toggle **Drone relay ON/OFF** (re-runs; shows the difference live).
2. Metric row: detection min · first dispatch min · radio coverage % · unit-minutes out of contact ·
   mean / max message delay · escalations · CAP files.
3. **Coverage map** at the selected step: dead zones shaded, command post ★, relay towers ◆,
   relay drone ✕, units coloured by link (green direct, blue relay, red none), villages labelled.
4. **Message feed** table with filters (phase BEFORE/DURING/AFTER, priority FLASH/URGENT/ROUTINE,
   to = Higher Authority only); rows waiting in dead zones highlighted.
5. **Chain of command** counts: units → sector lead → commander → authority.
6. Downloads: `sitrep.md`, `after_action_report.md`, `messages.csv`, CAP files as a zip (status Exercise).
7. After task 1: disruption messages (wind reversal, unit down, new ignition) appear as FLASH.

## Acceptance
Streamlit AppTest runs the tab without exceptions; relay ON shows lower delay than OFF on the default
scenario; CAP zip contains valid XML (reuse `tests/test_comms.py` checks).
