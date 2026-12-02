# Lineguard C2 mock-up

**Concept in one paragraph.** Lineguard is a cheap ground layer and a fusion/cueing layer that sits on top of the systems already on the border. Copernicus (real Sentinel-2 change detection) marks which corridors matter. Lineguard's posts listen: at night the radio bands in the forest are near silent, so a guide's handheld radio and the pickup driver's phone are what give a crossing away (RF-first); GNSS jamming is kept as the escalation case. On the coast, Lineguard fuses the existing Blue Border radar / AIS / camera feeds (MOCK connector) with its own posts. Fusion raises a cell to CUE, a person approves the UAV launch, the UAV re-aims at every new tower fix and confirms, and a ground patrol intercepts. Only the Copernicus and Galileo data are real; the rest is simulated and labelled so.

Single-page map dashboard that plays back precomputed, seeded scenarios in four fields of operations. Tiers: T1 space-based change detection (Copernicus, real), T2 ground posts (radio activity and GNSS integrity, simulated), T3 tasking of a UAV or a VHR satellite with a confirmation loop (simulated). The main story is RF-first: a guided group crosses on foot with handheld radios and is collected by a pickup van; the posts hear the radio exchange at the pickup, the T1 corridor prior lifts it to CUE, a UAV confirms.

```bash
./serve.sh          # from the repo root; serves on 0.0.0.0:8080
```

Open `http://<fedora-ip>:8080` from any machine on the LAN. Re-generate the data after editing the scenario:

```bash
python3 c2_system/sim/route_actors.py   # routes on the shared road network, rebuilds the main event
python3 c2_system/sim/simulate.py       # all four fields, ~4 min
```

Then set the new A1 route as `hist-day0` in `data/<field>/known_paths.geojson` (tonight's route in the history layer).

## What is real and what is simulated

| Layer | Status |
| --- | --- |
| BG–TR border line | Real (Natural Earth 10 m, public domain) |
| T1 scenario prior (the `t1_changes` track that sets the corridor prior; map: "Scenario prior (synthetic)", hatched) | **Synthetic**: the stretch of the documented channel the main event uses (the channels themselves are simulated incident history) |
| T2 posts, readings (RF activity, jamInd, C/N0, OSNMA, drift), localisation | Simulated |
| Road network for routes and the drawn vehicle | Real OSM ways (ODbL) plus the simulated channels and the real S2 tracks |
| T3 tasking, UAV, fleet, confirmation | Simulated; UAV, fleet and payload figures are assumptions |
| Steered-array DF, drone-link detection, learning loop | ROADMAP features, simulated and labelled ROADMAP on screen |
| T3 tasking and result | Simulated; the "T3 view" is Esri basemap imagery, not a capture |
| 3D terrain | Real: Copernicus DEM GLO-30, cut into local tiles by `sim/copdem_tiles.py` (tiles are not in git: run it once) |
| Sentinel-1/2 passes panel | Real acquisition times over each field from the CDSE catalogue (`sim/cdse_passes.py`, no login) |
| Galileo sky panel | Real satellite positions and broadcast health for Day 0 from the IGS broadcast ephemeris (`sim/galileo_sky.py`, no login). Per-satellite C/N0 is modelled (36 + 12·sin(el) dB-Hz minus the post's simulated jamming drop, assumed) |
| Land cover around posts | Real: ESA WorldCover 10 m 2021, made from Sentinel-1/2 (`sim/landcover.py`) |
| T1 change detection (map: "Real Sentinel-2 change") | Real, all four fields (Podlasie: early summer 2025 to 2026, cloudier scenes): forest loss Aug 2025 to Aug 2026 from Sentinel-2 L2A NDVI difference (`sim/t1_ndvi.py`, public AWS archive, 20 m, must persist in two after-scenes). Not ground-truthed. The scenario prior track is synthetic (row above). The archive starts in 2017, so the 2014-2017 fence cannot be validated from it |

## Fields of operations

Each field has its own network and scenario (`sim/scenarios/<id>.json`, real line in `sim/lines/<id>.geojson`, output in `data/<id>/`). Pick one in the header or with `?field=<id>`.

| Field | Protected line (real, Natural Earth 10 m) | EU side | UAV base (assumed) |
| --- | --- | --- | --- |
| strandzha | BG–TR border | north | Malko Tarnovo |
| blacksea | Coastline, Nesebar to Varna | west (land) | Nesebar |
| evros | GR–TR border | west | Orestiada |
| podlasie | PL–BY border | west | Sokółka |
| strandzha-map | BG–TR border (same as strandzha) | north | none: border map only, no scenario |

| Field | Posts | First CUE | CONFIRMED | Depth |
| --- | --- | --- | --- | --- |
| strandzha | 52 | 22:32 | 22:48 | deep (the land RF add-on story) |
| blacksea | 22 (Lineguard RF add-on) + 12 Blue Border (MOCK) | 21:40 | 21:56 | sea: the Blue Border integration proof |
| evros | 34 | 21:50 | 22:03 | config preset |
| podlasie | 57 | 22:08 | 22:31 | config preset |

`strandzha-map` is the Strandzha network with no scenario: real border, AOI, roads and settlements, the 52 posts reporting idle readings (simulated), no actors, no T1 prior or change polygons, no detections, cues or tasking. Built from `data/strandzha/` by `python3 c2_system/sim/map_only.py`.

Every site uses the same scenario pattern (simulated): a group crosses on a documented channel with radios (on the coast: a boat lands first), a pickup van, a single-post jamming false positive, the same RF activity in a low-prior area that only reaches Watch (contrast), a jammer shadowing a patrol (escalation, extrapolation), and a drone-link detection (roadmap).

## Sensor configuration (fixed)

Two lines of posts: one ~1.5 km from the border, a second 5 km in, shifted half a spacing (zigzag), 22–57 posts depending on the field. Every post has an SDR radio-activity receiver (see the main scenario below) next to its GNSS receiver. Every post has a directional L1/E1 antenna on a servo that sweeps 360° in ~4 s; the bearing to the strongest interferer is fused with the received-power readings. Bearing error 1σ = hypot(3°, 30° / (2·√SNR)) (assumed).

## GNSS model (escalation case; parameters in `sim/scenarios/<field>.json`)

- Path loss: `PL(d) = 36.4 + 10·2.7·log10(d/1 m)` dB at E1/L1, shadowing σ = 3 dB. Exponent and jammer EIRP (1 W) are assumptions.
- C/N0 under jamming: `1/(1/CN0 + J/(C·Q·Rc))`, Q = 1.5, Rc = 1.023 Mcps, C = −128 dBm. Lock lost below 28 dB-Hz → OSNMA `NO_DATA`.
- jamInd: linear map of interference power, −110 dBm → 0, −80 dBm → 255.
- Spoofing: post is captured when spoofer power > C + 3 dB → OSNMA `FAIL`, position drift grows.
- Localisation: RSSI least-squares grid search with unknown EIRP, non-detecting posts as constraints, 2σ ellipse. Rough.
- Fusion: `score = strength × agreement × (0.3 + 0.7 × prior)` (for RF: strength = persistence, agreement = coordination, see below); WATCH ≥ 0.2, CUE ≥ 0.5; 15 min half-life. CUE creates one T3 tasking; the result (CONFIRMED) adds +0.1 to the cell prior.
- T3 time-to-eyes is computed from the assumed UAV base, launch time and cruise speed (about 18 min here).

## T3 (simulated)

At CUE the tasking card picks the asset: at night or for a moving target a UAV, in daylight with no urgency a VHR satellite. The UAV flies from an assumed base (Malko Tarnovo, 5 min launch, 90 km/h cruise, all assumptions) with a countdown, orbits on arrival with a ~300 m camera footprint, and turns green on CONFIRMED. "Show satellite option" plays a satellite pass and drops a high-res tile over the Sentinel-2 10 m view. "Open T3 view" is a before/after slider: Sentinel-2 cloudless 2021 (EOX, real Copernicus mosaic) vs Esri World Imagery. The high-res imagery and the card thumbnail are example stand-ins, not captures of this event.

UAV status in the T3 card: a black-and-white hologram of an assumed quadcopter airframe ("LG-UAV", not a real product) and live stats from the simulator: status, control mode (always AUTO here: autopilot, onboard auto-track, return-to-base; manual takeover possible), battery, speed, altitude, flight time, distances, sensor and navigation. Battery assumes 90 min endurance with linear drain and a 20 % reserve that forces return to base. 30 min after the pickup the incident is handed to a ground patrol (scripted), the UAV is released and flies back to base on autopilot, then lands.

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

Friendly units (F1 Army anti-drone team, F2 Frontex) send signed, encrypted position reports with Galileo OSNMA-authenticated positions and the state of their own emitters. The fusion ignores only a friendly's own declared emitter: at 23:21, after the main event is resolved, F1 switches on its counter-UAS jammer, the posts hear it, the fix matches F1 and that one alert is suppressed. Nothing else near a friendly is ignored: at 23:26 a vehicle with a jammer shadows F1 ~300 m behind; F1 declares no emitter and its own GNSS gets jammed, so the jammer is flagged as hostile next to F1 and the crew is alerted. F2 stops reporting at 23:03 and is flagged silent after 3 min. This avoids a beacon that blinds sensors around patrols, which a smuggler could exploit by driving behind one.

## Scenario beats (Strandzha, simulated)

1. Day −10: T1 change: the documented channel's stretch behind the border gets corridor prior 0.85.
2. 21:40: the guided group crosses on foot with UHF radios; posts P22/R22 hear faint bursts → WATCH.
3. ~22:22: the group waits at the first road; radio exchange with the pickup van's driver (bursts every 30 s), phones at the end → coordination + prior → CUE 22:32 → UAV tasked.
4. 22:47: the UAV has the target in thermal, operator CONFIRMED 22:48 (learning-loop label logged); a Border Police ground patrol is dispatched and follows the UAV's position. It is on scene at 23:18 and the target is stopped and RESOLVED at 23:20. No jammer is involved: the chase is radio only, so the posts keep Galileo throughout.
5. 22:15 (before the CUE): single-post jamming false positive at P05 → no escalation.
6. 23:00: the same radio and phone activity on a road in a low-prior area → WATCH only. That is why T1 matters.
7. 23:21: the Army anti-drone team F1 switches on its declared counter-UAS jammer → matched to F1, suppressed. 23:26: a vehicle with a GNSS jammer shadows F1 → flagged hostile (escalation, an extrapolation).
8. 23:35: a small drone's control link heard by the posts (roadmap, simulated).
9. 23:50: a harmless truck with a strong in-cab GPS blocker (33 dBm, assumed) drives a public road → settlement / road filters keep it below Watch, still logged.

## Black Sea: the Blue Border integration proof (simulated)

The sea field shows Lineguard as a fusion layer on top of the existing system, **Blue Border** (from the team's open-source research, not independently verified: 12 fixed posts, 2 mobile ground units, 12 boats, radar to 24 nm for large vessels and 12 nm for small craft, FLIR thermal, AIS, ops centres Sozopol / Galata / Burgas / Sofia, EUROSUR feed). Post positions on the map are notional. The chain: a low-freeboard rubber boat at 6 kt (the team's research) is a Blue Border radar track (small craft, AIS dark) from 21:30 → EO/IR cue at BB07 Obzor 21:36 (assumed 10 km camera range) → AIS gap 21:40 → Lineguard fusion (radar + camera + AIS gap, inside the T1 corridor) = CUE 21:40 → primary responder: Border Police land patrol (Nesebar, MOCK) or cutter Sozopol 1, UAV for verification → UAV has the boat 21:56, confirmed 21:57 → beach landing near Emona 21:57, where the Lineguard RF add-on posts hear the group's radios → on foot → pickup van → the land patrol, tasked at the CUE, is on scene at 22:06 while the group is still on foot. The map's dotted cyan "tracked by" line shows which sensor holds the target at each moment (radar post, then UAV or RF posts). Lineguard's own posts are labelled "RF add-on". The connector panel lists the Blue Border feeds (radar, AIS, EO/IR, boat AVL, ops-centre link / EUROSUR) as a demo connector, not a live integration. Responder bases, speeds and the EO/IR range are assumptions.

## Interception (simulated)

After CONFIRMED the response is dispatched: on the sea field the fastest Blue Border / Border Police responder (land patrol Nesebar, MOCK), on land a Border Police ground patrol from the UAV's base town (assumed, 60 km/h). It drives the shared road network to the drawn target, re-planning every 2 min; "on scene" within 300 m, "handover" 2 min later, which releases the UAV. The T3 card shows the ETA, then the time to interdiction from the CUE. Times per field (dispatched → on scene): Strandzha 22:48 → 23:18, Black Sea 21:40 → 22:06, Evros 22:03 → 22:30, Podlasie 22:31 → 22:58.

## Mock connectors

Everything Blue Border in the demo is a **MOCK**, labelled so on screen: `data/blacksea/blueborder.json` (12 posts at approximate town positions Kaliakra … Rezovo, 12 boats at Sozopol / Burgas / Varna, ops centres Sozopol / Galata / Burgas, the radar track). There is no radar or AIS parser, no radar propagation model and no live connection; the radar / AIS / EO/IR events are produced by the simulator from the scenario. The "Connected systems" panel lists the feeds and formats an integration would use (radar track ASTERIX/NMEA, AIS NMEA 0183/2000, EO/IR ONVIF/RTSP, boat AVL NMEA, ops centres, EUROSUR export), all MOCK; the Lineguard RF add-on is SIMULATED. Land fields show "No connector mapped".

## Demo script (90 seconds)

1. Open `http://<host>:8080/?field=strandzha` (or `?field=blacksea` for the Blue Border story). The demo opens 6 min before the first CUE and plays.
2. Set the speed (bottom right) to 30× and pause with ▶/❚❚ (or space) wherever you want to talk:
   - at **CUE** (Strandzha 22:32: the radio exchange at the pickup inside a known corridor; Black Sea 21:40: Blue Border radar + camera + AIS gap fused, patrol tasked, UAV to verify): the tasking card and the "DF" posts' crossed bearings.
   - at **CONFIRMED** (Strandzha 23:03, Black Sea 21:57): the UAV's thermal view finds the target; the feed logs a learning label.
3. Press **Contrast event**: the same radio and phone activity in a low-prior area stays on WATCH. That is why T1 matters.
4. **↺** (next to play) restarts the demo from its start for the next audience.

## Operator control, safety and legal guard rails (simulated)

- **Human in the loop:** the T3 card shows the launch as approved by the operator, an **Abort / Recall UAV** button (the UAV turns, flies straight back to its base and lands) and **Confirm / Not a person / Unsure** verdicts.
- **Geofence:** on land borders an amber line 1 km inside the border; the UAV slides along it or holds there and never follows a target across.
- **Jamming is military:** the friendly unit with a counter-UAS jammer is an **Army anti-drone team**, not a Border Police patrol.
- **Neutral wording:** the invented corridor layer is **Illustrative routes (invented)**; Galileo OSNMA failing is "a warning sign, not proof"; the signal-model assumptions are printed in the legend; thermal detection is ~1 km for vehicles and ~0.4 km for a person (assumed).
- **UAV pursuit:** every 30 s the UAV re-aims at the latest fused fix from the towers (the drawn target and its predicted road path), ignores tracks from other incidents, and without a new fix flies to the last fix and flies an expanding circle search around it, inside the geofence; a later fix of the same kind (radio or jamming) is taken as the target's new location. Launch takes 2 min (assumed).
- **Live and unscripted:** alerts and pop-ups follow the live edge, also while you watch a replay. Fast playback at the live edge carries the live edge with it. As the live edge moves on, single posts now and then report a radio burst or a GNSS-interference spike that is not in the recorded scenario (random each run); they appear in the feed and as low alerts marked "unscripted" and never escalate on their own.
- **Demo controls:** ▶/❚❚ and ↺ (restart) next to the timeline; **Jump to CUE** (3 min before the CUE, 30×), Main event, Contrast event. Focus mode (FOC) is on by default.

## Known limitations

- No real sensor integration yet: T2 posts, the threat actors, the UAV, the fleet and the channels are simulated; connectors are not live.
- RF ranges, emitter powers, UAV and fleet figures are assumptions that need field measurement.
- RF fixes from plain posts are rough (often more than 1 km); precision comes from the (roadmap) steered arrays and the UAV.
- Not yet sourced (from research notes, phrased as assumptions on screen): radio/phone use at the pickup; GNSS interference reports around the Black Sea.
