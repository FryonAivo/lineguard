# Lineguard C2 mock-up (Strandzha)

Single-page map dashboard that plays back a precomputed, seeded scenario.

```bash
./serve.sh          # from the repo root; serves on 0.0.0.0:8080
```

Open `http://<fedora-ip>:8080` from any machine on the LAN. Re-generate the data after editing the scenario:

```bash
python3 c2_system/sim/simulate.py
```

## What is real and what is simulated

| Layer | Status |
| --- | --- |
| BG–TR border line | Real (Natural Earth 10 m, public domain) |
| T1 change (new forest track, Day −10) | **Placeholder geometry**. Replace `t1_changes` in the scenario with Sentinel-1/2 change polygons from CDSE |
| T2 posts, readings, localisation | Simulated |
| T3 tasking and result | Simulated; the "T3 view" is Esri basemap imagery, not a capture |
| 3D terrain | Real: Copernicus DEM GLO-30, cut into local tiles by `sim/copdem_tiles.py` (tiles are not in git: run it once) |
| Sentinel-1/2 passes panel | Real acquisition times over each field from the CDSE catalogue (`sim/cdse_passes.py`, no login) |
| Galileo sky panel | Real satellite positions and broadcast health for Day 0 from the IGS broadcast ephemeris (`sim/galileo_sky.py`, no login). Per-satellite C/N0 is modelled (36 + 12·sin(el) dB-Hz minus the post's simulated jamming drop, assumed) |
| Land cover around posts | Real: ESA WorldCover 10 m 2021, made from Sentinel-1/2 (`sim/landcover.py`) |
| T1 change detection (Sentinel-2) | Real, all four fields (Podlasie: early summer 2025 to 2026, cloudier scenes): forest loss Aug 2025 to Aug 2026 from Sentinel-2 L2A NDVI difference (`sim/t1_ndvi.py`, public AWS archive, 20 m, must persist in two after-scenes). Not ground-truthed. The scenario's T1 track is still the placeholder. The archive starts in 2017, so the 2014-2017 fence cannot be validated from it |

## Fields of operations

Each field has its own network and scenario (`sim/scenarios/<id>.json`, real line in `sim/lines/<id>.geojson`, output in `data/<id>/`). Pick one in the header or with `?field=<id>`.

| Field | Protected line (real, Natural Earth 10 m) | EU side | UAV base (assumed) |
| --- | --- | --- | --- |
| strandzha | BG–TR border | north | Malko Tarnovo |
| blacksea | Coastline, Nesebar to Varna | west (land) | Nesebar |
| evros | GR–TR border | west | Orestiada |
| podlasie | PL–BY border | west | Sokółka |

Every site uses the same scenario pattern (simulated): T1 placeholder track behind the line, a jammer vehicle (a boat that lands, on the coast) crossing onto that track at night, a single-post false positive, and a contrast jammer in a low-prior area that only reaches Watch.

## Sensor configuration (fixed)

Two lines of posts: one ~1.5 km from the border, a second 5 km in, shifted half a spacing (zigzag), 32 posts. Every post has a directional L1/E1 antenna on a servo that sweeps 360° in ~4 s; the bearing to the strongest interferer is fused with the received-power readings. Bearing error 1σ = hypot(3°, 30° / (2·√SNR)) (assumed).

## Model (all in `sim/scenario_strandzha.json`)

- Path loss: `PL(d) = 36.4 + 10·2.7·log10(d/1 m)` dB at E1/L1, shadowing σ = 3 dB. Exponent and jammer EIRP (1 W) are assumptions.
- C/N0 under jamming: `1/(1/CN0 + J/(C·Q·Rc))`, Q = 1.5, Rc = 1.023 Mcps, C = −128 dBm. Lock lost below 28 dB-Hz → OSNMA `NO_DATA`.
- jamInd: linear map of interference power, −110 dBm → 0, −80 dBm → 255.
- Spoofing: post is captured when spoofer power > C + 3 dB → OSNMA `FAIL`, position drift grows.
- Localisation: RSSI least-squares grid search with unknown EIRP, non-detecting posts as constraints, 2σ ellipse. Rough.
- Fusion: `score = strength × agreement × (0.3 + 0.7 × prior)`; WATCH ≥ 0.2, CUE ≥ 0.5; 15 min half-life. CUE creates one T3 tasking; the result (CONFIRMED) adds +0.1 to the cell prior.
- T3 time-to-eyes is computed from the assumed UAV base, launch time and cruise speed (about 18 min here).

## T3 (simulated)

At CUE the tasking card picks the asset: at night or for a moving target a UAV, in daylight with no urgency a VHR satellite. The UAV flies from an assumed base (Malko Tarnovo, 5 min launch, 90 km/h cruise, all assumptions) with a countdown, orbits on arrival with a ~300 m camera footprint, and turns green on CONFIRMED. "Show satellite option" plays a satellite pass and drops a high-res tile over the Sentinel-2 10 m view. "Open T3 view" is a before/after slider: Sentinel-2 cloudless 2021 (EOX, real Copernicus mosaic) vs Esri World Imagery. The high-res imagery and the card thumbnail are example stand-ins, not captures of this event.

UAV status in the T3 card: a black-and-white hologram of an assumed quadcopter airframe ("LG-UAV", not a real product) and live stats from the simulator: status, control mode (always AUTO here: autopilot, onboard auto-track, return-to-base; manual takeover possible), battery, speed, altitude, flight time, distances, sensor and navigation. Battery assumes 90 min endurance with linear drain and a 20 % reserve that forces return to base. At 22:45 the incident is handed to a ground patrol (scripted), the UAV is released and flies back to base on autopilot, then lands.

Fleet view (header button "Fleet", or click a base on the map): every drone base in the field with its drones, a hologram of each airframe, status (ready, charging, in flight, returning, maintenance), battery with time to full charge, range, endurance, cruise speed and sensors. The bases, airframes, figures and starting states are a notional fleet defined in `data/fleet.json` (assumptions, not a real inventory). Only the tasked UAV's state comes from the simulator; after landing it charges at the assumed rate.

## Main scenario: RF activity first (simulated)

- The documented pattern on this border is a guided group on foot at night, then a pickup car. The main event: the group crosses on a documented channel with UHF handheld radios (5 W, assumed), walks to the first road at least 1 km inside, waits there and exchanges radio traffic with the pickup van's driver (bursts every 30 s for the last 10 min), plus a phone call at the end. The van picks them up and drives back inland. The UAV follows the group, then the van.
- Posts carry an SDR RF-activity indicator next to the GNSS indicators: the strongest burst per step and its band. Ground-level handhelds in forest: log-distance n = 3.5, 10 dB body/foliage loss, -117 dBm floor, 4 dB shadowing (all assumed), so a 5 W radio is heard ~2.4 km away and a phone ~0.65 km. One or two posts hear it; the RF fix is a wide circle (power-weighted centre).
- Fusion for RF: strength = persistence (bursts near the fix in the last 10 min), agreement = 1 for coordination (a two-way exchange, two kinds of emitter, or one band keyed from two places too far apart for one emitter), else 0.45. With the T1 prior, coordinated activity in a known corridor reaches CUE; the same activity in a low-prior area (A2, contrast) stays on WATCH.
- Escalation (extrapolation, not documented on this border): the GNSS jammer events are kept (A3 shadowing patrol F1).
- ROADMAP features shown as simulated: steered-array direction finding on up to 4 posts nearest the T1 corridor (RF bearing ~5 deg, crossed bearings give a ~0.35 km fix); drone control/video link detection by the same receivers (A4, 23:35); a learning-loop label event for every T3 result (rule-based today; labels for a future model; no accuracy figures).

## Tracking, path prediction and intercept (simulated)

- A constant-velocity Kalman filter tracks the localisation fixes (measurement noise from each fix's ellipse, assumed acceleration noise 0.15 km/min²). A fix more than 3 km (and 4σ) from the track starts a new track: it is another incident.
- One road network per field (`sim/roadnet.py`): OSM ways, the documented illegal crossing channels (simulated incident history) and the real Sentinel-2 detected tracks, joined by short unmapped "links" (channel nodes within 300 m of a road, channel ends within 1 km, dead ends within 400 m). The Black Sea's channels are cut at the coastline (Natural Earth 10 m).
- True routes (`sim/route_actors.py`) use only that network. The smuggler drives the documented channel through the T1 change from outside the border inwards, leaves it at the first official road at least 2 km inside unless that makes the trip more than 25 % longer, then takes forest tracks and minor roads. Contrast cars keep to proper roads. A boat keeps its drawn sea legs and lands at the channel's coastal end. Smuggler speeds are scaled so the trip keeps the scripted timing.
- The drawn vehicle is a point on the same network: each step it moves along the ways, at most 100 km/h, to the reachable point nearest the filter's estimate (or the UAV's fix once locked). The way it drove is stored per step and the map animates along it, so it never crosses forest. The predicted path follows the ways ahead (straightest way at each junction).
- Prediction follows the T1-detected track when the target is within 1.5 km of it and moving along it, otherwise straight-line. The 2σ corridor widens with time; marks at +5/+10/+15 min.
- The UAV flies to the earliest predicted point it can reach in time and retargets on every fix. It confirms when within an assumed ~1 km night EO/IR detection radius of the (simulated) vehicle.
- A comparison UAV is sent to the fixed CUE point. In this seed it never finds the vehicle (closest ~5 km), while the predictive UAV acquires it at ~22:17-22:20 with any DF option or two post lines. With one line and power only, prediction is too inaccurate and the UAV misses (closest ~1.4 km).
- Default sensing mode is now the 8-patch DF ring. Caveat: the prediction uses the T1 track the vehicle actually drives on, which is the scenario's premise.

## Blue force tracking (simulated)

Friendly patrols (F1 Border Police, F2 Frontex) send signed, encrypted position reports with Galileo OSNMA-authenticated positions and the state of their own emitters. The fusion ignores only a friendly's own declared emitter: at 22:40 F1 switches on its counter-UAS jammer, the posts hear it, the fix matches F1 and that one alert is suppressed. Nothing else near a friendly is ignored: at 23:24 a vehicle with a jammer shadows F1 ~300 m behind; F1 declares no emitter and its own GNSS gets jammed, so the jammer is flagged as hostile next to F1 and the crew is alerted. F2 stops reporting at 23:03 and is flagged silent after 3 min. This avoids a beacon that blinds sensors around patrols, which a smuggler could exploit by driving behind one.

## Scenario beats

1. Day −10: T1 change, new track 4.5 km north of the border east of Malko Tarnovo → corridor cells get prior 0.85.
2. Day 0 21:40: vehicle departs from the Turkish side along that track; drone link 21:41, jammer on 21:47, spoofer 21:57–22:01.
3. Posts P12/P13 light up, localisation tightens, corridor cells hit CUE at 21:56 → T3 tasking → CONFIRMED 22:14.
4. 22:50: single-post false positive at P05 → no escalation.
5. 23:00: same jammer type on a car in the west (low-prior area) → WATCH only. That is why T1 matters.
