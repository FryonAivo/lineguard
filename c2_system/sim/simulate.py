#!/usr/bin/env python3
"""Lineguard T2 simulator + fusion, Strandzha scenario.

Deterministic: same scenario file + seed -> same output.
Pure Python 3, no dependencies.

Writes into ../data/:
  border.geojson   real border line (Natural Earth 10 m)
  posts.geojson    simulated T2 posts
  grid.geojson     ~1 km fusion cells with T1 prior
  t1.geojson       T1 change detections (placeholder until the CDSE export lands)
  timeline.json    frames (post readings, actors, localisation, cell states) + contract events

Usage: python3 sim/simulate.py [scenario.json]
"""
import json
import math
import os
import random
import sys
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "data")

KM_PER_DEG_LAT = 111.32


def km_per_deg_lon(lat):
    return KM_PER_DEG_LAT * math.cos(math.radians(lat))


def dist_km(a, b):
    lat = (a[1] + b[1]) / 2
    dx = (a[0] - b[0]) * km_per_deg_lon(lat)
    dy = (a[1] - b[1]) * KM_PER_DEG_LAT
    return math.hypot(dx, dy)


def offset(p, dx_km, dy_km):
    return [p[0] + dx_km / km_per_deg_lon(p[1]), p[1] + dy_km / KM_PER_DEG_LAT]


# ---------------------------------------------------------------- border ----
def load_border():
    with open(os.path.join(HERE, "border_ne10m.geojson")) as f:
        fc = json.load(f)
    return fc, fc["features"][0]["geometry"]["coordinates"]


def border_lat(lines, lon):
    """Northernmost border latitude at a given longitude (the BG side is north)."""
    best = None
    for line in lines:
        for (x1, y1), (x2, y2) in zip(line, line[1:]):
            if min(x1, x2) <= lon <= max(x1, x2) and x1 != x2:
                y = y1 + (y2 - y1) * (lon - x1) / (x2 - x1)
                best = y if best is None else max(best, y)
    return best


def point_seg_dist_km(p, a, b):
    lat = p[1]
    kx, ky = km_per_deg_lon(lat), KM_PER_DEG_LAT
    px, py = (p[0] - a[0]) * kx, (p[1] - a[1]) * ky
    bx, by = (b[0] - a[0]) * kx, (b[1] - a[1]) * ky
    L2 = bx * bx + by * by
    t = 0 if L2 == 0 else max(0, min(1, (px * bx + py * by) / L2))
    return math.hypot(px - t * bx, py - t * by)


def dist_to_line_km(p, line):
    return min(point_seg_dist_km(p, a, b) for a, b in zip(line, line[1:]))


# ------------------------------------------------------------------ time ----
class Clock:
    def __init__(self, sc):
        self.day0 = sc["day0"]
        self.tz = sc["utc_offset"]

    def at(self, hhmm, day_offset=0):
        d = datetime.fromisoformat(f"{self.day0}T{hhmm}:00") + timedelta(days=day_offset)
        return d

    def iso(self, dt):
        return dt.strftime("%Y-%m-%dT%H:%M:%S") + self.tz


# ----------------------------------------------------------------- actors ---
def route_position(route, speed_kmh, t_since_depart_s):
    """Position along a polyline at constant speed; clamps to ends."""
    if t_since_depart_s < 0:
        return route[0], False
    d = speed_kmh * t_since_depart_s / 3600.0
    for a, b in zip(route, route[1:]):
        seg = dist_km(a, b)
        if d <= seg:
            f = d / seg
            return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f], True
        d -= seg
    return route[-1], False


def active(window, now, clock):
    if not window:
        return False
    return clock.at(window["on"]) <= now < clock.at(window["off"])


# ------------------------------------------------------------ propagation ---
def rx_dbm(eirp, d_km, pp):
    d_m = max(d_km * 1000.0, 10.0)
    return eirp - (pp["pl0_db"] + 10 * pp["n"] * math.log10(d_m))


def dbm_to_mw(x):
    return 10 ** (x / 10.0)


def mw_to_dbm(x):
    return 10 * math.log10(x) if x > 0 else -200.0


def cn0_eff(j_dbm, pp):
    """Effective C/N0 under broadband interference (classic J/S formula)."""
    cn0 = pp["cn0_nominal_dbhz"]
    if j_dbm < -150:
        return cn0
    js = j_dbm - pp["gnss_signal_dbm"]
    term = 10 ** (-cn0 / 10) + 10 ** (js / 10) / (pp["q_factor"] * pp["chip_rate"])
    return -10 * math.log10(term)


def jam_ind(j_dbm, pp):
    lo, hi = pp["jam_floor_dbm"], pp["jam_sat_dbm"]
    return int(max(0, min(255, round((j_dbm - lo) / (hi - lo) * 255))))


# ----------------------------------------------------------- localisation ---
def bearing_deg(frm, to):
    """Compass bearing (0 = north, clockwise) from point frm to point to."""
    dx = (to[0] - frm[0]) * km_per_deg_lon((frm[1] + to[1]) / 2)
    dy = (to[1] - frm[1]) * KM_PER_DEG_LAT
    return math.degrees(math.atan2(dx, dy)) % 360


def ang_diff(a, b):
    return (a - b + 180) % 360 - 180


def localise(detections, pp, center_guess, silent=(), bearings=None):
    """RSSI least-squares grid search with unknown EIRP.

    detections: list of (post_lonlat, j_dbm). Returns ellipse dict or None.
    bearings: optional list of (bearing_deg, sigma_deg) per detection (direction finding);
    each adds a ((measured - predicted bearing) / sigma)^2 term to the normalised cost.
    For each candidate point the best-fit EIRP is closed-form (mean residual);
    the uncertainty region is the set of candidates with cost <= min + 2*sigma^2*chi2,
    summarised by a 2-sigma covariance ellipse. Rough by design.
    """
    if len(detections) < 2:
        return None
    sigma = pp["shadow_sigma_db"]
    cx, cy = center_guess
    span_km, step_km = 14.0, 0.25
    n = int(span_km / step_km)
    pts = []
    for i in range(-n, n + 1):
        for k in range(-n, n + 1):
            p = offset([cx, cy], i * step_km, k * step_km)
            pl = [pp["pl0_db"] + 10 * pp["n"] * math.log10(max(dist_km(p, q) * 1000, 10)) for q, _ in detections]
            res = [j + l for (_, j), l in zip(detections, pl)]  # implied EIRP per post
            eirp = sum(res) / len(res)
            cost = sum((r - eirp) ** 2 for r in res) / sigma ** 2
            # posts that heard nothing: penalise candidates that predict they should have
            for q in silent:
                pred = eirp - (pp["pl0_db"] + 10 * pp["n"] * math.log10(max(dist_km(p, q) * 1000, 10)))
                if pred > pp["jam_floor_dbm"]:
                    cost += (pred - pp["jam_floor_dbm"]) ** 2 / sigma ** 2
            if bearings:
                for (q, _), (brg, sig) in zip(detections, bearings):
                    cost += (ang_diff(bearing_deg(q, p), brg) / sig) ** 2
            pts.append((cost, p, eirp))
    cmin = min(c for c, _, _ in pts)
    thr = cmin + 2 * 2.3  # normalised cost; same rough threshold as before
    sel = [(p, e) for c, p, e in pts if c <= thr]
    best = min(pts, key=lambda t: t[0])
    mx = sum(p[0] for p, _ in sel) / len(sel)
    my = sum(p[1] for p, _ in sel) / len(sel)
    kx, ky = km_per_deg_lon(my), KM_PER_DEG_LAT
    sxx = sum(((p[0] - mx) * kx) ** 2 for p, _ in sel) / len(sel)
    syy = sum(((p[1] - my) * ky) ** 2 for p, _ in sel) / len(sel)
    sxy = sum(((p[0] - mx) * kx) * ((p[1] - my) * ky) for p, _ in sel) / len(sel)
    tr, det = sxx + syy, sxx * syy - sxy ** 2
    l1 = tr / 2 + math.sqrt(max(tr * tr / 4 - det, 0))
    l2 = tr / 2 - math.sqrt(max(tr * tr / 4 - det, 0))
    ang = math.degrees(0.5 * math.atan2(2 * sxy, sxx - syy))
    a = max(2 * math.sqrt(max(l1, 0)), 0.3)
    b = max(2 * math.sqrt(max(l2, 0)), 0.3)
    return {
        "lon": round(best[1][0], 5), "lat": round(best[1][1], 5),
        "a_km": round(a, 2), "b_km": round(b, 2), "angle_deg": round(ang, 1),
        "n_posts": len(detections), "eirp_est_dbm": round(best[2], 1),
    }


def ellipse_polygon(loc, n=36):
    ring = []
    th = math.radians(loc["angle_deg"])
    for i in range(n + 1):
        t = 2 * math.pi * i / n
        x = loc["a_km"] * math.cos(t)
        y = loc["b_km"] * math.sin(t)
        xr = x * math.cos(th) - y * math.sin(th)
        yr = x * math.sin(th) + y * math.cos(th)
        p = offset([loc["lon"], loc["lat"]], xr, yr)
        ring.append([round(p[0], 5), round(p[1], 5)])
    return ring


def in_ellipse(p, loc):
    kx, ky = km_per_deg_lon(loc["lat"]), KM_PER_DEG_LAT
    x = (p[0] - loc["lon"]) * kx
    y = (p[1] - loc["lat"]) * ky
    th = math.radians(-loc["angle_deg"])
    xr = x * math.cos(th) - y * math.sin(th)
    yr = x * math.sin(th) + y * math.cos(th)
    return (xr / loc["a_km"]) ** 2 + (yr / loc["b_km"]) ** 2 <= 1.0


# ------------------------------------------------------------------- main ---
LAYOUTS = {"single": "1 line", "dual": "2 lines (zigzag)"}
MODES = {"power": "power only", "servo": "+ servo DF antenna", "ring": "+ 8-patch DF ring"}


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "scenario_strandzha.json")
    with open(path) as f:
        sc = json.load(f)
    rows = []
    for layout, ll in LAYOUTS.items():
        for mode, ml in MODES.items():
            rows.append({"layout": layout, "mode": mode, "label": f"{ll}, {ml}", **run(sc, layout, mode)})
    with open(os.path.join(OUT, "layouts.json"), "w") as fh:
        json.dump({"layouts": rows}, fh, indent=1)


def run(sc, layout, mode):
    rng = random.Random(sc["seed"])
    rng_df = random.Random(sc["seed"] + 1)  # separate stream: power readings stay identical across modes
    df = sc["direction_finding"].get(mode)
    clock = Clock(sc)
    pp = sc["propagation"]
    fu = sc["fusion"]
    os.makedirs(OUT, exist_ok=True)

    border_fc, lines = load_border()

    # --- posts
    posts = []
    pc = sc["posts"]
    lon = pc["lon_from"]
    i = 1
    while lon <= pc["lon_to"] + 1e-9:
        bl = border_lat(lines, lon)
        if bl is not None:
            p = offset([lon, bl], 0, pc["offset_north_km"])
            posts.append({"id": f"P{i:02d}", "pos": [round(p[0], 5), round(p[1], 5)]})
            i += 1
        lon += pc["lon_step"]
    rear = pc.get("rear_line")
    if layout == "dual" and rear:
        lon = pc["lon_from"] + (pc["lon_step"] / 2 if rear.get("stagger") else 0)
        i = 1
        while lon <= pc["lon_to"] + 1e-9:
            bl = border_lat(lines, lon)
            if bl is not None:
                p = offset([lon, bl], 0, rear["offset_north_km"])
                posts.append({"id": f"R{i:02d}", "pos": [round(p[0], 5), round(p[1], 5)]})
                i += 1
            lon += pc["lon_step"]
    post_idx = {p["id"]: k for k, p in enumerate(posts)}

    # --- grid with T1 prior
    gc = sc["grid"]
    cells = []
    x = gc["lon_from"]
    ci = 0
    while x < gc["lon_to"]:
        cxm = x + gc["dlon"] / 2
        bl = border_lat(lines, cxm)
        if bl is not None:
            y = bl - gc["dlat"] / 2  # first row straddles the border
            top = bl + gc["depth_km"] / KM_PER_DEG_LAT
            while y < top:
                c = [cxm, y + gc["dlat"] / 2]
                if c[1] >= bl:
                    prior = gc["base_prior"]
                    for ch in sc["t1_changes"]:
                        d = dist_to_line_km(c, ch["line"])
                        if d <= ch["buffer_km"]:
                            prior = max(prior, ch["prior"])
                        elif d <= ch["halo_km"]:
                            prior = max(prior, ch["halo_prior"])
                    cells.append({"id": f"c{ci}", "c": c, "bbox": [x, y, x + gc["dlon"], y + gc["dlat"]], "prior": prior})
                    ci += 1
                y += gc["dlat"]
        x += gc["dlon"]

    # --- T1 layer (placeholder geometry until the real CDSE export is in)
    t1_feats = []
    for ch in sc["t1_changes"]:
        t1_feats.append({
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": ch["line"]},
            "properties": {
                "id": ch["id"], "tier": 1, "type": "change",
                "time": clock.iso(datetime.fromisoformat(ch["date"] + "T10:00:00")),
                "confidence": 0.7, "source": ch["method"],
                "simulated": bool(ch.get("placeholder")),
                "details": {"label": ch["label"], "placeholder": bool(ch.get("placeholder")),
                            "prior_set": ch["prior"],
                            "note": "PLACEHOLDER geometry: replace with Sentinel-1/2 change polygons exported from CDSE"},
            },
        })

    # --- simulate
    t0 = clock.at(sc["start"])
    t_end = clock.at(sc["end"])
    step = timedelta(seconds=sc["step_s"])
    frames, events = [], []
    ev_n = [0]

    def ev(tier, typ, t, conf, src, geom, details, simulated=True):
        ev_n[0] += 1
        events.append({"type": "Feature", "geometry": geom, "properties": {
            "id": f"e{ev_n[0]:04d}", "tier": tier, "type": typ, "time": clock.iso(t),
            "confidence": round(conf, 2), "source": src, "simulated": simulated, "details": details}})

    for f in t1_feats:  # Day -10 event at the head of the feed
        events.append(f)

    fp_map = {}
    for fp in sc.get("false_positives", []):
        for k in range(fp["frames"]):
            fp_map[(fp["post"], clock.at(fp["at"]) + k * step)] = fp["jam_ind"]

    prev_jam = [False] * len(posts)
    prev_spoof = [False] * len(posts)
    prev_rf = [False] * len(posts)
    score = {}      # cell id -> score
    state = {}      # cell id -> NONE/WATCH/CUE/CONFIRMED/CLEARED
    locked = {}     # cell id -> locked state (CUE until T3, CONFIRMED after)
    taskings = []   # pending T3
    tasked_cells = set()
    last_loc_ev = None
    decay = 0.5 ** (sc["step_s"] / 60.0 / fu["half_life_min"])
    drift_acc = [0.0] * len(posts)
    last_jam_ev = [t0 - timedelta(hours=1)] * len(posts)

    t = t0
    while t <= t_end:
        actors_now = []
        jam_src, spoof_src, rf_src = [], [], []
        for a in sc["actors"]:
            pos, moving = route_position(a["route"], a["speed_kmh"], (t - clock.at(a["depart"])).total_seconds())
            visible = t >= clock.at(a["depart"]) - timedelta(minutes=2)
            j_on = active(a.get("jammer"), t, clock)
            s_on = active(a.get("spoofer"), t, clock)
            r_on = active(a.get("rf"), t, clock)
            if visible and (t <= clock.at(a.get("jammer", {}).get("off", sc["end"])) + timedelta(minutes=5)):
                actors_now.append({"id": a["id"], "lon": round(pos[0], 5), "lat": round(pos[1], 5),
                                   "jam": j_on, "spoof": s_on, "rf": r_on})
            if j_on:
                jam_src.append((pos, a["jammer"]["eirp_dbm"]))
            if s_on:
                spoof_src.append((pos, a["spoofer"]))
            if r_on:
                rf_src.append((pos, a["rf"]))

        readings, dets = [], []
        for k, p in enumerate(posts):
            mw = 0.0
            for pos, eirp in jam_src:
                mw += dbm_to_mw(rx_dbm(eirp, dist_km(pos, p["pos"]), pp) + rng.gauss(0, pp["shadow_sigma_db"]))
            j = mw_to_dbm(mw)
            ji = jam_ind(j, pp)
            fp = fp_map.get((p["id"], t))
            if fp is not None:
                ji = max(ji, fp)
            ji = max(0, min(255, ji + int(rng.gauss(0, 2))))
            cn0 = cn0_eff(j, pp) + rng.gauss(0, 0.7)
            if fp is not None:
                cn0 = min(cn0, pp["cn0_nominal_dbhz"] - 6)
            spoofed = False
            for pos, sp in spoof_src:
                if rx_dbm(sp["eirp_dbm"], dist_km(pos, p["pos"]), pp) > pp["gnss_signal_dbm"] + pp["spoof_margin_db"]:
                    spoofed = True
            if spoofed:
                drift_acc[k] += sp["drift_m_per_s"] * sc["step_s"]
            else:
                drift_acc[k] = 0.0
            lost = cn0 < pp["lock_loss_cn0"]
            if spoofed:
                osnma = "FAIL"
            elif lost:
                osnma = "NO_DATA"
            else:
                osnma = "OK"
            drift = None if (lost and not spoofed) else round(drift_acc[k] + abs(rng.gauss(0, 2)), 1)
            rf = any(dist_km(pos, p["pos"]) <= r["range_km"] for pos, r in rf_src)
            brg = sig = None
            if df and jam_src and j > pp["jam_floor_dbm"]:
                src = max(jam_src, key=lambda js: rx_dbm(js[1], dist_km(js[0], p["pos"]), pp))[0]
                # servo: directional antenna swept 360 deg, bearing = angle of peak power.
                # ring: fixed patches, bearing from amplitude comparison of the two strongest sectors.
                # Both: error = hypot(fixed system error, beamwidth / (2*sqrt(SNR))). The ring's wide
                # patch beams and element mismatch make it worse per reading, but it has no moving parts
                # and reads instantly. Target motion during a 4 s servo sweep is ~22 m at 20 km/h: ignored.
                snr = 10 ** ((j - pp["jam_floor_dbm"]) / 10)
                sig = math.hypot(df["system_error_deg"], df["beamwidth_deg"] / (2 * math.sqrt(snr)))
                brg = (bearing_deg(p["pos"], src) + rng_df.gauss(0, sig)) % 360
                brg, sig = round(brg, 1), round(sig, 1)
            readings.append([ji, round(cn0, 1), 2 if spoofed else 1, osnma, drift, 1 if rf else 0, brg, sig])

            jam_now = ji >= 40 or (prev_jam[k] and ji >= 15)
            if jam_now and not prev_jam[k] and (t - last_jam_ev[k]) >= timedelta(minutes=5):
                ev(2, "jamming", t, min(1, ji / 255 + 0.2), f"post {p['id']}",
                   {"type": "Point", "coordinates": p["pos"]},
                   {"post": p["id"], "jamInd": ji, "cn0": round(cn0, 1), "osnma": osnma})
            if jam_now:
                last_jam_ev[k] = t
            if spoofed and not prev_spoof[k]:
                ev(2, "spoofing", t, 0.8, f"post {p['id']}", {"type": "Point", "coordinates": p["pos"]},
                   {"post": p["id"], "spoofDetState": 2, "position_drift_m": drift})
                ev(2, "osnma_fail", t, 0.9, f"post {p['id']}", {"type": "Point", "coordinates": p["pos"]},
                   {"post": p["id"], "osnma": "FAIL", "note": "navigation message failed authentication"})
            if rf and not prev_rf[k]:
                ev(2, "rf_activity", t, 0.5, f"post {p['id']}", {"type": "Point", "coordinates": p["pos"]},
                   {"post": p["id"], "band": "2.4 GHz", "label": "drone control link signature"})
            prev_jam[k], prev_spoof[k], prev_rf[k] = jam_now, spoofed, rf
            if j > pp["jam_floor_dbm"]:
                dets.append((p["pos"], j, ji, brg, sig))

        # localisation
        loc = None
        if len(dets) >= 2:
            top = sorted(dets, key=lambda d: -d[1])
            w = [dbm_to_mw(d[1]) for d in top]
            guess = [sum(d[0][0] * wi for d, wi in zip(top, w)) / sum(w),
                     sum(d[0][1] * wi for d, wi in zip(top, w)) / sum(w)]
            heard = {tuple(d[0]) for d in dets}
            silent = [p["pos"] for p in posts if tuple(p["pos"]) not in heard and dist_km(p["pos"], guess) < 20]
            bearings = [(d[3], d[4]) for d in top] if df else None
            loc = localise([(d[0], d[1]) for d in top], pp, guess, silent, bearings)
            if loc and jam_src:
                truth = min(jam_src, key=lambda js: dist_km(js[0], [loc["lon"], loc["lat"]]))[0]
                loc["err_km"] = round(dist_km(truth, [loc["lon"], loc["lat"]]), 2)
                loc["area_km2"] = round(math.pi * loc["a_km"] * loc["b_km"], 1)

        # fusion
        strong = [d for d in dets if d[2] >= 40]
        strength = max((d[2] for d in strong), default=0) / 255.0
        agree = min(1.0, 0.5 + 0.25 * len(strong)) if strong else 0.0
        for cid in list(score):
            score[cid] *= decay
        if loc and strong:
            for c in cells:
                if in_ellipse(c["c"], loc):
                    s = strength * agree * (0.3 + 0.7 * c["prior"])
                    if s > score.get(c["id"], 0):
                        score[c["id"]] = s
        changed_to_cue = []
        for c in cells:
            cid = c["id"]
            s = score.get(cid, 0)
            if cid in locked:
                st = locked[cid]
            elif s >= fu["cue"]:
                st = "CUE"
                locked[cid] = "CUE"
                changed_to_cue.append(c)
            elif s >= fu["watch"]:
                st = "WATCH"
            else:
                st = "NONE"
            if st != state.get(cid, "NONE") and st == "WATCH":
                pass
            state[cid] = st
            if s < 0.01 and cid in score and cid not in locked:
                del score[cid]

        if loc and (last_loc_ev is None or (t - last_loc_ev) >= timedelta(minutes=2)):
            ev(2, "localisation", t, min(0.9, 0.3 + 0.15 * loc["n_posts"]), "fusion: RSSI least-squares",
               {"type": "Polygon", "coordinates": [ellipse_polygon(loc)]},
               {"n_posts": loc["n_posts"], "a_km": loc["a_km"], "b_km": loc["b_km"],
                "eirp_est_dbm": loc["eirp_est_dbm"], "note": "rough estimate"})
            last_loc_ev = t

        new_cue = [c for c in changed_to_cue if c["id"] not in tasked_cells]
        open_tk = [tk for tk in taskings if not tk.get("done")]
        if new_cue and open_tk:
            for c in new_cue:
                tasked_cells.add(c["id"])
                open_tk[0]["cells"].append(c["id"])
            new_cue = []
        if new_cue and loc:
            for c in new_cue:
                tasked_cells.add(c["id"])
            maxs = max(score[c["id"]] for c in new_cue)
            t3 = sc["t3_assets"]
            ring = ellipse_polygon(loc)
            aoi_c = [loc["lon"], loc["lat"]]
            dr = t3["drone"]
            d_km = dist_km(dr["base"], aoi_c)
            tte = dr["launch_min"] + d_km / dr["cruise_kmh"] * 60
            hour = t.hour
            night = hour >= t3["daylight_end_h"] or hour < t3["daylight_start_h"]
            if night:
                chosen, why = "drone", (f"Night ({t.strftime('%H:%M')}) and moving target: the UAV can be overhead in ~{tte:.0f} min. "
                                        "An optical VHR satellite needs daylight and a scheduled pass, hours away.")
            else:
                chosen, why = "satellite", "Daylight, no urgency: a VHR satellite image confirms the site without flying."
            eta = t + timedelta(minutes=tte)
            card = {"id": f"task-{len(taskings) + 1}", "created": clock.iso(t), "eta": clock.iso(eta),
                    "cells": [c["id"] for c in new_cue],
                    "aoi": ring, "aoi_center": [round(aoi_c[0], 5), round(aoi_c[1], 5)],
                    "chosen": chosen, "choice_reason": why,
                    "drone": {"base": dr["base"], "base_name": dr["base_name"], "launch_min": dr["launch_min"],
                              "cruise_kmh": dr["cruise_kmh"], "distance_km": round(d_km, 1), "note": dr["note"]},
                    "satellite": t3["satellite"],
                    "reason": f"GNSS jamming seen by {len(strong)} posts (max jamInd {int(strength * 255)}) inside a T1 known-corridor cell (prior {max(c['prior'] for c in new_cue):.2f}); score {maxs:.2f} >= CUE {fu['cue']}",
                    "asset": dr["label"] if chosen == "drone" else t3["satellite"]["label"],
                    "time_to_eyes_min": round(tte),
                    "time_to_eyes_note": "from assumed base, launch time and cruise speed (not sourced)"}
            taskings.append({"card": card, "due": eta, "cells": [c["id"] for c in new_cue]})
            ev(3, "tasking", t, round(maxs, 2), "fusion", {"type": "Polygon", "coordinates": [card["aoi"]]}, card)

        for tk in taskings:
            if not tk.get("done") and t >= tk["due"]:
                tk["done"] = True
                for cid in tk["cells"]:
                    locked[cid] = "CONFIRMED"
                    state[cid] = "CONFIRMED"
                for c in cells:
                    if c["id"] in tk["cells"]:
                        c["prior"] = min(1.0, c["prior"] + 0.1)  # feedback into prior
                ev(3, "confirmation", t, 0.9, "T3 UAV (simulated)",
                   {"type": "Polygon", "coordinates": [tk["card"]["aoi"]]},
                   {"task": tk["card"]["id"], "result": "CONFIRMED",
                    "finding": "Vehicle and group on forest track (SIMULATED result)",
                    "prior_feedback": "+0.1 on confirmed cells"})

        frame_cells = {}
        for c in cells:
            st = state.get(c["id"], "NONE")
            s = score.get(c["id"], 0)
            if st != "NONE" or s >= 0.05:
                frame_cells[c["id"]] = [round(s, 2), st]

        frames.append({
            "t": clock.iso(t),
            "actors": actors_now,
            "posts": readings,
            "loc": loc,
            "loc_poly": ellipse_polygon(loc) if loc else None,
            "cells": frame_cells,
        })
        t += step

    # --- write outputs
    # --- comparison stats per actor episode (A1 main, A2 contrast)
    stats = {}
    for a in sc["actors"]:
        on, off = clock.at(a["jammer"]["on"]), clock.at(a["jammer"]["off"])
        ls = [f["loc"] for f in frames if f["loc"] and "err_km" in f["loc"]
              and on <= datetime.fromisoformat(f["t"][:19]) < off]
        errs = sorted(l["err_km"] for l in ls)
        areas = sorted(l["area_km2"] for l in ls)
        med = lambda xs: xs[len(xs) // 2] if xs else None
        stats[a["id"]] = {"fixes": len(ls), "median_err_km": med(errs), "median_area_km2": med(areas)}
    cue = [e for e in events if e["properties"]["type"] == "tasking"]
    stats["first_cue"] = cue[0]["properties"]["time"][11:16] if cue else None
    stats["n_taskings"] = len(cue)
    stats["n_posts"] = len(posts)

    def dump(name, obj):
        with open(os.path.join(OUT, name), "w") as fh:
            json.dump(obj, fh, separators=(",", ":"))

    dump("border.geojson", border_fc)
    dump(f"posts_{layout}.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": p["pos"]},
         "properties": {"id": p["id"], "tier": 2, "type": "post", "simulated": True,
                        "source": "simulated GNSS-security post"}} for p in posts]})
    dump("grid.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[
            [c["bbox"][0], c["bbox"][1]], [c["bbox"][2], c["bbox"][1]], [c["bbox"][2], c["bbox"][3]],
            [c["bbox"][0], c["bbox"][3]], [c["bbox"][0], c["bbox"][1]]]]},
         "properties": {"id": c["id"], "prior": round(c["prior"], 2)}} for c in cells]})
    dump("t1.geojson", {"type": "FeatureCollection", "features": t1_feats})
    events.sort(key=lambda e: e["properties"]["time"])
    dump(f"timeline_{layout}_{mode}.json", {
        "meta": {"scenario": sc["name"], "seed": sc["seed"], "start": clock.iso(t0), "end": clock.iso(t_end),
                 "step_s": sc["step_s"], "propagation": pp, "fusion": fu, "layout": layout, "mode": mode, "direction_finding": df, "stats": stats,
                 "post_fields": ["jamInd", "cn0_dbhz", "spoofDetState", "osnma", "drift_m", "rf", "bearing_deg", "bearing_sigma_deg"],
                 "actors": [{"id": a["id"], "label": a["label"], "route": a["route"]} for a in sc["actors"]]},
        "posts": [{"id": p["id"], "pos": p["pos"]} for p in posts],
        "frames": frames,
        "events": events,
    })
    print(layout, mode, json.dumps(stats))
    return stats


if __name__ == "__main__":
    main()
