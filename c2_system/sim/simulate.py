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
import glob
import heapq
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
def load_border(site):
    with open(os.path.join(HERE, site["line_file"])) as f:
        fc = json.load(f)
    return fc, fc["features"][0]["geometry"]["coordinates"]


class Edge:
    """The protected line (border or coast) seen from the EU side.

    axis "lon": the line runs roughly east-west, parameter = longitude, the inward side is north or south.
    axis "lat": the line runs roughly north-south, parameter = latitude, the inward side is west or east.
    at(t) returns the line coordinate furthest to the inward side at parameter t (posts are always inward of every crossing).
    """
    def __init__(self, lines, site):
        self.lines = lines
        self.pi = 0 if site["axis"] == "lon" else 1
        self.oi = 1 - self.pi
        self.s = 1 if site["inward"] in ("north", "east") else -1

    def at(self, t):
        best = None
        for line in self.lines:
            for a, b in zip(line, line[1:]):
                if min(a[self.pi], b[self.pi]) <= t <= max(a[self.pi], b[self.pi]) and a[self.pi] != b[self.pi]:
                    o = a[self.oi] + (b[self.oi] - a[self.oi]) * (t - a[self.pi]) / (b[self.pi] - a[self.pi])
                    best = o if best is None else (max(best, o) if self.s > 0 else min(best, o))
        return best

    def pt(self, t, o):
        return [t, o] if self.pi == 0 else [o, t]

    def inward(self, p, km):
        return offset(p, 0, self.s * km) if self.pi == 0 else offset(p, self.s * km, 0)

    def other_step(self, lat, km=1.0):
        """Degrees of the 'other' coordinate for km."""
        return km / KM_PER_DEG_LAT if self.oi == 1 else km / km_per_deg_lon(lat)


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
                    if brg is not None:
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


# ---------------------------------------------------------------- tracking ---
LON0, LAT0 = 27.7, 42.0  # local km frame origin, reset per site in run()


def to_xy(p):
    return [(p[0] - LON0) * km_per_deg_lon(LAT0), (p[1] - LAT0) * KM_PER_DEG_LAT]


def to_ll(xy):
    return [round(LON0 + xy[0] / km_per_deg_lon(LAT0), 5), round(LAT0 + xy[1] / KM_PER_DEG_LAT, 5)]


def mat_mul(A, B):
    return [[sum(A[i][k] * B[k][j] for k in range(len(B))) for j in range(len(B[0]))] for i in range(len(A))]


def mat_T(A):
    return [list(r) for r in zip(*A)]


def mat_add(A, B, sgn=1):
    return [[a + sgn * b for a, b in zip(ra, rb)] for ra, rb in zip(A, B)]


class Tracker:
    """Constant-velocity Kalman filter on localisation fixes (km, minutes).

    State [x, y, vx, vy]. Measurement noise from the fix's uncertainty ellipse
    (a, b are ~2 sigma, so sigma ~ sqrt(a*b)/2). Process noise: assumed
    acceleration sigma of 0.15 km/min^2. The track is dropped after 6 min without fixes.
    """
    Q_ACC = 0.15

    def __init__(self):
        self.x = None
        self.last_fix = None
        self.gen = 0

    def step(self, now_min, fix):
        if self.x is not None and now_min - self.last_fix > 6:
            self.x = None
        if self.x is not None:
            dt = now_min - self.t
            F = [[1, 0, dt, 0], [0, 1, 0, dt], [0, 0, 1, 0], [0, 0, 0, 1]]
            q = self.Q_ACC ** 2
            Q = [[q * dt ** 4 / 4, 0, q * dt ** 3 / 2, 0], [0, q * dt ** 4 / 4, 0, q * dt ** 3 / 2],
                 [q * dt ** 3 / 2, 0, q * dt ** 2, 0], [0, q * dt ** 3 / 2, 0, q * dt ** 2]]
            self.x = mat_mul(F, self.x)
            self.P = mat_add(mat_mul(mat_mul(F, self.P), mat_T(F)), Q)
            self.t = now_min
        if fix is None:
            return
        z = to_xy([fix["lon"], fix["lat"]])
        r = max(0.15, math.sqrt(fix["a_km"] * fix["b_km"]) / 2) ** 2
        if self.x is None:
            self.gen += 1
            self.x = [[z[0]], [z[1]], [0.0], [0.0]]
            self.P = [[r, 0, 0, 0], [0, r, 0, 0], [0, 0, 0.25, 0], [0, 0, 0, 0.25]]
            self.t = now_min
            self.last_fix = now_min
            self.n = 1
            return
        H = [[1, 0, 0, 0], [0, 1, 0, 0]]
        S = mat_add(mat_mul(mat_mul(H, self.P), mat_T(H)), [[r, 0], [0, r]])
        det = S[0][0] * S[1][1] - S[0][1] * S[1][0]
        Si = [[S[1][1] / det, -S[0][1] / det], [-S[1][0] / det, S[0][0] / det]]
        K = mat_mul(mat_mul(self.P, mat_T(H)), Si)
        y = [[z[0] - self.x[0][0]], [z[1] - self.x[1][0]]]
        self.x = mat_add(self.x, mat_mul(K, y))
        I = [[1 if i == j else 0 for j in range(4)] for i in range(4)]
        self.P = mat_mul(mat_add(I, mat_mul(K, H), -1), self.P)
        self.last_fix = now_min
        self.n += 1

    def state(self):
        if self.x is None:
            return None
        return {"xy": [self.x[0][0], self.x[1][0]], "v": [self.x[2][0], self.x[3][0]],
                "sp": math.sqrt((self.P[0][0] + self.P[1][1]) / 2),
                "sv": math.sqrt((self.P[2][2] + self.P[3][3]) / 2), "n": self.n, "gen": self.gen}


def predict(st, tau_min, tracks_xy):
    """Predicted position (xy) and 2-sigma radius (km) tau_min ahead.

    If the target is within 1.5 km of a T1-detected track and moving roughly along it,
    the prediction follows the track (road-network constraint); otherwise straight-line
    constant velocity. Stops at the track end (assumed destination).
    """
    xy, v = st["xy"], st["v"]
    spd = math.hypot(*v)
    dist = spd * tau_min
    r = 2 * math.sqrt(st["sp"] ** 2 + (st["sv"] * tau_min) ** 2 + (0.1 * dist) ** 2)
    if spd > 0.05:
        best = None
        for line in tracks_xy:
            for i, (a, b) in enumerate(zip(line, line[1:])):
                bx, by = b[0] - a[0], b[1] - a[1]
                L2 = bx * bx + by * by
                f = max(0, min(1, ((xy[0] - a[0]) * bx + (xy[1] - a[1]) * by) / L2))
                px, py = a[0] + f * bx, a[1] + f * by
                d = math.hypot(xy[0] - px, xy[1] - py)
                if best is None or d < best[0]:
                    best = (d, line, i, f, bx, by)
        if best and best[0] < 1.5:
            d, line, i, f, bx, by = best
            cosang = (v[0] * bx + v[1] * by) / (spd * math.sqrt(bx * bx + by * by))
            if abs(cosang) > 0.5:
                pts = line if cosang > 0 else line[::-1]
                k = i if cosang > 0 else len(line) - 2 - i
                ff = f if cosang > 0 else 1 - f
                a, b = pts[k], pts[k + 1]
                cur = [a[0] + ff * (b[0] - a[0]), a[1] + ff * (b[1] - a[1])]
                rem = dist
                j = k + 1
                while j < len(pts):
                    seg = math.hypot(pts[j][0] - cur[0], pts[j][1] - cur[1])
                    if rem <= seg:
                        g = rem / seg if seg else 0
                        return [cur[0] + g * (pts[j][0] - cur[0]), cur[1] + g * (pts[j][1] - cur[1])], r, "track"
                    rem -= seg
                    cur = pts[j]
                    j += 1
                return cur, r, "track"
    return [xy[0] + v[0] * tau_min, xy[1] + v[1] * tau_min], r, "straight"


def intercept(st, now_min, drone_xy, ready_min, kmpm, tracks_xy, horizon=40):
    """Earliest predicted target position the UAV can reach in time."""
    tau = 0.0
    while tau <= horizon:
        p, r, how = predict(st, tau, tracks_xy)
        need = max(0, ready_min - now_min) + math.hypot(p[0] - drone_xy[0], p[1] - drone_xy[1]) / kmpm
        if need <= tau:
            return p, tau, r, how
        tau += 0.5
    p, r, how = predict(st, horizon, tracks_xy)
    return p, horizon, r, how


# ------------------------------------------------------------------- main ---
LAYOUTS = {"single": "1 line", "dual": "2 lines (zigzag)"}
MODES = {"power": "power only", "servo": "+ servo DF antenna", "ring": "+ 8-patch DF ring"}


def main():
    import glob
    paths = sys.argv[1:] or sorted(glob.glob(os.path.join(HERE, "scenarios", "*.json")))
    for path in paths:
        with open(path) as f:
            sc = json.load(f)
        # Fixed configuration: two staggered post lines, servo-swept directional antenna on every post.
        run(sc, "dual", "servo")


def run(sc, layout, mode):
    rng = random.Random(sc["seed"])
    rng_df = random.Random(sc["seed"] + 1)  # separate stream: power readings stay identical across modes
    rng_uav = random.Random(sc["seed"] + 2)
    df = sc["direction_finding"].get(mode)
    clock = Clock(sc)
    t3_day = lambda tt: sc["t3_assets"]["daylight_start_h"] <= tt.hour < sc["t3_assets"]["daylight_end_h"]
    pp = sc["propagation"]
    fu = sc["fusion"]
    site = sc["site"]
    out = os.path.join(OUT, site["id"])
    os.makedirs(out, exist_ok=True)
    global LON0, LAT0
    LON0, LAT0 = site["center"]

    border_fc, lines = load_border(site)
    edge = Edge(lines, site)

    # --- posts: front line near the edge, rear line further in, shifted half a step (zigzag)
    posts = []
    pc = sc["posts"]
    lines_cfg = [("P", pc["offset_km"], 0.0)]
    rear = pc.get("rear_line")
    if layout == "dual" and rear:
        lines_cfg.append(("R", rear["offset_km"], pc["t_step"] / 2 if rear.get("stagger") else 0.0))
    for prefix, off_km, shift in lines_cfg:
        tt = pc["t_from"] + shift
        i = 1
        while tt <= pc["t_to"] + 1e-9:
            e = edge.at(tt)
            if e is not None:
                p = edge.inward(edge.pt(tt, e), off_km)
                posts.append({"id": f"{prefix}{i:02d}", "pos": [round(p[0], 5), round(p[1], 5)]})
                i += 1
            tt += pc["t_step"]
    post_idx = {p["id"]: k for k, p in enumerate(posts)}

    # --- grid with T1 prior: ~1 km cells from the edge inward to depth_km
    gc = sc["grid"]
    d_par = 1.0 / KM_PER_DEG_LAT if edge.pi == 1 else 1.0 / km_per_deg_lon(LAT0)
    d_oth = edge.other_step(LAT0)
    cells = []
    ci = 0
    tt = pc["t_from"] - gc.get("margin_param", 0)
    t_end_g = pc["t_to"] + gc.get("margin_param", 0)
    aoi_near, aoi_far = [], []
    while tt < t_end_g:
        tm = tt + d_par / 2
        e = edge.at(tm)
        if e is not None:
            aoi_near.append(edge.pt(tm, e))
            aoi_far.append(edge.pt(tm, e + edge.s * d_oth * gc["depth_km"]))
            for k in range(int(gc["depth_km"]) + 1):
                oc = e + edge.s * k * d_oth
                c = edge.pt(tm, oc)
                lo_o, hi_o = oc - d_oth / 2, oc + d_oth / 2
                if edge.pi == 0:
                    bbox = [tt, lo_o, tt + d_par, hi_o]
                else:
                    bbox = [lo_o, tt, hi_o, tt + d_par]
                prior = gc["base_prior"]
                for ch in sc["t1_changes"]:
                    d = dist_to_line_km(c, ch["line"])
                    if d <= ch["buffer_km"]:
                        prior = max(prior, ch["prior"])
                    elif d <= ch["halo_km"]:
                        prior = max(prior, ch["halo_prior"])
                cells.append({"id": f"c{ci}", "c": c, "bbox": bbox, "prior": prior})
                ci += 1
        tt += d_par
    aoi_ring = [[round(x, 5), round(y, 5)] for x, y in aoi_near + aoi_far[::-1] + aoi_near[:1]]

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
    tracker = Tracker()
    tracks_xy = [[to_xy(p) for p in ch["line"]] for ch in sc["t1_changes"]]
    # Road map for map-matching the displayed track: OSM ways (cached by route_actors.py) and the real
    # Sentinel-2 linear clearings. A ground vehicle is drawn on the nearest way (within 250 m) instead of
    # wherever the constant-velocity filter puts it, which on a winding forest track cuts the bends.
    road_segs = []
    try:  # the whole field's ways once (every tracked jammer, not only the scripted actors' corridors)
        import route_actors
        _r = json.load(open(os.path.join(OUT, site["id"], "aoi.geojson")))
        _r = (_r["features"][0]["geometry"] if "features" in _r else _r.get("geometry", _r))["coordinates"][0]
        route_actors.fetch((min(p[0] for p in _r), min(p[1] for p in _r), max(p[0] for p in _r), max(p[1] for p in _r)), f"{site['id']}_field_v2")
    except SystemExit:
        print("  field road network unavailable; matching to the actor corridors only")
    for fn in glob.glob(os.path.expanduser(f"~/.cache/lineguard/osm/{site['id']}_*.json")):
        for el in json.load(open(fn)).get("elements", []):
            g = [to_xy([q["lon"], q["lat"]]) for q in el.get("geometry", [])]
            road_segs += list(zip(g, g[1:]))
    kp = os.path.join(OUT, site["id"], "known_paths.geojson")
    if os.path.exists(kp):  # documented illegal crossing channels (incident history) are ways too
        for f in json.load(open(kp))["features"]:
            pr = f["properties"]
            if pr.get("kind") == "jamming" and not pr.get("valid_from") and f["geometry"]["type"] == "LineString":
                g = [to_xy(c) for c in f["geometry"]["coordinates"]]
                road_segs += list(zip(g, g[1:]))
    t1r = os.path.join(OUT, site["id"], "t1_real.geojson")
    if os.path.exists(t1r):
        for f in json.load(open(t1r))["features"]:
            if f["properties"].get("details", {}).get("linear"):
                ring = [to_xy(v) for v in f["geometry"]["coordinates"][0]]
                road_segs.append(max(((u, v) for u in ring for v in ring), key=lambda uv: math.dist(*uv)))

    seg_grid = {}  # 1 km cells (x/y are km) -> segment indices, so matching stays fast on big fields
    for k, (a_, b_) in enumerate(road_segs):
        n_ = max(1, int(math.dist(a_, b_)))
        for q in range(n_ + 1):
            px, py = a_[0] + (b_[0] - a_[0]) * q / n_, a_[1] + (b_[1] - a_[1]) * q / n_
            seg_grid.setdefault((int(math.floor(px)), int(math.floor(py))), set()).add(k)
    snap_prev = {}
    _aoi = json.load(open(os.path.join(OUT, site["id"], "aoi.geojson")))
    _aoi = (_aoi["features"][0]["geometry"] if "features" in _aoi else _aoi.get("geometry", _aoi))["coordinates"][0]

    def in_land(p):
        x, y, c = p[0], p[1], False
        for i in range(len(_aoi)):
            (xi, yi), (xj, yj) = _aoi[i][:2], _aoi[i - 1][:2]
            if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                c = not c
        return c

    def snap_road(xy, within=1.5, key="trk"):
        # map-matching: nearest point on a way, with a pull towards the previous matched point so a rough
        # estimate does not hop between parallel roads; a land vehicle is never drawn off the road network
        prev = snap_prev.get(key)
        best, bp, bk = float("inf"), None, None
        cx, cy = int(math.floor(xy[0])), int(math.floor(xy[1]))
        cand = set()
        for i in range(cx - 2, cx + 3):
            for j in range(cy - 2, cy + 3):
                cand.update(seg_grid.get((i, j), ()))
        for k in cand:
            a, b = road_segs[k]
            dx, dy = b[0] - a[0], b[1] - a[1]; L2 = dx * dx + dy * dy
            u = max(0.0, min(1.0, ((xy[0] - a[0]) * dx + (xy[1] - a[1]) * dy) / L2)) if L2 else 0.0
            p = (a[0] + u * dx, a[1] + u * dy); d = math.dist(p, xy)
            if d > within:
                continue
            c = d + (0.6 * math.dist(p, prev) if prev else 0.0)
            if c < best:
                best, bp, bk = c, p, k
        snap_prev[key] = bp
        snap_seg[key] = bk if bp else None
        return bp

    # ---- the road network as a graph, so the drawn vehicle moves ALONG ways between samples and its
    # predicted path follows them too (nothing is ever drawn across forest)
    nkey = lambda p: (round(p[0], 4), round(p[1], 4))
    NET = {}
    for a_, b_ in road_segs:
        ka, kb = nkey(a_), nkey(b_)
        if ka == kb:
            continue
        d_ = math.dist(a_, b_)
        NET.setdefault(ka, {})[kb] = d_; NET.setdefault(kb, {})[ka] = d_
    node_grid = {}
    for n_ in NET:
        node_grid.setdefault((int(n_[0] // 0.5), int(n_[1] // 0.5)), []).append(n_)
    for n_ in list(NET):  # dead ends (channel and S2 track ends, unconnected OSM stubs) join the nearest way node
        if len(NET[n_]) > 1:
            continue
        gx, gy = int(n_[0] // 0.5), int(n_[1] // 0.5)
        near = [m for i in (-1, 0, 1) for j in (-1, 0, 1) for m in node_grid.get((gx + i, gy + j), ()) if m != n_ and m not in NET[n_]]
        if near:
            m = min(near, key=lambda m: math.dist(m, n_))
            if math.dist(m, n_) <= 0.4:
                d_ = math.dist(m, n_)
                NET[n_][m] = d_; NET[m][n_] = d_

    def net_path(p0, k0, p1, k1, cutoff=4.0):
        """Shortest way from p0 (on segment k0) to p1 (on segment k1), as xy points; None if not within cutoff."""
        if k0 == k1:
            return [p0, p1], math.dist(p0, p1)
        a0, b0 = (nkey(q) for q in road_segs[k0]); a1, b1 = (nkey(q) for q in road_segs[k1])
        goal = {a1: math.dist(a1, p1), b1: math.dist(b1, p1)}
        dist_, prev_, pq = {}, {}, []
        for n_ in (a0, b0):
            if n_ in NET:
                dist_[n_] = math.dist(p0, n_); heapq.heappush(pq, (dist_[n_], n_))
        best_, end_ = float("inf"), None
        while pq:
            d_, u = heapq.heappop(pq)
            if d_ > dist_.get(u, 1e9) or d_ > cutoff or d_ >= best_:
                continue
            if u in goal and d_ + goal[u] < best_:
                best_, end_ = d_ + goal[u], u
            for v, w in NET.get(u, {}).items():
                nd = d_ + w
                if nd < dist_.get(v, 1e9):
                    dist_[v], prev_[v] = nd, u; heapq.heappush(pq, (nd, v))
        if end_ is None:
            return None, None
        chain_ = [end_]
        while chain_[-1] in prev_:
            chain_.append(prev_[chain_[-1]])
        return [p0] + chain_[::-1] + [p1], best_

    def net_walk(p0, k0, heading, km_):
        """Follow the ways from p0 for km_ along the heading (the most straight-ahead way at each junction)."""
        a0, b0 = (nkey(q) for q in road_segs[k0])
        hx, hy = math.sin(heading), math.cos(heading)
        u = max((a0, b0), key=lambda n_: (n_[0] - p0[0]) * hx + (n_[1] - p0[1]) * hy)
        pts_, left, prev_n, cur = [p0], km_, None, p0
        for _ in range(400):
            step = math.dist(cur, u)
            if step >= left:
                f_ = left / step if step else 0
                pts_.append((cur[0] + (u[0] - cur[0]) * f_, cur[1] + (u[1] - cur[1]) * f_)); return pts_
            left -= step; pts_.append(u)
            dx_, dy_ = u[0] - cur[0], u[1] - cur[1]; nrm = math.hypot(dx_, dy_) or 1
            hx, hy = dx_ / nrm, dy_ / nrm
            opts = [v for v in NET.get(u, {}) if v != cur and v != prev_n] or [v for v in NET.get(u, {}) if v != cur]
            if not opts:
                return pts_
            nxt = max(opts, key=lambda v: ((v[0] - u[0]) * hx + (v[1] - u[1]) * hy) / (math.dist(u, v) or 1))
            prev_n, cur, u = cur, u, nxt
        return pts_

    def along(pts_, s_):
        for a_, b_ in zip(pts_, pts_[1:]):
            d_ = math.dist(a_, b_)
            if s_ <= d_:
                f_ = s_ / d_ if d_ else 0
                return (a_[0] + (b_[0] - a_[0]) * f_, a_[1] + (b_[1] - a_[1]) * f_)
            s_ -= d_
        return pts_[-1]
    snap_seg, shown = {}, {}
    uav = None    # predictive UAV
    naive = None  # comparison: UAV sent to the fix at CUE time and held there
    retargets = 0
    last_loc_ev = None
    decay = 0.5 ** (sc["step_s"] / 60.0 / fu["half_life_min"])
    drift_acc = [0.0] * len(posts)
    last_jam_ev = [t0 - timedelta(hours=1)] * len(posts)

    # --- blue force tracking: friendly patrols report signed, encrypted positions authenticated with
    # Galileo OSNMA, plus the state of their own emitters (e.g. a counter-UAS jammer). Simulated.
    # --- settlement-interference mitigation context (OpenStreetMap settlements + public roads)
    ctx_path = os.path.join(HERE, "context", f"{site['id']}.json")
    ctx = json.load(open(ctx_path)) if os.path.exists(ctx_path) else {"settlements": [], "roads": []}
    mit = sc.get("mitigation", {})
    LINE_WORD = site.get("line_word", "border")
    aoi_poly = aoi_ring

    def in_poly(pt_, ring):
        x, y, c = pt_[0], pt_[1], False
        for i_ in range(len(ring)):
            (x1, y1), (x2, y2) = ring[i_], ring[i_ - 1]
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                c = not c
        return c
    roads = [r for r in ctx["roads"] if any(in_poly(q, aoi_poly) for q in r["pts"])]
    setts = [st_ for st_ in ctx["settlements"] if in_poly([st_["lon"], st_["lat"]], aoi_poly)]

    def road_dist(p_):
        best_ = (1e9, None)
        for r in roads:
            if abs(r["pts"][0][1] - p_[1]) > 0.3:
                continue
            for a_, b_ in zip(r["pts"], r["pts"][1:]):
                d_ = point_seg_dist_km(p_, a_, b_)
                if d_ < best_[0]:
                    best_ = (d_, (a_, b_))
        return best_

    def edge_dist(p_):
        return min(dist_to_line_km(p_, ln) for ln in lines if len(ln) > 1)

    def settlement_at(p_, pad=0.3):
        for st_ in setts:
            if dist_km(p_, [st_["lon"], st_["lat"]]) <= st_["r_km"] + pad:
                return st_
        return None

    # (1) learned per-post baseline by hour: routine low-power GPS blockers on nearby public roads.
    # Shown as "learned from 30 days" in the UI; here it is computed from road distance (simulated history).
    TRAFFIC = mit.get("traffic_by_hour", [0.1] * 6 + [0.5, 1.0, 1.0, 0.6, 0.5, 0.5, 0.5, 0.5, 0.5, 0.6, 0.8, 1.0, 1.0, 0.7, 0.6, 0.5, 0.4, 0.2])
    blk = mit.get("routine_blocker_eirp_dbm", 3)
    ROAD_MIN = mit.get("post_road_min_km", 0.5)  # posts are sited at least this far from public roads
    # routine traffic (and so the baseline) only on through roads; farm and forest tracks see little traffic at night
    busy = [r for r in roads if r["cls"] in mit.get("busy_road_classes", ["primary", "secondary", "tertiary"])]
    def busy_dist(p_):
        return min((point_seg_dist_km(p_, a_, b_) for r in busy if abs(r["pts"][0][1] - p_[1]) < 0.3 for a_, b_ in zip(r["pts"], r["pts"][1:])), default=1e9)
    post_road = [busy_dist(p_["pos"]) for p_ in posts]
    baseline = [[(jam_ind(rx_dbm(blk, 0.8 * max(ROAD_MIN, dr), pp), pp) if TRAFFIC[h] >= 0.3 else 0) for h in range(24)] for dr in post_road]
    rng_rt = random.Random(sc["seed"] + 3)

    # (4) benign scenario actor: a delivery truck with a stronger GPS blocker on a public road between villages
    benign = None
    bcfg = mit.get("benign_truck")
    if bcfg and roads and setts:
        cands = []
        for r in roads:
            ds = [edge_dist(q) for q in r["pts"]]
            inside = [q for q, dd in zip(r["pts"], ds) if bcfg["edge_km"][0] <= dd <= bcfg["edge_km"][1] and in_poly(q, aoi_poly)]
            if len(inside) >= 4 and any(settlement_at(q, 0.8) for q in inside):
                L_ = sum(dist_km(a_, b_) for a_, b_ in zip(inside, inside[1:]))
                cands.append((L_, inside))
        if cands:
            cands.sort(key=lambda x: -x[0])
            pts_ = cands[0][1]
            route_, acc = [pts_[0]], 0.0
            for a_, b_ in zip(pts_, pts_[1:]):
                acc += dist_km(a_, b_)
                route_.append(b_)
                if acc >= bcfg["length_km"]:
                    break
            benign = {"id": "B1", "label": "Delivery truck with GPS blocker on a public road (benign)", "route": route_,
                      "speed_kmh": bcfg["speed_kmh"], "depart": bcfg["depart"],
                      "jammer": {"eirp_dbm": bcfg["eirp_dbm"], "on": bcfg["depart"], "off": bcfg["off"]}}
            sc = dict(sc, actors=sc["actors"] + [benign])
    mit_state = {}
    st_prev = None

    bft = sc.get("bft", {})
    # Patrol routes follow real public roads (OSM): ways are stitched into continuous chains and the
    # chain nearest each patrol's sector, inside the AOI and 0.5-6 km from the line, is driven
    # back and forth with a stop at each end (checkpoint). Falls back to an offset line without OSM data.
    def stitch(rds):
        key = lambda q: (round(q[0], 4), round(q[1], 4))
        ends = {}
        for i_, r in enumerate(rds):
            ends.setdefault(key(r["pts"][0]), []).append(i_)
            ends.setdefault(key(r["pts"][-1]), []).append(i_)
        used, chains = set(), []
        for i_, r in sorted(enumerate(rds), key=lambda x: -len(x[1]["pts"])):
            if i_ in used:
                continue
            used.add(i_)
            ch = list(r["pts"])
            for front in (False, True):
                while True:
                    tip = ch[0] if front else ch[-1]
                    nxt = [j_ for j_ in ends.get(key(tip), []) if j_ not in used]
                    if not nxt or sum(dist_km(a_, b_) for a_, b_ in zip(ch, ch[1:])) > 30:
                        break
                    j_ = max(nxt, key=lambda j: len(rds[j]["pts"]))
                    used.add(j_)
                    seg = rds[j_]["pts"]
                    if key(seg[0]) != key(tip):
                        seg = seg[::-1]
                    ch = (seg[::-1][:-1] + ch) if front else (ch + seg[1:])
            chains.append(ch)
        return chains

    road_chains = stitch(roads) if roads else []
    friendlies = []
    for fdef in bft.get("friendlies", []):
        fr_a, fr_b = fdef["param_frac"]
        span = pc["t_to"] - pc["t_from"]
        tmid = pc["t_from"] + span * (fr_a + fr_b) / 2
        target = edge.inward(edge.pt(tmid, edge.at(tmid)), fdef["offset_km"])
        path, how = [], "offset line"
        best = None
        for ch in road_chains:
            ok = [q for q in ch if in_poly(q, aoi_poly) and 0.5 <= edge_dist(q) <= 6.0]
            # longest contiguous run of good points
            run, cur = [], []
            for q in ch:
                if q in ok:
                    cur.append(q)
                else:
                    run = cur if len(cur) > len(run) else run
                    cur = []
            run = cur if len(cur) > len(run) else run
            if len(run) < 3:
                continue
            L_ = sum(dist_km(a_, b_) for a_, b_ in zip(run, run[1:]))
            dmin = min(dist_km(q, target) for q in run)
            if L_ >= 4 and (best is None or dmin - 0.3 * min(L_, 15) < best[0]):
                best = (dmin - 0.3 * min(L_, 15), run)
        if best:
            run = best[1]
            # clip to ~14 km around the point nearest the sector target
            ci_ = min(range(len(run)), key=lambda i_: dist_km(run[i_], target))
            lo_, hi_ = ci_, ci_
            while sum(dist_km(a_, b_) for a_, b_ in zip(run[lo_:hi_ + 1], run[lo_ + 1:hi_ + 1])) < 14 and (lo_ > 0 or hi_ < len(run) - 1):
                lo_, hi_ = max(0, lo_ - 1), min(len(run) - 1, hi_ + 1)
            path, how = run[lo_:hi_ + 1], "OSM road"
        if len(path) < 2:
            for k in range(31):
                tt = pc["t_from"] + span * (fr_a + (fr_b - fr_a) * k / 30)
                e = edge.at(tt)
                if e is not None:
                    path.append(edge.inward(edge.pt(tt, e), fdef["offset_km"]))
        plen = sum(dist_km(a_, b_) for a_, b_ in zip(path, path[1:]))
        friendlies.append({**fdef, "path": path, "len": plen, "route_src": how, "last_report": None, "silent_flagged": False})

    def friendly_pos(fr, tt):
        """Drive the patrol road end to end at constant speed, stop at each end, drive back."""
        el = (tt - clock.at(fr["start"])).total_seconds() / 3600  # hours since start of shift
        leg = fr["len"] / fr["speed_kmh"] if fr["len"] else 0
        stop = fr.get("stop_min", 4) / 60
        cyc = 2 * (leg + stop)
        if cyc <= 0:
            return fr["path"][0]
        x = el % cyc
        if x < leg:
            d = x * fr["speed_kmh"]
        elif x < leg + stop:
            d = fr["len"]
        elif x < 2 * leg + stop:
            d = fr["len"] - (x - leg - stop) * fr["speed_kmh"]
        else:
            d = 0
        return route_position(fr["path"], 3600.0, d)[0]  # 3600 km/h for 1 s == d km along the path

    bft_state = {}  # episode flags so each BFT event is reported once per episode

    t = t0
    while t <= t_end:
        actors_now = []
        jam_src, spoof_src, rf_src = [], [], []
        fr_now = []
        for fr in friendlies:
            fp_ = friendly_pos(fr, t)
            cuas = active(fr.get("cuas"), t, clock)
            silent = fr.get("silent_at") and t >= clock.at(fr["silent_at"])
            fr_now.append({"fr": fr, "pos": fp_, "cuas": cuas, "silent": bool(silent)})
            if cuas:
                jam_src.append((fp_, fr["cuas"]["eirp_dbm"]))
        for sh in bft.get("shadows", []):
            if active(sh["window"], t, clock):
                lead = next(x for x in fr_now if x["fr"]["id"] == sh["follows"])
                sp_ = friendly_pos(lead["fr"], t - timedelta(seconds=sh["lag_s"]))
                actors_now.append({"id": sh["id"], "lon": round(sp_[0], 5), "lat": round(sp_[1], 5), "jam": True, "spoof": False, "rf": False})
                jam_src.append((sp_, sh["jammer_eirp_dbm"]))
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
            h_ = t.hour
            if post_road[k] < 3 and TRAFFIC[h_] >= 0.3 and rng_rt.random() < 0.3 * TRAFFIC[h_]:  # routine blocker on the nearby road
                mw += dbm_to_mw(rx_dbm(blk, max(ROAD_MIN, post_road[k]) * rng_rt.uniform(0.8, 1.5), pp))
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

            base_k = baseline[k][t.hour]
            dev = max(0, ji - base_k)  # (1) alert on deviation from the learned normal for this hour
            if ji >= 40 and dev < 40 and not mit_state.get(("base", k)) and mit_state.get("base_n", 0) < 3:
                mit_state[("base", k)] = True
                mit_state["base_n"] = mit_state.get("base_n", 0) + 1
                ev(2, "mitigation", t, 0.5, "learned baseline", {"type": "Point", "coordinates": p["pos"]},
                   {"kind": "baseline", "post": p["id"],
                    "note": f"{p['id']} jamInd {ji} is within its learned normal for {t.strftime('%H')}:00 (up to {base_k}, routine blockers on the nearby road). No alert."})
            jam_now = dev >= 40 or (prev_jam[k] and dev >= 15)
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
            if j > pp["jam_floor_dbm"] and (base_k == 0 or dev >= 15):
                dets.append((p["pos"], j, dev, brg, sig))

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

        # blue force tracking: match the fix against friendlies' authenticated positions and declared emitters
        bft_out = None
        fr_frame = []
        for x in fr_now:
            fr = x["fr"]
            # the friendly's own GNSS: jammed by any emitter other than its own
            others = [(p_, e_) for p_, e_ in jam_src if dist_km(p_, x["pos"]) > 0.05]
            jmw = sum(dbm_to_mw(rx_dbm(e_, dist_km(p_, x["pos"]), pp)) for p_, e_ in others)
            auth = "UNAUTH" if jmw and cn0_eff(mw_to_dbm(jmw), pp) < pp["lock_loss_cn0"] else "OSNMA OK"
            if not x["silent"]:
                fr["last_report"] = t
                fr["last_pos"] = x["pos"]
                fr["last_auth"] = auth
            elif fr["last_report"] and (t - fr["last_report"]) >= timedelta(minutes=3) and not fr["silent_flagged"]:
                fr["silent_flagged"] = True
                ev(2, "bft", t, 0.6, "blue force tracking", {"type": "Point", "coordinates": [round(v, 5) for v in fr["last_pos"]]},
                   {"kind": "friendly_silent", "friendly": fr["id"], "label": fr["label"],
                    "note": f"{fr['label']} has not reported for 3 min; last position shown. Check comms or crew."})
            fr_frame.append({"id": fr["id"], "label": fr["label"], "short": fr.get("short", fr["id"]), "pos": [round(v, 5) for v in (fr.get("last_pos") or x["pos"])],
                             "auth": fr.get("last_auth"), "silent": x["silent"], "cuas": x["cuas"] and not x["silent"],
                             "since": fr["last_report"].strftime("%H:%M") if fr["last_report"] else None})
        if loc:
            match_r = max(1.0, loc["a_km"])
            near = [x for x in fr_frame if not x["silent"] and dist_km(x["pos"], [loc["lon"], loc["lat"]]) <= match_r]
            own = [x for x in near if x["cuas"] and x["auth"] == "OSNMA OK"]
            if own:
                bft_out = {"class": "friendly_emitter", "friendly": own[0]["id"]}
                if bft_state.get("own") != own[0]["id"]:
                    bft_state["own"] = own[0]["id"]
                    ev(2, "bft", t, 0.9, "blue force tracking", {"type": "Point", "coordinates": own[0]["pos"]},
                       {"kind": "friendly_emitter", "friendly": own[0]["id"], "label": own[0]["label"],
                        "note": f"Jamming matches {own[0]['label']}'s declared counter-UAS jammer at its OSNMA-authenticated position. Alert suppressed for this emitter only."})
                loc = dict(loc, friendly=own[0]["id"])
                dets = []  # suppress fusion for the friendly's own emitter only
            elif near:
                bft_out = {"class": "unknown_near_friendly", "friendly": near[0]["id"]}
                if bft_state.get("near") != near[0]["id"]:
                    bft_state["near"] = near[0]["id"]
                    ev(2, "bft", t, 0.85, "blue force tracking", {"type": "Point", "coordinates": [loc["lon"], loc["lat"]]},
                       {"kind": "unknown_near_friendly", "friendly": near[0]["id"], "label": near[0]["label"],
                        "note": f"Unknown jammer {dist_km(near[0]['pos'], [loc['lon'], loc['lat']]):.1f} km from {near[0]['label']}, which declares no active emitter"
                                f"{' and whose own GNSS is being jammed' if near[0]['auth'] == 'UNAUTH' else ''}. Not suppressed: tracked as hostile, crew alerted."})
            else:
                bft_state.pop("own", None)
        else:
            bft_state.pop("own", None)
            bft_state.pop("near", None)

        # fusion
        strong = [d for d in dets if d[2] >= 40]
        strength = max((d[2] for d in strong), default=0) / 255.0
        agree = min(1.0, 0.5 + 0.25 * len(strong)) if strong else 0.0
        for cid in list(score):
            score[cid] *= decay
        ctx_out = None
        ctx_f = 1.0
        if loc and strong:
            lp = [loc["lon"], loc["lat"]]
            # (2) settlement mask: fixes inside built-up areas need more evidence
            sm = settlement_at(lp)
            mask_f = 1.0 if not sm else (mit.get("mask_factor_strong", 0.7) if len(strong) >= 4 else mit.get("mask_factor", 0.4))
            # (4) movement context from the track: public road between villages vs off-road / near the border
            # use the track only if it is this emitter's track (the UAV may still be holding another target)
            ref = st_prev["xy"] if st_prev and dist_km(to_ll(st_prev["xy"]), lp) <= 1.5 else None
            pos_ = to_ll(ref) if ref else lp
            rd, seg = road_dist(pos_)
            ed = edge_dist(pos_)
            aligned = True
            if ref and seg and math.hypot(*st_prev["v"]) > 0.15:
                a_, b_ = to_xy(seg[0]), to_xy(seg[1])
                bx, by = b_[0] - a_[0], b_[1] - a_[1]
                vx, vy = st_prev["v"]
                aligned = abs(bx * vx + by * vy) / (math.hypot(bx, by) * math.hypot(vx, vy) + 1e-9) > 0.7
            if (rd <= mit.get("road_km", 0.6) or sm) and aligned and ed > mit.get("border_km", 3.0):
                move, move_f = f"public road, away from the {LINE_WORD}", mit.get("road_factor", 0.5)
            elif ed <= mit.get("border_km", 3.0):
                move, move_f = f"near the {LINE_WORD}", 1.0
            else:
                move, move_f = "off-road", 1.0
            ctx_f = mask_f * move_f
            # one noisy fix off the road should not flip the context: hold it for the same emitter for 1 min
            last = mit_state.get("last_ctx")
            if ctx_f == 1.0 and last and (t - last[3]) <= timedelta(minutes=1) and dist_km(last[0], lp) <= 1.5 and last[1] < 1:
                ctx_f, mask_f, move_f, move = last[1], last[2], last[4], last[5] + " (held)"
            if ctx_f < 1:
                mit_state["last_ctx"] = (lp, ctx_f, mask_f, t, move_f, move.replace(" (held)", ""))
            if uav and st_prev and dist_km(to_ll(st_prev["xy"]), lp) <= 2.0:
                ctx_f, move = 1.0, "target already cued and tracked (no reduction)"
            if bft_out and bft_out.get("class") == "unknown_near_friendly":
                ctx_f, move = 1.0, "next to a friendly patrol (no reduction)"  # blue force alert overrides
            ctx_out = {"settlement": sm["name"] if sm else None, "mask_f": mask_f, "move": move, "move_f": move_f,
                       "road_km": round(rd, 2), "border_km": round(ed, 1), "factor": round(ctx_f, 2)}
            raw_best = 0.0
            for c in cells:
                if in_ellipse(c["c"], loc):
                    raw_best = max(raw_best, strength * agree * (0.3 + 0.7 * c["prior"]))
            if ctx_f < 1 and raw_best >= fu["watch"] and raw_best * ctx_f < fu["watch"] and not mit_state.get("ctx"):
                mit_state["ctx"] = True
                why = []
                if sm:
                    why.append(f"inside the {sm['name']} settlement mask (x{mask_f})")
                if move_f < 1:
                    why.append(f"on a public road {ed:.0f} km from the {LINE_WORD} (x{move_f})")
                ev(2, "mitigation", t, 0.6, "settlement context", {"type": "Point", "coordinates": lp},
                   {"kind": "context", "note": f"Jammer {' and '.join(why)}: score {raw_best:.2f} -> {raw_best * ctx_f:.2f}, kept below Watch. Still logged."})
            if not ctx_f < 1:
                mit_state.pop("ctx", None)
            for c in cells:
                if in_ellipse(c["c"], loc):
                    s = strength * agree * (0.3 + 0.7 * c["prior"]) * ctx_f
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

        now_min = (t - t0).total_seconds() / 60
        # measurement source: UAV visual track once locked, ground-post fix otherwise
        source, meas = "posts", (None if loc and loc.get("friendly") else loc)
        uav_lock = False
        sensor, sensor_why = None, None
        if uav:
            pl = uav["payload"]
            day = t3_day(t)
            passive = "eo" if day else "thermal"
            sensor, sensor_why = passive, ("daylight: EO camera" if day else "night: thermal IR")
        if uav and uav["acquired"] and not uav.get("rtb"):
            ll = uav["lock_loss"]
            occluded = ll and clock.at(ll["from"]) <= t < clock.at(ll["to"])
            truth_now = next((a for a in actors_now if a["id"] == uav["truth"]), None) or uav.get("last_truth")
            sg = uav["geo_sigma_km"]
            if occluded and truth_now:
                # canopy hides the vehicle from the passive camera; switch to LiDAR, which sees through gaps
                # in the canopy, once the UAV is overhead (needs one sweep to switch)
                near = dist_km(to_ll(uav["xy"]), [truth_now["lon"], truth_now["lat"]]) <= pl["lidar"]["range_km"]
                if uav.get("occl_frames", 0) >= 1 and near:
                    uav_lock = True
                    sensor, sensor_why = "lidar", "vehicle under canopy: LiDAR through canopy gaps"
                    sg = pl["lidar"]["geo_sigma_m"] / 1000
                else:
                    sensor, sensor_why = "lidar", f"{passive} lost under canopy, switching to LiDAR"
                uav["occl_frames"] = uav.get("occl_frames", 0) + 1
            else:
                uav["occl_frames"] = 0
            if truth_now and (not occluded or uav_lock):
                uav_lock = True
                txy = to_xy([truth_now["lon"], truth_now["lat"]])
                up = to_ll([txy[0] + rng_uav.gauss(0, sg), txy[1] + rng_uav.gauss(0, sg)])
                source, meas = "uav", {"lon": up[0], "lat": up[1], "a_km": 2 * sg, "b_km": 2 * sg}
        tracker.step(now_min, meas)
        st = tracker.state()
        st_prev = st
        track_out = None
        if st and st["n"] >= 2:
            preds = []
            for tau in (5, 10, 15):
                pxy, pr, how = predict(st, tau, tracks_xy)
                preds.append({"t_min": tau, "pos": to_ll(pxy), "r_km": round(pr, 2), "how": how})
            path = [to_ll(predict(st, tau, tracks_xy)[0]) for tau in range(0, 16)]
            # displayed position: the UAV's own fix while it is locked (the filter lags on bends), else the
            # filter; a land vehicle is then matched to the nearest way
            dxy = to_xy([meas["lon"], meas["lat"]]) if source == "uav" and meas else st["xy"]
            # a boat at sea (outside the land AOI on the coast field) is not map-matched
            at_sea = site["id"] == "blacksea" and not in_land(to_ll(dxy))
            sxy = snap_road(dxy) if road_segs and not at_sea else None
            via = None
            if sxy is not None:
                k_new, old = snap_seg.get("trk"), shown.get("trk")
                if old and k_new is not None:
                    pth, dnet = net_path(old[0], old[1], sxy, k_new)
                    if pth is None or dnet > 2.5 * math.dist(old[0], sxy) + 0.6:
                        # no sensible way between the two fixes: the estimate hopped to another road, hold it
                        sxy, k_new, pth = old[0], old[1], None
                        snap_prev["trk"] = sxy
                    via = [to_ll(q) for q in pth] if pth else None
                shown["trk"] = (sxy, k_new)
                spd = math.hypot(*st["v"])  # km/min
                if spd > 0.05 and k_new is not None:
                    walk = net_walk(sxy, k_new, math.atan2(st["v"][0], st["v"][1]), spd * 15)
                    path = [to_ll(along(walk, spd * tau)) for tau in range(0, 16)]
                    for q in preds:
                        q["pos"] = path[q["t_min"]]; q["how"] = "road"
                else:  # stopped (or no way to follow): it stays where it is on the way
                    path = [to_ll(sxy)] * 16
                    for q in preds:
                        q["pos"] = path[0]; q["how"] = "road"
            else:
                shown.pop("trk", None)
            track_out = {"pos": to_ll(sxy or dxy), "speed_kmh": round(math.hypot(*st["v"]) * 60, 1),
                         "heading_deg": round(math.degrees(math.atan2(st["v"][0], st["v"][1])) % 360),
                         "sigma_km": round(st["sp"], 2), "pred": preds, "path": path, "fixes": st["n"],
                         "source": source if meas else "coasting", **({"via": [[round(x, 5), round(y, 5)] for x, y in via]} if via else {})}

        new_cue = [c for c in changed_to_cue if c["id"] not in tasked_cells]
        # a task stays open while its UAV is still on the target: new cue cells along the same pursuit join it
        open_tk = [tk for tk in taskings if not tk.get("done") or (uav and uav["task"] == tk["card"]["id"])]
        if new_cue and open_tk:
            for c in new_cue:
                tasked_cells.add(c["id"])
                open_tk[0]["cells"].append(c["id"])
                if open_tk[0].get("done"):  # UAV already confirmed the target: confirm the new cells too
                    locked[c["id"]] = "CONFIRMED"
                    state[c["id"]] = "CONFIRMED"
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
                              "cruise_kmh": dr["cruise_kmh"], "distance_km": round(d_km, 1), "note": dr["note"],
                              "payload": dr.get("payload"), "endurance_min": dr.get("endurance_min", 90),
                              "reserve_pct": dr.get("reserve_pct", 20), "endurance_note": dr.get("endurance_note")},
                    "satellite": t3["satellite"],
                    "reason": f"GNSS jamming seen by {len(strong)} posts (max jamInd {int(strength * 255)}) inside a T1 known-corridor cell (prior {max(c['prior'] for c in new_cue):.2f}); score {maxs:.2f} >= CUE {fu['cue']}",
                    "asset": dr["label"] if chosen == "drone" else t3["satellite"]["label"],
                    "time_to_eyes_min": round(tte),
                    "time_to_eyes_note": "from assumed base, launch time and cruise speed (not sourced)"}
            if chosen == "drone":
                truth_actor = min((a for a in actors_now if a["jam"]), key=lambda a: dist_km([a["lon"], a["lat"]], aoi_c), default=None)
                ready = now_min + dr["launch_min"]
                kmpm = dr["cruise_kmh"] / 60
                base_xy = to_xy(dr["base"])
                uav = {"xy": base_xy, "ready": ready, "kmpm": kmpm, "task": card["id"], "acquired": None,
                       "gen": st["gen"] if st else None, "detect_km": dr["detect_radius_km"], "operator_min": dr["operator_confirm_min"],
                       "geo_sigma_km": dr["geolocation_sigma_m"] / 1000, "lock_loss": dr.get("lock_loss"),
                       "payload": dr["payload"],
                       "truth": truth_actor["id"] if truth_actor else None, "fp_km": dr["camera_footprint_m"] / 1000,
                       "base_xy": list(base_xy), "release": dr.get("release"), "endurance_min": dr.get("endurance_min", 90),
                       "reserve_pct": dr.get("reserve_pct", 20)}
                naive = {"xy": list(base_xy), "tgt": to_xy(aoi_c), "ready": ready, "kmpm": kmpm, "min_miss": 1e9, "acquired": None}
                if st and st["n"] >= 2:
                    ip, tau, ir, how = intercept(st, now_min, base_xy, ready, kmpm, tracks_xy)
                    card["intercept"] = {"pos": to_ll(ip), "eta": clock.iso(t + timedelta(minutes=tau)), "r_km": round(ir, 2), "how": how}
                    eta = t + timedelta(minutes=tau)
                    card["eta"] = clock.iso(eta)
                    card["time_to_eyes_min"] = round(tau)
                card["choice_reason"] = (f"Night ({t.strftime('%H:%M')}) and moving target: the UAV is sent to an intercept point on the predicted path, "
                                         f"~{card['time_to_eyes_min']} min out. An optical VHR satellite needs daylight and a scheduled pass, hours away.")
            taskings.append({"card": card, "due": eta, "cells": [c["id"] for c in new_cue]})
            ev(3, "tasking", t, round(maxs, 2), "fusion", {"type": "Polygon", "coordinates": [card["aoi"]]}, card)

        uav_out = naive_out = None
        if uav:
            dt = sc["step_s"] / 60
            truth = next((a for a in actors_now if a["id"] == uav["truth"]), None) or uav.get("last_truth")
            uav["last_truth"] = truth
            if st and st["n"] >= 2 and st["gen"] == uav["gen"] and not uav["acquired"]:
                ip, tau, ir, how = intercept(st, now_min, uav["xy"], uav["ready"], uav["kmpm"], tracks_xy)
                if uav.get("tgt") and math.hypot(ip[0] - uav["tgt"][0], ip[1] - uav["tgt"][1]) > 0.5:
                    retargets += 1
                uav["tgt"], uav["tau"], uav["r"], uav["how"] = ip, tau, ir, how
            phase = "launching" if now_min < uav["ready"] else "en route"
            # battery: linear drain over the assumed endurance from launch (assumption, no load model)
            air_min = max(0.0, now_min - uav["ready"]) if not uav.get("landed") else uav["landed_air"]
            batt = max(0.0, 100 - 100 * air_min / uav["endurance_min"])
            rel = uav.get("release")
            if not uav.get("rtb") and uav["acquired"] and ((rel and t >= clock.at(rel["at"])) or batt <= uav["reserve_pct"]):
                why = rel["reason"] if rel and t >= clock.at(rel["at"]) else f"battery at reserve ({uav['reserve_pct']}%)"
                uav["rtb"] = clock.iso(t)
                ev(3, "confirmation", t, 0.9, "T3 operator (simulated)", {"type": "Point", "coordinates": to_ll(uav["xy"])},
                   {"task": uav["task"], "result": "RELEASED",
                    "finding": f"Situation cleared: {why}. UAV released, returning to base on autopilot (SIMULATED)"})
            at_ip = uav.get("tgt") and math.hypot(uav["tgt"][0] - uav["xy"][0], uav["tgt"][1] - uav["xy"][1]) < 0.3
            if uav.get("rtb"):
                uav["tgt"] = uav["base_xy"]
                phase = "landed" if uav.get("landed") else "returning to base"
            if now_min >= uav["ready"] and at_ip and not uav["acquired"]:
                phase = "searching corridor (thermal scan)"
                # sweep along the predicted path, 0 to 10 min ahead and back, until the detector finds the vehicle
                uav["sweep"] = uav.get("sweep", 0) + 1
                if st and st["gen"] == uav["gen"]:
                    k = uav["sweep"] % 20
                    ahead = k if k <= 10 else 20 - k
                    sp_, sr_, _ = predict(st, ahead, tracks_xy)
                    # search the T1 track inside the uncertainty corridor first: vehicles stick to tracks
                    best = None
                    for line in tracks_xy:
                        for a_, b_ in zip(line, line[1:]):
                            bx, by = b_[0] - a_[0], b_[1] - a_[1]
                            f_ = max(0, min(1, ((sp_[0] - a_[0]) * bx + (sp_[1] - a_[1]) * by) / (bx * bx + by * by)))
                            q = [a_[0] + f_ * bx, a_[1] + f_ * by]
                            d_ = math.hypot(q[0] - sp_[0], q[1] - sp_[1])
                            if best is None or d_ < best[0]:
                                best = (d_, q)
                    uav["tgt"] = best[1] if best and best[0] <= sr_ + 1 else sp_
            if now_min >= uav["ready"] and uav.get("tgt"):
                dx, dy = uav["tgt"][0] - uav["xy"][0], uav["tgt"][1] - uav["xy"][1]
                d = math.hypot(dx, dy)
                stepk = uav["kmpm"] * dt
                if d <= stepk:
                    uav["xy"] = list(uav["tgt"])
                    if uav.get("rtb") and not uav.get("landed"):
                        uav["landed"], uav["landed_air"] = clock.iso(t), air_min
                else:
                    uav["xy"] = [uav["xy"][0] + dx / d * stepk, uav["xy"][1] + dy / d * stepk]
            miss = dist_km(to_ll(uav["xy"]), [truth["lon"], truth["lat"]]) if truth else None
            if miss is not None and now_min >= uav["ready"]:
                uav["min_miss"] = min(uav.get("min_miss", 1e9), miss)
            if miss is not None and miss <= uav["detect_km"] and not uav["acquired"]:
                uav["acquired"] = clock.iso(t)
                uav["confirm_at"] = t + timedelta(minutes=uav["operator_min"])
                ev(3, "confirmation", t, 0.7, "T3 UAV onboard detector (simulated)", {"type": "Point", "coordinates": to_ll(uav["xy"])},
                   {"task": uav["task"], "result": "AUTO-TRACK",
                    "finding": "Onboard thermal detector found a vehicle and started auto-tracking; operator asked to confirm (SIMULATED)",
                    "retargets": retargets})
            if uav.get("confirm_at") and t >= uav["confirm_at"] and not uav.get("confirmed"):
                uav["confirmed"] = clock.iso(t)
                tk = next(tk for tk in taskings if tk["card"]["id"] == uav["task"])
                tk["done"] = True
                for cid in tk["cells"]:
                    locked[cid] = "CONFIRMED"
                    state[cid] = "CONFIRMED"
                for c in cells:
                    if c["id"] in tk["cells"]:
                        c["prior"] = min(1.0, c["prior"] + 0.1)  # feedback into prior
                ev(3, "confirmation", t, 0.9, "T3 operator (simulated)", {"type": "Point", "coordinates": to_ll(uav["xy"])},
                   {"task": tk["card"]["id"], "result": "CONFIRMED",
                    "finding": "Operator confirmed from the auto-tracked feed: vehicle on the forest track (SIMULATED result)",
                    "retargets": retargets, "prior_feedback": "+0.1 on confirmed cells"})
            if uav["acquired"] and not uav.get("rtb"):
                if uav["acquired"] == clock.iso(t):
                    uav_lock = True  # acquired this frame: lock starts now
                if uav_lock and truth:  # onboard auto-track keeps the target in view, no manual control needed
                    phase = "auto-tracking" + ("" if uav.get("confirmed") else ", awaiting operator confirm")
                    uav["tgt"] = to_xy([truth["lon"], truth["lat"]])
                else:  # lock lost: fly to the track's current estimate and reacquire
                    phase = "lock lost, reacquiring"
                    if st:
                        uav["tgt"] = st["xy"]
            # GNSS at the UAV: same jamming model, line of sight from the air (assumed exponent 2.0)
            jmw = sum(dbm_to_mw(eirp - (pp["pl0_db"] + 20 * math.log10(max(dist_km(pos, to_ll(uav["xy"])) * 1000, 10)))) for pos, eirp in jam_src)
            uav_gnss = "DENIED" if jmw and cn0_eff(mw_to_dbm(jmw), pp) < pp["lock_loss_cn0"] else "OK"
            uav_out = {"pos": to_ll(uav["xy"]), "phase": phase, "gnss": uav_gnss, "confirmed": uav.get("confirmed"), "miss_km": round(miss, 2) if miss is not None else None,
                       "intercept": to_ll(uav["tgt"]) if uav.get("tgt") else None,
                       "intercept_eta": clock.iso(t + timedelta(minutes=uav.get("tau", 0))) if uav.get("tgt") and not uav["acquired"] else None,
                       "intercept_r_km": round(uav.get("r", 0), 2), "retargets": retargets, "acquired": uav["acquired"],
                       "lock": uav_lock and not uav.get("rtb"), "sensor": sensor if not uav.get("landed") else None, "sensor_why": sensor_why,
                       "battery_pct": round(batt), "control": "AUTO", "rtb": uav.get("rtb"), "landed": uav.get("landed"),
                       "air_min": round(air_min, 1)}
            # comparison UAV: flies to the CUE fix and orbits there
            if now_min >= naive["ready"]:
                dx, dy = naive["tgt"][0] - naive["xy"][0], naive["tgt"][1] - naive["xy"][1]
                d = math.hypot(dx, dy)
                stepk = naive["kmpm"] * dt
                naive["xy"] = list(naive["tgt"]) if d <= stepk else [naive["xy"][0] + dx / d * stepk, naive["xy"][1] + dy / d * stepk]
                if d <= stepk:
                    naive["arrived"] = naive.get("arrived") or clock.iso(t)
            nmiss = dist_km(to_ll(naive["xy"]), [truth["lon"], truth["lat"]]) if truth else None
            if naive.get("arrived") and nmiss is not None:
                naive["min_miss"] = min(naive["min_miss"], nmiss)
                if nmiss <= uav["detect_km"] and not naive["acquired"]:
                    naive["acquired"] = clock.iso(t)
            naive_out = {"pos": to_ll(naive["xy"]), "miss_km": round(nmiss, 2) if nmiss is not None else None,
                         "arrived": naive.get("arrived"), "acquired": naive["acquired"]}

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
            "track": track_out,
            "uav": uav_out,
            "uav_fixed_point": naive_out,
            "friendlies": fr_frame,
            "bft": bft_out,
            "ctx": ctx_out,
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
    if uav:
        stats["uav_acquired"] = uav["acquired"][11:16] if uav["acquired"] else None
        stats["uav_retargets"] = retargets
        stats["uav_min_miss_km"] = round(uav.get("min_miss", 0), 2)
        stats["fixed_point_acquired"] = naive["acquired"][11:16] if naive["acquired"] else None
        stats["fixed_point_min_miss_km"] = round(naive["min_miss"], 2) if naive["min_miss"] < 1e8 else None

    def dump(name, obj):
        with open(os.path.join(out, name), "w") as fh:
            json.dump(obj, fh, separators=(",", ":"))

    dump("border.geojson", border_fc)
    dump("aoi.geojson", {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {
        "name": site["name"], "simulated": False}, "geometry": {"type": "Polygon", "coordinates": [aoi_ring]}}]})
    dump("posts.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": p["pos"]},
         "properties": {"id": p["id"], "tier": 2, "type": "post", "simulated": True,
                        "source": "simulated GNSS-security post"}} for p in posts]})
    dump("grid.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [[
            [c["bbox"][0], c["bbox"][1]], [c["bbox"][2], c["bbox"][1]], [c["bbox"][2], c["bbox"][3]],
            [c["bbox"][0], c["bbox"][3]], [c["bbox"][0], c["bbox"][1]]]]},
         "properties": {"id": c["id"], "prior": round(c["prior"], 2)}} for c in cells]})
    dump("t1.geojson", {"type": "FeatureCollection", "features": t1_feats})
    dump("patrols.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "LineString", "coordinates": [[round(v, 5) for v in q] for q in fr["path"]]},
         "properties": {"id": fr["id"], "label": fr["label"], "route_src": fr["route_src"], "simulated": True}} for fr in friendlies]})
    dump("context.geojson", {"type": "FeatureCollection", "properties": {"source": ctx.get("source", "")}, "features":
        [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [st_["lon"], st_["lat"]]},
          "properties": {"kind": "settlement", "name": st_["name"], "place": st_["type"], "r_km": st_["r_km"]}} for st_ in setts] +
        [{"type": "Feature", "geometry": {"type": "LineString", "coordinates": r["pts"]},
          "properties": {"kind": "road", "cls": r["cls"], "name": r["name"]}} for r in roads] +
        ([{"type": "Feature", "geometry": {"type": "LineString", "coordinates": benign["route"]},
           "properties": {"kind": "benign_route", "label": benign["label"]}}] if benign else [])})
    events.sort(key=lambda e: e["properties"]["time"])
    dump("timeline.json", {
        "meta": {"scenario": sc["name"], "site": site, "seed": sc["seed"], "start": clock.iso(t0), "end": clock.iso(t_end),
                 "step_s": sc["step_s"], "propagation": pp, "fusion": fu, "layout": layout, "mode": mode, "direction_finding": df, "stats": stats,
                 "post_fields": ["jamInd", "cn0_dbhz", "spoofDetState", "osnma", "drift_m", "rf", "bearing_deg", "bearing_sigma_deg"],
                 "actors": [{"id": a["id"], "label": a["label"], "route": a["route"]} for a in sc["actors"]]},
        "posts": [{"id": p["id"], "pos": p["pos"], "baseline": baseline[k], "road_km": round(post_road[k], 2)} for k, p in enumerate(posts)],
        "frames": frames,
        "events": events,
    })
    print(site["id"], json.dumps(stats))
    return stats


if __name__ == "__main__":
    main()
