# Lineguard C2 mock-up (Strandzha)

Single-page map dashboard that plays back a precomputed, seeded scenario.

```bash
./serve.sh          # from the repo root; serves on 0.0.0.0:8080
```

Open `http://<fedora-ip>:8080` from any machine on the LAN. Re-generate the data after editing the scenario:

```bash
python3 c2_system/sim/simulate.py   # ~2-3 min, runs 2 layouts x 3 sensing modes
```

## What is real and what is simulated

| Layer | Status |
| --- | --- |
| BG–TR border line | Real (Natural Earth 10 m, public domain) |
| T1 change (new forest track, Day −10) | **Placeholder geometry**. Replace `t1_changes` in the scenario with Sentinel-1/2 change polygons from CDSE |
| T2 posts, readings, localisation | Simulated |
| T3 tasking and result | Simulated; the "T3 view" is Esri basemap imagery, not a capture |

## Model (all in `sim/scenario_strandzha.json`)

- Path loss: `PL(d) = 36.4 + 10·2.7·log10(d/1 m)` dB at E1/L1, shadowing σ = 3 dB. Exponent and jammer EIRP (1 W) are assumptions.
- C/N0 under jamming: `1/(1/CN0 + J/(C·Q·Rc))`, Q = 1.5, Rc = 1.023 Mcps, C = −128 dBm. Lock lost below 28 dB-Hz → OSNMA `NO_DATA`.
- jamInd: linear map of interference power, −110 dBm → 0, −80 dBm → 255.
- Spoofing: post is captured when spoofer power > C + 3 dB → OSNMA `FAIL`, position drift grows.
- Localisation: RSSI least-squares grid search with unknown EIRP, non-detecting posts as constraints, 2σ ellipse. Rough.
- Fusion: `score = strength × agreement × (0.3 + 0.7 × prior)`; WATCH ≥ 0.2, CUE ≥ 0.5; 15 min half-life. CUE creates one T3 tasking; the result (CONFIRMED) adds +0.1 to the cell prior.
- T3 time-to-eyes is computed from the assumed UAV base, launch time and cruise speed (about 18 min here).

## Post layouts

The simulator runs the scenario twice: `single` (one line ~1.5 km from the border, ~5 km spacing, 16 posts) and `dual` (plus a rear line 5 km in, shifted half a step into a zigzag, 32 posts). Switch with the "Posts" selector in the footer or `?layout=dual`. `data/layouts.json` holds the comparison (median localisation error and uncertainty area). In this seed the main event goes from ~2.0 km / 51 km² to ~1.4 km / 18 km². Simulated, same propagation model in simulator and localiser, so both numbers are optimistic.

## Direction finding (DF)

Footer selector "Power only / + Servo DF antenna / + 8-patch DF ring", or `?mode=servo|ring`. Each detecting post adds a bearing to the strongest interferer; the localiser fuses bearings with the power readings (normalised least squares). Assumed, not sourced: 1σ bearing error = hypot(system error, beamwidth / (2·√SNR)).

- **servo**: ~30° directional antenna on a servo, 360° sweep in ~4 s, bearing = peak power. System error 3°. Moving parts.
- **ring**: 8 fixed patches (~70° beams), electronically switched, amplitude comparison. System error 5°. No moving parts, near-instant.

Power readings use the same random stream in every mode, so differences come from DF alone. `data/layouts.json` has all six layout × mode results.

## T3 (simulated)

At CUE the tasking card picks the asset: at night or for a moving target a UAV, in daylight with no urgency a VHR satellite. The UAV flies from an assumed base (Malko Tarnovo, 5 min launch, 90 km/h cruise, all assumptions) with a countdown, orbits on arrival with a ~300 m camera footprint, and turns green on CONFIRMED. "Show satellite option" plays a satellite pass and drops a high-res tile over the Sentinel-2 10 m view. "Open T3 view" is a before/after slider: Sentinel-2 cloudless 2021 (EOX, real Copernicus mosaic) vs Esri World Imagery. The high-res imagery and the card thumbnail are example stand-ins, not captures of this event.

## Tracking, path prediction and intercept (simulated)

- A constant-velocity Kalman filter tracks the localisation fixes (measurement noise from each fix's ellipse, assumed acceleration noise 0.15 km/min²).
- Prediction follows the T1-detected track when the target is within 1.5 km of it and moving along it, otherwise straight-line. The 2σ corridor widens with time; marks at +5/+10/+15 min.
- The UAV flies to the earliest predicted point it can reach in time and retargets on every fix. It confirms when within an assumed ~1 km night EO/IR detection radius of the (simulated) vehicle.
- A comparison UAV is sent to the fixed CUE point. In this seed it never finds the vehicle (closest ~5 km), while the predictive UAV acquires it at ~22:17-22:20 with any DF option or two post lines. With one line and power only, prediction is too inaccurate and the UAV misses (closest ~1.4 km).
- Default sensing mode is now the 8-patch DF ring. Caveat: the prediction uses the T1 track the vehicle actually drives on, which is the scenario's premise.

## Scenario beats

1. Day −10: T1 change, new track 4.5 km north of the border east of Malko Tarnovo → corridor cells get prior 0.85.
2. Day 0 21:40: vehicle departs from the Turkish side along that track; drone link 21:41, jammer on 21:47, spoofer 21:57–22:01.
3. Posts P12/P13 light up, localisation tightens, corridor cells hit CUE at 21:56 → T3 tasking → CONFIRMED 22:14.
4. 22:50: single-post false positive at P05 → no escalation.
5. 23:00: same jammer type on a car in the west (low-prior area) → WATCH only. That is why T1 matters.
