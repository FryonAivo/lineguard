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
import zlib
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


def track_position(track, t_min):
    """Position on a time-stamped track [[lon, lat, minutes after scenario start], ...]; clamps to the ends."""
    if t_min <= track[0][2]:
        return list(track[0][:2]), False
    for a, b in zip(track, track[1:]):
        if t_min <= b[2]:
            f = (t_min - a[2]) / (b[2] - a[2]) if b[2] > a[2] else 1.0
            moving = (a[0], a[1]) != (b[0], b[1])
            return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f], moving
    return list(track[-1][:2]), False


def keyed(seed, actor_id, em, step_idx, step_s):
    """Did this emitter send a burst during this step? Deterministic per (seed, actor, emitter, step):
    a burst every period_s on average, so the chance per step is step_s / period_s (capped at 1)."""
    h = zlib.crc32(f"{seed}|{actor_id}|{em['id']}|{step_idx}".encode()) / 2 ** 32
    return h < min(1.0, step_s / em["period_s"])


def rf_rx_dbm(em, d_km, rp):
    """Received level of a handheld / phone burst: log-distance path loss for an antenna near the ground
    in forest (exponent rp["n"], assumed), plus body and foliage loss (assumed). PL0 = free space at 1 m."""
    pl0 = 20 * math.log10(4 * math.pi * em["freq_mhz"] * 1e6 / 3e8)
    n, body = em.get("n", rp["n"]), em.get("body_loss_db", rp["body_loss_db"])  # an airborne drone link: own values
    return em["eirp_dbm"] - body - pl0 - 10 * n * math.log10(max(d_km * 1000.0, 10.0))


def rf_range_km(em, rp):
    pl0 = 20 * math.log10(4 * math.pi * em["freq_mhz"] * 1e6 / 3e8)
    n, body = em.get("n", rp["n"]), em.get("body_loss_db", rp["body_loss_db"])
    return 10 ** ((em["eirp_dbm"] - body - pl0 - rp["floor_dbm"]) / (10 * n)) / 1000.0


RF_DF_SIGMA = 5.0  # bearing error of an upgraded post's steered array, 1 sigma (assumed; roadmap item)


def cross_bearings(obs):
    """Least-squares crossing point of bearing lines [(lonlat, bearing_deg), ...] in a local km frame."""
    lat0 = obs[0][0][1]
    kx, ky = km_per_deg_lon(lat0), KM_PER_DEG_LAT
    A = [[0.0, 0.0], [0.0, 0.0]]; bv = [0.0, 0.0]
    for (lon, lat), brg in obs:
        x, y = lon * kx, lat * ky
        dx, dy = math.sin(math.radians(brg)), math.cos(math.radians(brg))
        nx, ny = -dy, dx  # normal to the bearing line
        A[0][0] += nx * nx; A[0][1] += nx * ny; A[1][1] += ny * ny
        c_ = nx * x + ny * y
        bv[0] += nx * c_; bv[1] += ny * c_
    A[1][0] = A[0][1]
    det = A[0][0] * A[1][1] - A[0][1] * A[1][0]
    if abs(det) < 1e-6:
        return None
    x = (bv[0] * A[1][1] - A[0][1] * bv[1]) / det
    y = (A[0][0] * bv[1] - A[1][0] * bv[0]) / det
    return [x / kx, y / ky]


RF_DEFAULT = {"comment": "ASSUMED RF-activity model for handheld radios and phones carried at ground level in forest: log-distance path loss with exponent n = 3.5, 10 dB body and foliage loss, an SDR energy detector with a -117 dBm floor in a narrow channel, 4 dB shadowing. Values are assumptions for the demo, not measurements.",
              "n": 3.5, "body_loss_db": 10.0, "floor_dbm": -117.0, "shadow_sigma_db": 4.0, "window_min": 10}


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


GEOFENCE_KM = 1.0  # the UAV never flies closer than this to the national border (land fields)
GATE_KM = 3.0  # a fix further than this (and 4 sigma) from the track starts a new track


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

    def step(self, now_min, fix, trusted=False):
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
        # gate: a fix far outside the track's uncertainty is a different emitter (another incident):
        # start a new track instead of dragging this one across the map at hundreds of km/h
        if math.hypot(z[0] - self.x[0][0], z[1] - self.x[1][0]) > max(GATE_KM, 4 * math.sqrt((S[0][0] + S[1][1]) / 2)):
            if trusted:  # the UAV sees the target: snap the track to it, same track, never a gap
                self.x = [[z[0]], [z[1]], [self.x[2][0]], [self.x[3][0]]]
                self.P = [[r, 0, 0, 0], [0, r, 0, 0], [0, 0, 0.25, 0], [0, 0, 0, 0.25]]
                self.t, self.last_fix = now_min, now_min
                self.n = max(self.n, 2) + 1
                return
            self.x = None
            return self.step(now_min, fix)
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
                if L2 == 0:
                    continue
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
    # ROADMAP (simulated): a few posts in the highest-prior cells get an electronically steered antenna array
    # that gives a bearing to an RF burst (assumed 5 deg, 1 sigma), so one or two posts can cross-fix a radio
    up_n = sc.get("df_upgrade", {}).get("posts", 4)
    hot = [c for c in cells if c["prior"] >= 0.5]  # the T1 corridor cells
    near_hot = lambda p: min((dist_km(c["c"], p) for c in hot), default=99)
    for p in sorted(posts, key=lambda p: near_hot(p["pos"]))[:up_n]:
        if near_hot(p["pos"]) <= 3.0:
            p["df_upgrade"] = True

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
    rfp = {**RF_DEFAULT, **sc.get("rf_propagation", {})}
    rng_rf = random.Random(sc["seed"] + 7)
    rf_hist = []         # (time, lonlat of the RF fix, set of bands heard) for the RF fusion window
    last_rf_ev = {}      # post id -> time of its last rf_activity event
    # --- Blue Border (existing system, sea fields): its radar, AIS and EO/IR feed the core through a demo
    # connector. Posts are NOTIONAL positions along the coast; ranges are the stated spec / assumptions.
    bbc = sc.get("blue_border")
    geofence_line = []
    for i_ in range(121):  # the do-not-cross line, GEOFENCE_KM inside the border
        tt_ = pc["t_from"] + (pc["t_to"] - pc["t_from"]) * i_ / 120
        e_ = edge.at(tt_)
        if e_ is not None:
            q_ = edge.inward(edge.pt(tt_, e_), GEOFENCE_KM)
            geofence_line.append([round(q_[0], 5), round(q_[1], 5)])
    bb_posts, bb = [], {"first": None, "last_ev": None, "ais_ev": False, "eoir_ev": False, "landed": False, "phase": None}
    if bbc:
        bb_posts = [{"id": q_["id"], "name": q_["name"], "pos": [q_["lon"], q_["lat"]]} for q_ in bbc["posts"]]
        sea_of = __import__("roadnet").sea_test(site["id"])
    score = {}      # cell id -> score
    state = {}      # cell id -> NONE/WATCH/CUE/CONFIRMED/CLEARED
    locked = {}     # cell id -> locked state (CUE until T3, CONFIRMED after)
    taskings = []   # pending T3
    tasked_cells = set()
    tracker = Tracker()
    tracks_xy = [[to_xy(p) for p in ch["line"]] for ch in sc["t1_changes"]]
    try:  # the whole field's ways once (every tracked jammer, not only the scripted actors' corridors)
        import route_actors
        _r = json.load(open(os.path.join(OUT, site["id"], "aoi.geojson")))
        _r = (_r["features"][0]["geometry"] if "features" in _r else _r.get("geometry", _r))["coordinates"][0]
        route_actors.fetch((min(p[0] for p in _r), min(p[1] for p in _r), max(p[0] for p in _r), max(p[1] for p in _r)), f"{site['id']}_field_v2")
    except SystemExit:
        print("  field road network unavailable; using the actor corridors only")
    import roadnet
    sea_test = roadnet.sea_test(site["id"])

    # ---- Road-network tracker for the DRAWN vehicle. The Kalman filter (or the UAV fix) gives a position
    # estimate every step; the drawn vehicle is a point ON the network (OSM ways, documented illegal channels,
    # S2-detected tracks) that moves along it, at most VMAX per step, to the reachable point nearest the
    # estimate. So it never leaves the ways, never jumps across forest and never freezes while the estimate
    # moves. The way it drove is emitted as "via" so the map animates along it between samples.
    # the SAME network the scenario routes were built on (roadnet.py), here in km coordinates
    _ll_net = roadnet.build(site["id"])
    _xy = {n: tuple(round(c, 5) for c in to_xy(n)) for n in _ll_net}
    NET = {_xy[u]: {_xy[v]: L for v, (L, _k) in nb.items()} for u, nb in _ll_net.items()}
    del _ll_net, _xy
    comp, comp_size = {}, {}  # connected pieces of the network; the drawn vehicle is placed on big ones only
    for n0 in NET:
        if n0 in comp:
            continue
        stack, members = [n0], []
        comp[n0] = n0
        while stack:
            u = stack.pop(); members.append(u)
            for v in NET[u]:
                if v not in comp:
                    comp[v] = n0; stack.append(v)
        comp_size[n0] = len(members)
    edge_grid = {}  # 0.5 km cells -> edges (u, v), for locating a point on the network
    for u in NET:
        for v in NET[u]:
            if u < v:
                n_ = max(1, int(math.dist(u, v) / 0.5))
                for q in range(n_ + 1):
                    x_, y_ = u[0] + (v[0] - u[0]) * q / n_, u[1] + (v[1] - u[1]) * q / n_
                    edge_grid.setdefault((int(x_ // 0.5), int(y_ // 0.5)), set()).add((u, v))

    def proj(p, u, v):
        dx, dy = v[0] - u[0], v[1] - u[1]; L2 = dx * dx + dy * dy
        f_ = max(0.0, min(1.0, ((p[0] - u[0]) * dx + (p[1] - u[1]) * dy) / L2)) if L2 else 0.0
        return (u[0] + f_ * dx, u[1] + f_ * dy)

    def net_locate(p, within=1.5):
        """Nearest point on the network to p (within `within` km): (point, (u, v)) or None."""
        gx, gy, r = int(p[0] // 0.5), int(p[1] // 0.5), int(within // 0.5) + 1
        best = None
        for i in range(-r, r + 1):
            for j in range(-r, r + 1):
                for u, v in edge_grid.get((gx + i, gy + j), ()):
                    if comp_size[comp[u]] < 100:  # isolated stubs: the vehicle could not drive on from there
                        continue
                    q = proj(p, u, v); d_ = math.dist(q, p)
                    if d_ <= within and (best is None or d_ < best[0]):
                        best = (d_, q, (u, v))
        return (best[1], best[2]) if best else None

    def net_step(state, est, reach):
        """Move the drawn point along the network, at most `reach` km, to the reachable point nearest `est`.
        Returns (new state, path driven as xy points)."""
        p0, (u0, v0) = state
        best = (math.dist(p0, est), 0.0, p0, (u0, v0), [p0])  # staying put is always allowed
        # along the current edge
        q = proj(est, u0, v0)
        if math.dist(p0, q) <= reach:
            best = min(best, (math.dist(q, est), math.dist(p0, q), q, (u0, v0), [p0, q]), key=lambda b_: (b_[0], b_[1]))
        dist_, prev_, pq = {}, {}, []
        for n_ in (u0, v0):
            d_ = math.dist(p0, n_)
            if d_ <= reach:
                dist_[n_] = d_; heapq.heappush(pq, (d_, n_))
        while pq:
            d_, u = heapq.heappop(pq)
            if d_ > dist_.get(u, 1e9):
                continue
            for v, w in NET.get(u, {}).items():
                # the best point on edge u-v that is still within reach
                q = proj(est, u, v); dq = math.dist(u, q)
                if d_ + dq > reach:
                    f_ = (reach - d_) / w if w else 0
                    q = (u[0] + (v[0] - u[0]) * f_, u[1] + (v[1] - u[1]) * f_); dq = reach - d_
                cand = (math.dist(q, est), d_ + dq)
                if cand < best[:2]:
                    chain_ = [u]
                    while chain_[-1] in prev_:
                        chain_.append(prev_[chain_[-1]])
                    best = (cand[0], cand[1], q, (u, v), [p0] + chain_[::-1] + [q])
                nd = d_ + w
                if nd <= reach and nd < dist_.get(v, 1e9):
                    dist_[v], prev_[v] = nd, u; heapq.heappush(pq, (nd, v))
        return (best[2], best[3]), best[4]

    def net_walk(state, heading, km_):
        """Follow the network ahead for km_ (straightest way at each junction): the predicted path."""
        p0, (u0, v0) = state
        hx, hy = math.sin(heading), math.cos(heading)
        u = max((u0, v0), key=lambda n_: (n_[0] - p0[0]) * hx + (n_[1] - p0[1]) * hy)
        pts_, left, cur, prev_n = [p0], km_, p0, None
        for _ in range(500):
            step = math.dist(cur, u)
            if step >= left:
                f_ = left / step if step else 0
                pts_.append((cur[0] + (u[0] - cur[0]) * f_, cur[1] + (u[1] - cur[1]) * f_)); return pts_
            left -= step; pts_.append(u)
            if step > 1e-9:
                hx, hy = (u[0] - cur[0]) / step, (u[1] - cur[1]) / step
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
    VMAX_KMPM = 100 / 60  # the drawn vehicle never moves faster than 100 km/h along the ways
    drawn = {"state": None, "gen": None, "stuck": 0}

    def net_route(a_xy, b_xy):
        """Shortest way on the network from a to b (km frame); None if either is off the network."""
        la, lb = net_locate(a_xy, 2.0), net_locate(b_xy, 2.0) or net_locate(b_xy, 15.0)  # a target at sea: the nearest shore road
        if not la or not lb:
            return None
        (pa, (ua, va)), (pb, (ub, vb)) = la, lb
        dist_, prev_, pq = {}, {}, []
        for n_ in (ua, va):
            dist_[n_] = math.dist(pa, n_); heapq.heappush(pq, (dist_[n_], n_))
        goal = {ub, vb}
        end_ = None
        while pq:
            d_, u = heapq.heappop(pq)
            if d_ > dist_.get(u, 1e9):
                continue
            if u in goal:
                end_ = u; break
            for v, w in NET.get(u, {}).items():
                if d_ + w < dist_.get(v, 1e9):
                    dist_[v], prev_[v] = d_ + w, u; heapq.heappush(pq, (d_ + w, v))
        if end_ is None:
            return None
        ch = [end_]
        while ch[-1] in prev_:
            ch.append(prev_[ch[-1]])
        return [pa] + ch[::-1] + [pb]
    patrol = None  # the interception: dispatched after CONFIRMED (simulated)
    stopped = {}   # actor id -> position where the patrol stopped it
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
        step_idx = int((t - t0).total_seconds() // sc["step_s"])
        t_rel = (t - t0).total_seconds() / 60
        for a in sc["actors"]:
            if a["id"] in stopped:  # stopped by the patrol: stays put, emitters off
                pos, moving = list(stopped[a["id"]]), False
                actors_now.append({"id": a["id"], "lon": round(pos[0], 5), "lat": round(pos[1], 5), "jam": False, "spoof": False, "rf": False,
                                   "kind": a.get("kind", "vehicle"), "stopped": True})
                continue
            if a.get("track"):  # time-stamped track (walk, wait, drive): visible from its first to its last point
                pos, moving = track_position(a["track"], t_rel)
                visible = a["track"][0][2] - 2 <= t_rel <= a["track"][-1][2] + a.get("linger_min", 0)
            else:
                pos, moving = route_position(a["route"], a["speed_kmh"], (t - clock.at(a["depart"])).total_seconds())
                visible = t >= clock.at(a["depart"]) - timedelta(minutes=2) and (
                    t <= clock.at((a.get("jammer") or {}).get("off", sc["end"])) + timedelta(minutes=5))
            j_on = active(a.get("jammer"), t, clock)
            s_on = active(a.get("spoofer"), t, clock)
            ems = [em for em in a.get("emitters", []) if active(em, t, clock) and keyed(sc["seed"], a["id"], em, step_idx, sc["step_s"])]
            if visible:
                actors_now.append({"id": a["id"], "lon": round(pos[0], 5), "lat": round(pos[1], 5),
                                   "jam": j_on, "spoof": s_on, "rf": bool(ems), "kind": a.get("kind", "vehicle")})
            if j_on:
                jam_src.append((pos, a["jammer"]["eirp_dbm"]))
            if s_on:
                spoof_src.append((pos, a["spoofer"]))
            for em in ems:
                rf_src.append((pos, em, a["id"]))

        readings, dets, rf_dets = [], [], []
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
            # RF activity: the strongest burst this post heard in this step (SDR energy detector, assumed floor)
            rf_dbm, rf_em = None, None
            for pos, em, aid in rf_src:
                r_ = rf_rx_dbm(em, dist_km(pos, p["pos"]), rfp) + rng_rf.gauss(0, rfp["shadow_sigma_db"])
                if r_ >= rfp["floor_dbm"] and (rf_dbm is None or r_ > rf_dbm):
                    rf_dbm, rf_em = r_, em
            rf = rf_dbm is not None
            rf_brg = None
            if rf and p.get("df_upgrade"):
                src_ = max(rf_src, key=lambda s_: rf_rx_dbm(s_[1], dist_km(s_[0], p["pos"]), rfp))[0]
                rf_brg = round((bearing_deg(p["pos"], src_) + rng_rf.gauss(0, RF_DF_SIGMA)) % 360, 1)
            if rf:
                rf_dets.append((p["pos"], rf_dbm, rf_em["band"], rf_brg, rf_em.get("uas", False)))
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
            if brg is None and rf_brg is not None:  # no jamming bearing: show the array's RF bearing instead
                brg, sig = rf_brg, RF_DF_SIGMA
            readings.append([ji, round(cn0, 1), 2 if spoofed else 1, osnma, drift, round(rf_dbm) if rf else 0, brg, sig])

            base_k = baseline[k][t.hour]
            dev = max(0, ji - base_k)  # (1) alert on deviation from the learned normal for this hour
            if ji >= 40 and dev < 40 and not bbc and not mit_state.get(("base", k)) and mit_state.get("base_n", 0) < 3:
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
            if rf and not rf_em.get("uas") and (t - last_rf_ev.get(p["id"], t0 - timedelta(hours=1))) >= timedelta(minutes=5):
                last_rf_ev[p["id"]] = t
                ev(2, "rf_activity", t, 0.5, f"post {p['id']}", {"type": "Point", "coordinates": p["pos"]},
                   {"post": p["id"], "band": rf_em["band"], "label": rf_em["label"], "rx_dbm": round(rf_dbm),
                    "note": "burst on a band that is near silent here at night (simulated)"})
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

        # RF fix (no jamming fix this step): power-weighted centre of the posts that heard a burst, with a wide
        # circle: a handheld is heard only ~1 km away, so one or two posts hear it and the fix is rough
        rf_fix = None
        if rf_dets and not loc:
            # group the hearing posts into separate sources: posts further apart than twice the longest
            # detection range cannot have heard the same emitter
            rmax = max((rf_range_km(em, rfp) for _, em, _ in rf_src), default=1.0)
            clusters = []
            for d in sorted(rf_dets, key=lambda d: -d[1]):
                cl = next((c for c in clusters if dist_km(c[0][0], d[0]) <= 2 * rmax * 1.7), None)
                (cl.append(d) if cl else clusters.append([d]))
            fixes = []
            for cl in clusters:
                w = [dbm_to_mw(d[1]) for d in cl]
                c_ = [sum(d[0][0] * wi for d, wi in zip(cl, w)) / sum(w), sum(d[0][1] * wi for d, wi in zip(cl, w)) / sum(w)]
                r_ = max(rf_range_km(em, rfp) for _, em, _ in rf_src) if rf_src else 1.0
                r_ = round(max(0.6, r_ / math.sqrt(len(cl))), 2)
                fx = {"lon": round(c_[0], 5), "lat": round(c_[1], 5), "a_km": r_, "b_km": r_, "angle_deg": 0.0,
                      "n_posts": len(cl), "eirp_est_dbm": None, "kind": "uas" if any(d[4] for d in cl) else "rf",
                      "bands": sorted({d[2] for d in cl}), "dbm": max(d[1] for d in cl), "method": "power-weighted centre (rough)"}
                brs = [(d[0], d[3]) for d in cl if d[3] is not None]
                if len(brs) >= 2:  # two array bearings cross: a tight fix
                    xp = cross_bearings(brs)
                    if xp and min(dist_km(xp, d[0]) for d in cl) <= 2 * r_ + 1:
                        fx.update({"lon": round(xp[0], 5), "lat": round(xp[1], 5), "a_km": 0.35, "b_km": 0.35,
                                   "method": "crossed bearings from upgraded posts (roadmap)"})
                elif len(brs) == 1:  # one bearing: the fix is a narrow ellipse d_al it
                    (q, brg) = brs[0]
                    kx_, ky_ = km_per_deg_lon(q[1]), KM_PER_DEG_LAT
                    ux, uy = math.sin(math.radians(brg)), math.cos(math.radians(brg))
                    d_al = max(0.3, ((c_[0] - q[0]) * kx_ * ux + (c_[1] - q[1]) * ky_ * uy))
                    d_al = min(d_al, r_)
                    pt = [q[0] + ux * d_al / kx_, q[1] + uy * d_al / ky_]
                    fx.update({"lon": round(pt[0], 5), "lat": round(pt[1], 5), "a_km": round(max(0.5, r_ * 0.6), 2),
                               "b_km": round(max(0.25, d_al * math.tan(math.radians(2 * RF_DF_SIGMA))), 2),
                               "angle_deg": round(90 - brg, 1), "method": "one array bearing plus signal level (roadmap)"})
                if rf_src:
                    truth = min(rf_src, key=lambda s_: dist_km(s_[0], [fx["lon"], fx["lat"]]))[0]
                    fx["err_km"] = round(dist_km(truth, [fx["lon"], fx["lat"]]), 2)
                    fx["area_km2"] = round(math.pi * fx["a_km"] * fx["b_km"], 2)
                fixes.append(fx)
            for fx in fixes:
                if fx["kind"] == "uas":
                    if (t - mit_state.get("uas_ev", t0 - timedelta(hours=1))) >= timedelta(minutes=5):
                        mit_state["uas_ev"] = t
                        ev(2, "uas", t, 0.6, "post RF receiver (simulated)", {"type": "Point", "coordinates": [fx["lon"], fx["lat"]]},
                           {"label": "Drone control/video link", "band": ", ".join(fx["bands"]), "n_posts": fx["n_posts"], "method": fx["method"],
                            "note": "Same post receivers, same RF detector: a small drone's control and video link near the line (ROADMAP item, simulated event)."})
                    continue
                rf_hist.append((t, [fx["lon"], fx["lat"]], set(fx["bands"]), len(fixes)))
            land = [fx for fx in fixes if fx["kind"] != "uas"]
            rf_fix = max(land or fixes, key=lambda fx: (fx["n_posts"], fx["dbm"]))
            rf_fix.pop("dbm", None)
            if len(fixes) > 1:
                rf_fix["other_sources"] = [[fx["lon"], fx["lat"]] for fx in fixes if fx is not rf_fix]
            loc = rf_fix
        rf_hist[:] = [h for h in rf_hist if t - h[0] <= timedelta(minutes=rfp["window_min"])]
        bb_fix = None
        if bbc and bb_posts:
            boats = [a_ for a_ in actors_now if a_.get("kind") != "uas" and sea_of([a_["lon"], a_["lat"]])]
            rr = bbc["radar_small_nm"] * 1.852
            for a_ in boats:
                ap = [a_["lon"], a_["lat"]]
                near_p = min(bb_posts, key=lambda q: dist_km(q["pos"], ap))
                dkm = dist_km(near_p["pos"], ap)
                if dkm > rr:
                    continue
                prev_ = bb.get("prev")
                kt = round(dist_km(prev_, ap) / (sc["step_s"] / 3600) / 1.852, 1) if prev_ else None
                bb["prev"] = ap
                bb_fix = {"sensor": near_p["id"], "sensor_name": near_p["name"], "sensor_pos": near_p["pos"],
                          "lon": round(ap[0] + rng.gauss(0, 0.0006), 5), "lat": round(ap[1] + rng.gauss(0, 0.0004), 5),
                          "a_km": 0.15, "b_km": 0.15, "angle_deg": 0.0, "n_posts": 1, "eirp_est_dbm": None, "kind": "bb",
                          "method": f"Blue Border radar ({near_p['id']} {near_p['name']})", "bands": []}
                if bb["first"] is None:
                    bb["first"] = t
                if bb["last_ev"] is None or (t - bb["last_ev"]) >= timedelta(minutes=10):
                    bb["last_ev"] = t
                    ev(2, "bb_radar", t, 0.6, "Blue Border (mock)", {"type": "Point", "coordinates": [bb_fix["lon"], bb_fix["lat"]]},
                       {"post": near_p["id"], "post_name": near_p["name"], "speed_kt": kt, "range_km": round(dkm, 1), "ais": "dark",
                        "label": f"Blue Border radar track: small craft{f', {kt:.0f} kt' if kt else ''}, AIS dark",
                        "note": "Existing system feed via the Blue Border connector (simulated contact)"})
                if not bb["ais_ev"] and t - bb["first"] >= timedelta(minutes=bbc["ais_gap_min"]):
                    bb["ais_ev"] = True
                    ev(2, "bb_ais_gap", t, 0.6, "Blue Border (mock)", {"type": "Point", "coordinates": [bb_fix["lon"], bb_fix["lat"]]},
                       {"minutes": bbc["ais_gap_min"], "label": f"AIS gap: no identity for the radar track, {bbc['ais_gap_min']} min"})
                if not bb["eoir_ev"] and dkm <= bbc["eoir_km"]:
                    bb["eoir_ev"] = True
                    ev(2, "bb_eoir", t, 0.8, "Blue Border (mock)", {"type": "Point", "coordinates": [bb_fix["lon"], bb_fix["lat"]]},
                       {"post": near_p["id"], "post_name": near_p["name"], "label": f"Blue Border EO/IR cue: {near_p['id']} {near_p['name']}, thermal: small craft with people aboard"})
            if bb_fix and not loc:
                loc = bb_fix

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
        if loc and not loc.get("kind"):  # blue-force matching is about jammers, not radio fixes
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
        rf_info = None
        if not strong and rf_fix and rf_fix["kind"] != "uas":
            # RF evidence: persistence (bursts heard near this fix in the last window_min, where the band is
            # near silent at night) and coordination (two kinds of emitter, e.g. a radio and a phone, or two
            # parties converging). One burst alone stays low; persistent and coordinated activity in a T1
            # corridor reaches CUE.
            rmax = max((rf_range_km(em, rfp) for _, em, _ in rf_src), default=1.0)
            sep = 2 * rmax * 1.7  # further apart than one emitter can be heard from, even with +2 sigma shadowing
            near_h = [h for h in rf_hist if dist_km(h[1], [rf_fix["lon"], rf_fix["lat"]]) <= 3 * sep]
            mine = [h for h in near_h if dist_km(h[1], [rf_fix["lon"], rf_fix["lat"]]) <= 3.0]
            n_b = len(mine)
            bands = set().union(*(h[2] for h in mine)) if mine else set()
            # two parties: the band is keyed from two places too far apart for one emitter (a conversation)
            two_places = any(dist_km(h[1], g[1]) > sep for h in mine for g in near_h)
            strength = min(1.0, 0.3 + 0.1 * n_b)
            # coordination: a two-way exchange (>= 8 bursts in the window), two kinds of emitter (radio and
            # phone), or the band keyed from two places too far apart for one emitter
            talk = n_b >= 8
            agree = 1.0 if (len(bands) >= 2 or two_places or talk) else 0.45
            strong = [d for d in rf_dets]  # the posts that heard it
            rf_info = {"bursts": n_b, "bands": sorted(bands), "window_min": rfp["window_min"], "two_places": two_places, "exchange": talk}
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
            if rf_info:
                move, move_f = ("RF activity: settlement mask only (a pickup at a road is the pattern)", 1.0)
            elif (rd <= mit.get("road_km", 0.6) or sm) and aligned and ed > mit.get("border_km", 3.0):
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
            if uav and st_prev and not stopped and dist_km(to_ll(st_prev["xy"]), lp) <= 2.0:  # once the target is held, no exemption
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
                   {"kind": "context", "note": f"{'RF source' if rf_info else 'Jammer'} {' and '.join(why)}: score {raw_best:.2f} -> {raw_best * ctx_f:.2f}, kept below Watch. Still logged."})
            if not ctx_f < 1:
                mit_state.pop("ctx", None)
            for c in cells:
                if in_ellipse(c["c"], loc):
                    s = strength * agree * (0.3 + 0.7 * c["prior"]) * ctx_f
                    if s > score.get(c["id"], 0):
                        score[c["id"]] = s
        if bbc and bb_fix and bb["first"] is not None:
            # Blue Border chain into the core: radar track (0.5) + AIS gap (0.2) + EO/IR (0.3) = strength; the
            # landing cells (land cells nearest the boat) take it, weighted by their T1 prior
            s_bb = 0.5 + (0.2 if bb["ais_ev"] else 0) + (0.3 if bb["eoir_ev"] else 0)
            ag_bb = 1.0 if (bb["eoir_ev"] and bb["ais_ev"]) else 0.6  # camera and AIS gap both confirm the radar contact
            bp = [bb_fix["lon"], bb_fix["lat"]]
            land_c = sorted(cells, key=lambda c: dist_km(c["c"], bp))[:4]
            for c in land_c:
                s = s_bb * ag_bb * (0.3 + 0.7 * c["prior"])
                if s > score.get(c["id"], 0):
                    score[c["id"]] = s
            rf_info = rf_info or None
            bb["chain"] = [k for k, on in (("radar track", True), ("AIS gap", bb["ais_ev"]), ("EO/IR cue", bb["eoir_ev"])) if on]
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
            ev(2, "localisation", t, min(0.9, 0.3 + 0.15 * loc["n_posts"]), ("fusion: Blue Border radar track (mock)" if loc.get("kind") == "bb" else "fusion: RF fix" if loc.get("kind") else "fusion: RSSI least-squares"),
               {"type": "Polygon", "coordinates": [ellipse_polygon(loc)]},
               {"n_posts": loc["n_posts"], "a_km": loc["a_km"], "b_km": loc["b_km"],
                "eirp_est_dbm": loc["eirp_est_dbm"], "note": "rough estimate",
                **({"kind": loc["kind"], "method": loc.get("method"), "bands": loc.get("bands")} if loc.get("kind") else {})})
            last_loc_ev = t

        now_min = (t - t0).total_seconds() / 60
        # measurement source: UAV visual track once locked, ground-post fix otherwise
        source, meas = "posts", (None if loc and (loc.get("friendly") or loc.get("kind") == "uas") else loc)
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
            truth_now = next((a for a in actors_now if a["id"] == uav["truth"]), None)
            if truth_now is None:
                ho = next((a_.get("handoff") for a_ in sc["actors"] if a_["id"] == uav["truth"]), None)
                truth_now = next((a for a in actors_now if a["id"] == ho), None) if ho else None
            truth_now = truth_now or uav.get("last_truth")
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
        if uav and uav.get("acquired") and not uav.get("rtb") and source != "uav" and meas is not None:
            # the UAV has had eyes on this target: while it reacquires, only a nearby fix of the same kind may
            # update the track (another incident's fix must not drag it away)
            lf_ = uav.get("last_uav_fix")
            if (meas.get("kind") != uav.get("fix_kind")) or (lf_ and dist_km([meas["lon"], meas["lat"]], lf_) > 2.0):
                meas, source = None, "posts"
        if source == "uav" and meas:
            uav["last_uav_fix"] = [meas["lon"], meas["lat"]]
        tracker.step(now_min, meas, trusted=(source == "uav"))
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
            # at sea = seaward of the (coarse, +/- 0.5 km) coastline AND no way within 300 m
            at_sea = sea_test(to_ll(dxy)) and net_locate(dxy, 0.3) is None
            sxy, via = None, None
            if NET and not at_sea:
                stt = drawn["state"]
                reach = VMAX_KMPM * sc["step_s"] / 60 + 0.2
                same = stt is not None and (drawn["gen"] == st["gen"] or math.dist(stt[0], dxy) <= 3.0)  # a restarted track nearby is the same target
                if same and source == "uav" and math.dist(stt[0], dxy) > 1.0:
                    same = False  # the UAV sees the target somewhere else: its fix wins, re-place there
                if same:
                    # normally one step's reach; when the network near the estimate is cut off, search further along
                    # the ways (never jump across forest while a way leads there)
                    r_ = reach if drawn["stuck"] < 2 else 4.0
                    stt, pth = net_step(stt, dxy, r_)
                    if len(pth) > 1 and math.dist(pth[0], pth[-1]) > 1e-6:
                        via = [to_ll(q) for q in pth]
                    moved = sum(math.dist(p_, q_) for p_, q_ in zip(pth, pth[1:]))
                    drawn["stuck"] = drawn["stuck"] + 1 if moved < 0.02 and math.dist(stt[0], dxy) > 0.6 else 0
                    if drawn["stuck"] >= 4:  # no way leads there at all: re-place once
                        loc_ = net_locate(dxy)
                        stt, drawn["stuck"], via = ((loc_[0], loc_[1]) if loc_ else stt), 0, None
                else:  # another incident far away: place it afresh on the network
                    drawn["stuck"] = 0
                    loc_ = net_locate(dxy)
                    stt = (loc_[0], loc_[1]) if loc_ else None
                drawn["state"], drawn["gen"] = stt, st["gen"]
                if stt is not None:
                    sxy = stt[0]
                    spd = math.hypot(*st["v"])  # km/min
                    walk = net_walk(stt, math.atan2(st["v"][0], st["v"][1]), spd * 15) if spd > 0.05 else [sxy]
                    path = [to_ll(along(walk, spd * tau)) for tau in range(0, 16)]
                    for q in preds:
                        q["pos"] = path[q["t_min"]]; q["how"] = "road"
            else:
                drawn["state"] = None
            phase = None
            if bbc and bb.get("gen") != st["gen"]:
                bb["gen"], bb["vehicle"], bb["fast"] = st["gen"], False, 0
            if bbc:  # target phase from what the sensors see: at sea, just landed, on foot, in a vehicle
                if at_sea:
                    phase, bb["was_sea"] = "Boat inbound", True
                else:
                    if bb.get("was_sea") and not bb["landed"]:
                        bb["landed"] = t
                        lp_ = to_ll(sxy or dxy)
                        nm = min(ctx["settlements"], key=lambda s_: dist_km([s_["lon"], s_["lat"]], lp_), default=None)
                        place = f"near {nm['name']}" if nm and dist_km([nm['lon'], nm['lat']], lp_) <= 8 else "on the coast"
                        bb["place"] = place
                        ev(2, "bb_landing", t, 0.8, "fusion", {"type": "Point", "coordinates": [round(v, 5) for v in lp_]},
                           {"label": f"Beach landing {place}", "place": place})
                    spd_ = math.hypot(*st["v"]) * 60
                    in_landing = bb["landed"] and t - bb["landed"] <= timedelta(minutes=6)
                    bb["fast"] = bb.get("fast", 0) + 1 if (spd_ > 25 and not in_landing) else 0
                    if bb["fast"] >= 3:
                        bb["vehicle"] = True  # sticky: once it drives off at road speed it is the pickup vehicle
                    phase = ("Beach landing" if bb["landed"] and t - bb["landed"] <= timedelta(minutes=6)
                             else "Pickup vehicle" if bb.get("vehicle") else "On foot")
            track_out = {"pos": to_ll(sxy or dxy), **({"phase": phase} if phase else {}), "speed_kmh": round(math.hypot(*st["v"]) * 60, 1),
                         "heading_deg": round(math.degrees(math.atan2(st["v"][0], st["v"][1])) % 360),
                         "sigma_km": round(st["sp"], 2), "pred": preds, "path": path, "fixes": st["n"],
                         "source": source if meas else "coasting", **({"via": [[round(x, 5), round(y, 5)] for x, y in via]} if via else {}), **({"matched": True} if sxy is not None else {})}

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
                    "reason": (f"Radio and phone activity at night where the bands are near silent: {rf_info['bursts']} bursts in {rf_info['window_min']} min ({', '.join(rf_info['bands'])}), "
                               f"heard by {len(strong)} post(s), inside a T1 known-corridor cell (prior {max(c['prior'] for c in new_cue):.2f}); score {maxs:.2f} >= CUE {fu['cue']}"
                               if rf_info else
                               f"GNSS jamming seen by {len(strong)} posts (max jamInd {int(strength * 255)}) inside a T1 known-corridor cell (prior {max(c['prior'] for c in new_cue):.2f}); score {maxs:.2f} >= CUE {fu['cue']}"),
                    "asset": dr["label"] if chosen == "drone" else t3["satellite"]["label"],
                    **({"reason": f"Lineguard fusion of the Blue Border chain ({' + '.join(bb.get('chain', []))}){' + RF' if rf_dets else ''} at the coast inside a T1 known-corridor cell (prior {max(c['prior'] for c in new_cue):.2f}); score {maxs:.2f} >= CUE {fu['cue']}",
                        "responders": [{**r_, "eta_min": round(dist_km(r_["base"], aoi_c) / r_["kmh"] * 60 * (1.3 if r_["kind"] == "car" else 1.0))} for r_ in bbc["responders"]],
                        "responder_note": "Tasked at the CUE, while the boat is still at sea: the early radar + camera + AIS-gap cue is what buys a patrol the time to reach the beach. Primary responder from the existing Blue Border / Border Police assets (MOCK); the UAV verifies. ETAs from assumed bases and speeds (road distance ~1.3x straight line)"}
                       if bbc and bb.get("chain") else {}),
                    "time_to_eyes_min": round(tte),
                    "time_to_eyes_note": "from assumed base, launch time and cruise speed (not sourced)"}
            if chosen == "drone":
                # the target the UAV is sent for: the emitter / radar contact nearest the tasking area
                truth_actor = min((a for a in actors_now if a.get("kind") != "uas" and (a["jam"] or a["rf"] or dist_km([a["lon"], a["lat"]], aoi_c) <= 5)),
                                  key=lambda a: dist_km([a["lon"], a["lat"]], aoi_c), default=None)
                ready = now_min + dr["launch_min"]
                kmpm = dr["cruise_kmh"] / 60
                base_xy = to_xy(dr["base"])
                uav = {"xy": base_xy, "ready": ready, "kmpm": kmpm, "task": card["id"], "acquired": None,
                       "gen": st["gen"] if st else None, "detect_km": dr["detect_radius_km"], "operator_min": dr["operator_confirm_min"],
                       "geo_sigma_km": dr["geolocation_sigma_m"] / 1000, "lock_loss": dr.get("lock_loss"),
                       "payload": dr["payload"],
                       "truth": truth_actor["id"] if truth_actor else None, "fp_km": dr["camera_footprint_m"] / 1000,
                       "base_xy": list(base_xy), "release": dr.get("release"), "endurance_min": dr.get("endurance_min", 90),
                       "reserve_pct": dr.get("reserve_pct", 20), "fix_kind": (loc or {}).get("kind")}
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
            if card.get("responders"):
                ev(3, "bb_fusion", t, round(maxs, 2), "Lineguard fusion", {"type": "Point", "coordinates": card["aoi_center"]},
                   {"label": f"Lineguard fusion: {' + '.join(bb.get('chain', []))}{' + RF' if rf_dets else ''} = CUE"})
                pr_ = min(card["responders"], key=lambda r_: r_["eta_min"])
                ev(3, "bb_task", t, 0.9, "Blue Border (mock)", {"type": "Point", "coordinates": pr_["base"]},
                   {"label": f"Tasking: {pr_['label'].replace(' (MOCK)', '').replace(', MOCK', '')}, ETA {pr_['eta_min']} min; UAV to verify", "responder": pr_["id"]})
                # at sea the primary responder goes at the CUE, not after confirmation: the early cue is what gives it time
                patrol = {"resp": pr_, "xy": to_xy(pr_["base"]), "path": [], "replan": None, "dispatched": t, "on_scene": None,
                          "handover": None, "kmpm": pr_["kmh"] / 60, "task": card["id"]}
                ev(3, "patrol", t, 0.9, "tasking (simulated)", {"type": "Point", "coordinates": pr_["base"]},
                   {"stage": "dispatched", "label": f"{pr_['label'].replace(' (MOCK)', '').replace(', MOCK', '')} dispatched at the CUE", "responder": pr_["id"]})
            ev(3, "tasking", t, round(maxs, 2), "fusion", {"type": "Polygon", "coordinates": [card["aoi"]]}, card)

        uav_out = naive_out = None
        if uav:
            dt = sc["step_s"] / 60
            truth = next((a for a in actors_now if a["id"] == uav["truth"]), None)
            if truth is None:
                ho = next((a_.get("handoff") for a_ in sc["actors"] if a_["id"] == uav["truth"]), None)
                nxt = next((a for a in actors_now if a["id"] == ho), None) if ho else None
                if nxt:  # the group boarded the pickup vehicle: the UAV follows the vehicle
                    uav["truth"], truth = nxt["id"], nxt
            truth = truth or uav.get("last_truth")
            uav["last_truth"] = truth
            # Pursuit: every step the UAV re-aims at the latest fused estimate from the towers, i.e. the drawn
            # target and its predicted path along the roads: the first point of that path it can reach in time,
            # else the farthest one. A new fix moves the aim point at once.
            # (only this incident's track: a fix far from where the target was last estimated is another incident)
            # after a gap without fixes the target may have moved on: accept a fix further away (it is the
            # same incident's new location), the longer the gap the further
            gap_ = now_min - uav.get("last_fix_t", now_min)
            same_kind = (loc or {}).get("kind") == uav.get("fix_kind") if loc else True  # radio stays radio, jamming stays jamming
            mine = track_out and same_kind and (uav.get("last_est") is None or math.dist(to_xy(track_out["pos"]), uav["last_est"]) <= 4.0 + uav["kmpm"] * 2 + 0.7 * min(gap_, 10))
            fresh = mine and track_out["source"] in ("posts", "uav")  # a new fix from the towers this step
            if mine and fresh and not uav["acquired"] and not uav.get("rtb"):
                uav["last_est"] = uav["last_fix"] = to_xy(track_out["pos"])
                path_xy = [to_xy(p_) for p_ in track_out["path"]]
                uav["last_path"], uav["last_fix_t"], uav["at_fix"], uav["search_n"] = path_xy, now_min, False, 0
                lag = max(0.0, uav["ready"] - now_min)
                aim = next(((tau_, q_) for tau_, q_ in enumerate(path_xy) if math.dist(uav["xy"], q_) / uav["kmpm"] + lag <= tau_), None)
                tau, ip = aim if aim else (len(path_xy) - 1, path_xy[-1])
                # re-aim only when the new aim point really differs: small wobble in the estimate is not chased
                if not uav.get("tgt") or math.hypot(ip[0] - uav["tgt"][0], ip[1] - uav["tgt"][1]) > 0.4:
                    if uav.get("tgt"):
                        retargets += 1
                    uav["tgt"] = list(ip)
                uav["tau"], uav["r"], uav["how"] = tau, track_out["sigma_km"] * 2, "road"
            elif not uav["acquired"] and not uav.get("rtb") and uav.get("last_fix") is not None:
                # no new fix: fly to the last triangulated location; once there, search ahead along the
                # predicted road from it (where the target most likely went since)
                if not uav.get("at_fix") and math.dist(uav["xy"], uav["last_fix"]) < 0.3:
                    uav["at_fix"] = True
                if not uav.get("at_fix"):
                    uav["tgt"] = list(uav["last_fix"])
                else:
                    # expanding circle search around the last fix (the target may have stopped or turned),
                    # clipped to the geofence
                    n_ = uav["search_n"] = uav.get("search_n", 0) + 1
                    r_ = min(2.0, 0.6 + 0.1 * n_)
                    for k_ in range(8):
                        a_ = 0.9 * n_ + k_ * 0.8
                        q_ = [uav["last_fix"][0] + r_ * math.cos(a_), uav["last_fix"][1] + r_ * math.sin(a_)]
                        if bbc or edge_dist(to_ll(q_)) >= GEOFENCE_KM:
                            break
                    else:
                        q_ = list(uav["last_fix"])
                    uav["tgt"] = q_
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
                phase = "searching (thermal scan over the latest fix)"
            if now_min >= uav["ready"] and uav.get("tgt"):
                prev_xy_ = list(uav["xy"])
                dx, dy = uav["tgt"][0] - uav["xy"][0], uav["tgt"][1] - uav["xy"][1]
                d = math.hypot(dx, dy)
                stepk = uav["kmpm"] * dt
                if d <= stepk:
                    uav["xy"] = list(uav["tgt"])
                    if uav.get("rtb") and not uav.get("landed"):
                        uav["landed"], uav["landed_air"] = clock.iso(t), air_min
                else:
                    uav["xy"] = [uav["xy"][0] + dx / d * stepk, uav["xy"][1] + dy / d * stepk]
                # geofence: on a land border the UAV never goes within GEOFENCE_KM of the line or across it;
                # it holds (loiters) at the fence and the posts keep the track
                if not bbc:
                    nl_ = to_ll(uav["xy"])
                    ok_ = lambda q_: edge_dist(to_ll(q_)) >= GEOFENCE_KM  # it starts on the EU side and cannot cross without entering the 1 km band
                    if not ok_(uav["xy"]):
                        # slide along the fence: the allowed step that gets closest to the target, else hold
                        h0 = math.atan2(dy, dx)
                        cands = [[prev_xy_[0] + math.cos(h0 + a_) * stepk, prev_xy_[1] + math.sin(h0 + a_) * stepk] for a_ in
                                 [math.radians(v) for v in (30, -30, 60, -60, 90, -90, 120, -120)]]
                        cands = [q_ for q_ in cands if ok_(q_)]
                        uav["xy"] = min(cands, key=lambda q_: math.dist(q_, uav["tgt"])) if cands else prev_xy_
                        if cands and math.dist(uav["xy"], uav["tgt"]) >= math.dist(prev_xy_, uav["tgt"]):
                            uav["xy"] = prev_xy_  # no progress possible: loiter at the fence
                        if uav["xy"] == prev_xy_ and not uav.get("fenced"):
                            uav["fenced"] = True
                            ev(3, "geofence", t, 1.0, "UAV autopilot (simulated)", {"type": "Point", "coordinates": [round(v, 5) for v in to_ll(uav["xy"])]},
                               {"label": f"UAV holds at the geofence, {GEOFENCE_KM:g} km inside the border: it will not follow the target across"})
                    else:
                        uav["fenced"] = False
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
                    "finding": (bbc or {}).get("copy", {}).get("confirmed", "Operator confirmed from the auto-tracked feed: group and pickup vehicle (SIMULATED result)"),
                    "retargets": retargets, "prior_feedback": "+0.1 on confirmed cells"})
                # interception (land): a ground patrol from the UAV's base town; at sea it already left at the CUE
                resp = None if patrol else min(tk["card"]["responders"], key=lambda r_: r_["eta_min"]) if tk["card"].get("responders") else \
                    {"id": "ground-patrol", "label": f"Border Police ground patrol ({tk['card']['drone']['base_name'].replace(' (assumed base)', '')})",
                     "kind": "car", "base": tk["card"]["drone"]["base"], "kmh": 60, "note": "base and road speed ASSUMED"}
                if resp:
                    patrol = {"resp": resp, "xy": to_xy(resp["base"]), "path": [], "replan": None, "dispatched": t, "on_scene": None,
                              "handover": None, "kmpm": resp["kmh"] / 60, "task": tk["card"]["id"]}
                    ev(3, "patrol", t, 0.9, "tasking (simulated)", {"type": "Point", "coordinates": resp["base"]},
                       {"stage": "dispatched", "label": f"{resp['label'].replace(' (MOCK)', '').replace(', MOCK', '')} dispatched to intercept", "responder": resp["id"]})
                uav["release"] = None  # the UAV stays on the target until the patrol has handed over
                ev(3, "learning", t, 1.0, "learning loop (simulated)", {"type": "Point", "coordinates": to_ll(uav["xy"])},
                   {"label": "CONFIRMED", "task": tk["card"]["id"], "cells": tk["cells"],
                    "evidence": tk["card"].get("reason", ""),
                    "applied": "prior +0.1 on the confirmed cells (rule-based, today)",
                    "roadmap": "logged as a labelled example; once enough labels exist, retrain the weights of prior, persistence and post agreement. Posts learn their own night RF baseline on the device.",
                    "note": "No accuracy figure: there is no real training set yet."})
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

        patrol_out = None
        if patrol:
            # the patrol steers by the position the UAV reports (or the towers' estimate before the UAV has it), and
            # aims ahead on the target's predicted road path to intercept it rather than chase it
            here = drawn["state"][0] if drawn["state"] else (to_xy(track_out["pos"]) if track_out else None)
            tgt = here
            if track_out and here is not None and track_out.get("path"):
                path_xy = [to_xy(p_) for p_ in track_out["path"]]
                tgt = next((q_ for tau_, q_ in enumerate(path_xy) if math.dist(patrol["xy"], q_) * 1.3 / patrol["kmpm"] <= tau_), here)
            dt_ = sc["step_s"] / 60
            uav_feed = bool(track_out and track_out["source"] == "uav")
            if tgt is not None and not patrol["on_scene"]:
                if patrol["replan"] is None or t - patrol["replan"] >= timedelta(minutes=1 if uav_feed else 2) or not patrol["path"]:
                    patrol["replan"] = t
                    rt = net_route(patrol["xy"], tgt) if patrol["resp"]["kind"] == "car" else None
                    patrol["path"] = (rt or [patrol["xy"], tgt])[1:]
                left = patrol["kmpm"] * dt_
                while left > 0 and patrol["path"]:
                    nxt = patrol["path"][0]; d_ = math.dist(patrol["xy"], nxt)
                    if d_ <= left:
                        patrol["xy"] = nxt; patrol["path"].pop(0); left -= d_
                    else:
                        f_ = left / d_; patrol["xy"] = (patrol["xy"][0] + (nxt[0] - patrol["xy"][0]) * f_, patrol["xy"][1] + (nxt[1] - patrol["xy"][1]) * f_); left = 0
                if math.dist(patrol["xy"], here) <= 0.3:
                    patrol["on_scene"] = t
                    # the patrol stops the target in its tracks: the tracked actor (and the group it picked up) stays here
                    tid = (uav or {}).get("truth")
                    tgt_act = next((a_ for a_ in actors_now if a_["id"] == tid), None) or min(
                        (a_ for a_ in actors_now if a_.get("kind") != "uas"), key=lambda a_: dist_km([a_["lon"], a_["lat"]], to_ll(here)), default=None)
                    if tgt_act and dist_km([tgt_act["lon"], tgt_act["lat"]], to_ll(here)) <= 1.5:
                        stopped[tgt_act["id"]] = [tgt_act["lon"], tgt_act["lat"]]
                        for a_ in sc["actors"]:
                            if a_.get("handoff") == tgt_act["id"] or a_["id"] == tgt_act["id"]:
                                stopped.setdefault(a_["id"], [tgt_act["lon"], tgt_act["lat"]])
                    ev(3, "patrol", t, 0.95, "tasking (simulated)", {"type": "Point", "coordinates": [round(v, 5) for v in to_ll(patrol["xy"])]},
                       {"stage": "on_scene", "label": f"Patrol on scene, {round((t - patrol['dispatched']).total_seconds() / 60)} min after dispatch",
                        "minutes": round((t - patrol["dispatched"]).total_seconds() / 60)})
            if patrol["on_scene"] and not patrol["handover"] and t - patrol["on_scene"] >= timedelta(minutes=2):
                patrol["handover"] = t
                ev(3, "patrol", t, 1.0, "tasking (simulated)", {"type": "Point", "coordinates": [round(v, 5) for v in to_ll(patrol["xy"])]},
                   {"stage": "handover", "label": "Handover: the patrol has the target; UAV released"})
                ev(3, "patrol", t, 1.0, "tasking (simulated)", {"type": "Point", "coordinates": [round(v, 5) for v in to_ll(patrol["xy"])]},
                   {"stage": "resolved", "label": "RESOLVED: the target is stopped and held by the patrol"})
                if uav and not uav.get("rtb"):
                    uav["release"] = {"at": t.strftime("%H:%M"), "reason": "ground patrol on scene, incident handed over"}
            rem = sum(math.dist(p_, q_) for p_, q_ in zip([patrol["xy"]] + patrol["path"], patrol["path"])) if not patrol["on_scene"] else 0
            patrol_out = {"id": patrol["resp"]["id"], "label": patrol["resp"]["label"], "kind": patrol["resp"]["kind"],
                          "pos": [round(v, 5) for v in to_ll(patrol["xy"])], "stage": "handover" if patrol["handover"] else "on scene" if patrol["on_scene"] else "en route",
                          "eta_min": round(rem / patrol["kmpm"]) if not patrol["on_scene"] else 0, "task": patrol["task"],
                          "dispatched": clock.iso(patrol["dispatched"]), "on_scene": clock.iso(patrol["on_scene"]) if patrol["on_scene"] else None,
                          "path": [[round(v, 5) for v in to_ll(q_)] for q_ in patrol["path"][::3]] if not patrol["on_scene"] else []}
        frames.append({
            "t": clock.iso(t),
            "patrol": patrol_out,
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
        win = a.get("jammer") or (a.get("emitters") or [None])[0]
        if not win:
            continue
        on, off = clock.at(min(e["on"] for e in ([a["jammer"]] if a.get("jammer") else a["emitters"]))), clock.at(max(e["off"] for e in ([a["jammer"]] if a.get("jammer") else a["emitters"])))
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
    if bbc:  # the existing system's layer (notional positions) for the map
        dump("blueborder.json", {"mock": True, "label": bbc["label"], "posts_note": bbc.get("posts_note"), "boats": bbc.get("boats", []), "radar_large_km": round(24 * 1.852, 1), "source_note": bbc["source_note"], "radar_small_km": round(bbc["radar_small_nm"] * 1.852, 1),
                                  "eoir_km": bbc["eoir_km"], "eoir_note": bbc["eoir_note"], "posts": bb_posts,
                                  "ops_centres": bbc["ops_centres"], "responders": bbc["responders"],
                                  "connector": {"name": "Blue Border", "status": "demo connector, not a live integration",
                                                "feeds": [["Radar tracks", "ASTERIX / NMEA or the system's export (mock)"], ["AIS", "NMEA 0183 / 2000"],
                                                          ["EO/IR cameras", "ONVIF / RTSP"], ["Boat AVL / GPS", "NMEA"], ["Ops-centre link and EUROSUR export", "mock"]]}})
    dump("posts.geojson", {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": p["pos"]},
         "properties": {"id": p["id"], "tier": 2, "type": "post", "simulated": True,
                        "source": "simulated GNSS-security and RF-activity post",
                        **({"df_upgrade": True, "df_note": "ROADMAP: electronically steered array, RF bearing ~5 deg (assumed)"} if p.get("df_upgrade") else {})}} for p in posts]})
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
                 "geofence": geofence_line if not bbc else None,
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
