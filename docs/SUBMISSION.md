# Submission (ready to paste)

## 1. Title

**EmberMind: Wildfire Intelligence That Learns the Fire While Fighting It**

*Safer alternative, supported by every result on the organisers' data:* **EmberMind: Wildfire Intelligence That Gets Ahead of the Fire**.
Learning a hidden spread rate helped by 14% on our Nilgiris map (4 seeds) but by only 3% on the organisers' map (10 seeds), so expect a question
about "learns".

## 2. Executive summary

<!-- summary:start -->
**Problem.** Wildfires grow faster than people can re-plan. Reports arrive late, units are few, and when the wind turns, a good plan can fail within minutes.

**Solution.** EmberMind is an offline wildfire simulation and decision-support platform. It forecasts where a fire will go, sends limited units to the cells that matter most, explains every order, and re-plans when conditions change, without restarting.

**Technical architecture.** A cleaning pipeline prepares the organisers' terrain, weather and unit files. A spread model fitted on 12,000 supplied records drives a 64 × 64 simulation in 10-minute steps; on unseen scenarios it scores ROC-AUC 0.83, against 0.68 for wind alone. A planner combines a three-hour forecast with Hungarian assignment. During a blackout, a particle filter tracks the fire from late, noisy packets. A Streamlit and three.js interface shows it all in 3D.

**Impact (simulated).** Across 50 runs with units leaving after an assumed 60 minutes, no fire escaped EmberMind within 12 hours. A nearest-fire baseline lost 36, and a stronger coordinated rule lost 14. Median burned area was 74 hectares, against 2,092 and 92; the stronger rule still won 6 runs. After a wind reversal, a unit failure and a second fire at hour two, adapting cut further burning from 328 to 44 hectares on average, although the original plan was slightly better in 5 of 10 seeds. These are simulation results, not validated against real fires.
<!-- summary:end -->

## 3. Repository

https://github.com/Ashwinlance/EmberMind

## 4. Slides

`docs/EmberMind_slides.pptx` (8 slides: problem, solution, architecture, data, Wind Shift, Blackout, results, limitations). Its pictures show
the Nilgiris map, not the organisers' terrain.

## 5. Video

`reports/video/steady_wind_shift.mp4` (39 s). It is not in the repository because it shows the organisers' terrain.

1. Ask the organisers whether the video may be public.
2. If yes: YouTube → Create → Upload video → visibility **Unlisted** → paste the link into the submission form.
3. If no, or no answer: use the form's own file upload, or publish the Nilgiris video instead, `reports/video/long_burn_wind_shift.mp4` (open data only).
   It shows the same features, but its wind shift at hour 12 is a tie on burned area.

## Where the numbers come from

| Number | Report (`reports/organisers/`) |
|---|---|
| ROC-AUC 0.83 and 0.68, 12,000 records | `spread_model.md` |
| 0, 36 and 14 of 50 fires not contained; median 74, 2,092 and 92 ha; 6 of 50 runs lost | `comparison.md` |
| Wind shift 328 → 44 ha, 5 of 10 seeds lost | `wind_shift.md` |
| Other delays than the assumed 60 minutes | `delay.md` |
| Learning the spread rate, 3% | `fog_of_war.md` |
