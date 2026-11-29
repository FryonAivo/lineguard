"""Put the scenario vehicles on real ways: route every land actor over the field's road network (roadnet.py).

The scenario routes were drawn as straight polylines, so the vehicles drove through forest. Now every
land actor drives the shared road network only, the same network the simulator's drawn-vehicle tracker uses:
OSM ways, the documented illegal crossing channels (simulated history) and the real Sentinel-2 detected
tracks, joined by short "link" connections of at most a few hundred metres where the mapping has gaps.

Behaviour
  smuggler (the main actor, and any actor slower than 40 km/h): drives the documented illegal channel that
    runs through the T1-detected change, from outside the border inwards, then leaves it at the first
    official road at least EXIT_MIN_KM inside the border (to blend in with normal traffic) and takes forest
    tracks and minor roads to the end. Channels and S2 tracks are its cheapest ways. The drawn corridor
    keeps the overall shape (a penalty for straying far from it).
  car (contrast events, 40 km/h and faster): proper roads only (no channels, S2 tracks or paths).
  boat (coast field): the drawn sea legs are kept up to the landing; from there it drives the network.
Timing: a smuggler's speed is scaled so the trip takes as long as the drawn one (the scripted events stay
on time). Scenario fields: "channel" pins a channel id, "stay_on_channel" keeps it on the channel to its end.

Writes the routes back into sim/scenarios/<field>.json (the original kept as route_drawn).
Usage: python3 sim/route_actors.py [field ...]      Data: (c) OpenStreetMap contributors, ODbL.
"""
import heapq
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

import roadnet

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.expanduser("~/.cache/lineguard/osm")
API = "https://overpass-api.de/api/interpreter"
KINDS = "path|bridleway|track|unclassified|tertiary|residential|service|secondary|primary|tertiary_link|secondary_link"
INF = float("inf")
COST = {  # relative cost per km by kind of way
    "smuggler": {"channel": 0.3, "s2": 0.4, "track": 1.0, "unclassified": 1.1, "service": 1.3, "bridleway": 1.6,
                 "tertiary": 1.6, "path": 1.8, "residential": 2.2, "secondary": 2.5, "primary": 3.5, "link": 3.0},
    "car": {"channel": INF, "s2": INF, "path": INF, "bridleway": INF, "track": 1.8, "unclassified": 1.2,
            "service": 1.5, "tertiary": 1.0, "residential": 1.3, "secondary": 0.9, "primary": 0.9, "link": 6.0},
}
EXIT_MIN_KM = 2.0     # the smuggler keeps to the channel at least this far inside the border
CORRIDOR_KM = 1.5     # deviation scale of the corridor penalty: cost x (1 + (off / CORRIDOR_KM)^2)
km = roadnet.km


def fetch(bbox, key):
    """OSM ways in bbox (w, s, e, n) via Overpass, cached."""
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, key + ".json")
    if os.path.exists(p):
        return json.load(open(p))
    w, s, e, n = bbox
    q = f'[out:json][timeout:180];way["highway"~"^({KINDS})$"]({s},{w},{n},{e});out geom;'
    for attempt in range(5):
        try:
            req = urllib.request.Request(API, data=urllib.parse.urlencode({"data": q}).encode(), headers={"User-Agent": "lineguard-c2-demo"})
            d = json.load(urllib.request.urlopen(req, timeout=240))
            json.dump(d, open(p, "w"))
            return d
        except Exception as ex:
            print("  overpass retry", attempt + 1, ex)
            time.sleep(5 * (attempt + 1))
    raise SystemExit("Overpass unreachable")


def seg_km(p, a, b):
    cosl = math.cos(math.radians(p[1]))
    ax, ay, bx, by, px, py = a[0] * cosl, a[1], b[0] * cosl, b[1], p[0] * cosl, p[1]
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    u = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2)) if L2 else 0.0
    return math.hypot(px - ax - u * dx, py - ay - u * dy) * 111.32


def border_lines(fid):
    out = []
    for f in json.load(open(os.path.join(roadnet.DATA, fid, "border.geojson")))["features"]:
        g = f["geometry"]
        for line in (g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]):
            out += list(zip(line, line[1:]))
    return out


def crosses(p, q, a, b):
    def o(u, v, w):
        return (v[0] - u[0]) * (w[1] - u[1]) - (v[1] - u[1]) * (w[0] - u[0])
    return o(p, q, a) * o(p, q, b) < 0 and o(a, b, p) * o(a, b, q) < 0


def dijkstra(NET, cost, s, targets=None, barred=frozenset()):
    """Shortest paths from s under cost(u, v, km, kind). Returns (dist, prev)."""
    dist, prev, pq = {s: 0.0}, {}, [(0.0, s)]
    left = set(targets) if targets else None
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist.get(u, INF):
            continue
        if left is not None:
            left.discard(u)
            if not left:
                break
        for v, (L, kind) in NET[u].items():
            if v in barred:
                continue
            c = cost(u, v, L, kind)
            if c == INF:
                continue
            nd = d + c
            if nd < dist.get(v, INF):
                dist[v], prev[v] = nd, u
                heapq.heappush(pq, (nd, v))
    return dist, prev


def path_to(prev, s, t):
    p = [t]
    while p[-1] != s:
        p.append(prev[p[-1]])
    return p[::-1]


def nearest_node(NET, p, pool=None):
    pool = pool if pool is not None else NET
    return min(pool, key=lambda n: (n[0] - p[0]) ** 2 * math.cos(math.radians(p[1])) ** 2 + (n[1] - p[1]) ** 2)


def route_actor(fid, NET, a, t1=None):
    drawn = [tuple(p) for p in (a.get("route_drawn") or a["route"])]
    profile = "car" if a.get("speed_drawn_kmh", a.get("speed_kmh", 20)) >= 40 else "smuggler"
    corridor = list(zip(drawn, drawn[1:]))
    # the network near this actor only (fast): within 12 km of the drawn route
    w, e = min(p[0] for p in drawn) - 0.15, max(p[0] for p in drawn) + 0.15
    s_, n_ = min(p[1] for p in drawn) - 0.11, max(p[1] for p in drawn) + 0.11
    sub = {u: nb for u, nb in NET.items() if w <= u[0] <= e and s_ <= u[1] <= n_}
    sub = {u: {v: x for v, x in nb.items() if v in sub} for u, nb in sub.items()}
    offc = {}

    def off(u):
        if u not in offc:
            offc[u] = min(seg_km(u, p, q) for p, q in corridor)
        return offc[u]

    def cost(u, v, L, kind):
        c = COST[profile].get(kind, 2.0)
        if c == INF:
            return INF
        if profile == "smuggler":
            c *= 1 + (off(v) / CORRIDOR_KM) ** 2
        return L * c

    # boats: keep the drawn sea legs until the first drawn point near the network (the landing)
    sea = roadnet.sea_test(fid)
    pts, lead = list(drawn), []
    while pts and sea(pts[0]):  # boats: the drawn sea legs are kept as they are
        lead.append(list(pts.pop(0)))
    if len(pts) < 2:
        return None
    # start on a node from which the network actually leads to the destination (not an isolated stub)
    c0 = math.cos(math.radians(pts[0][1]))
    starts = sorted((n for n in sub if abs(n[0] - pts[0][0]) < 0.03 and abs(n[1] - pts[0][1]) < 0.02),
                    key=lambda n: ((n[0] - pts[0][0]) * c0) ** 2 + (n[1] - pts[0][1]) ** 2)[:400:10] or [nearest_node(sub, pts[0])]
    best = None
    for start in starts:
        dist, _ = dijkstra(sub, cost, start)
        # destination: a reachable node near the drawn end, chosen so the trip does not detour around a
        # pocket of the network (the drawn end point is notional)
        near_end = [n for n in dist if km(n, pts[-1]) <= 1.5]
        end = min(near_end, key=lambda n: dist[n] + 3.0 * km(n, pts[-1])) if near_end else nearest_node(sub, pts[-1], list(dist))
        miss = km(end, pts[-1]) + km(start, pts[0])
        if best is None or miss < best[0]:
            best = (miss, start, end)
        if km(end, pts[-1]) <= 1.0:
            break
    _, start, end = best
    seq, barred, chosen = [start], frozenset(), None

    chans = [c for c in roadnet.channels(fid)] if profile == "smuggler" else []
    if chans:
        dens = {cid: [n for n in roadnet.densify(line) if n in sub] for cid, _, line in chans}
        dens = {k: v for k, v in dens.items() if len(v) >= 5}

        def mean_off(d):
            return sum(off(q) for q in d[::5]) / len(d[::5])
        cands = list(dens)
        if a.get("channel") in dens:
            cands = [a["channel"]]
        elif t1:
            def t1_off(d):
                return min(km(q, c) for q in d[::2] for c in t1)
            near = [c for c in cands if t1_off(dens[c]) <= 1.0] or cands
            cands = sorted(near, key=lambda c: mean_off(dens[c]) + t1_off(dens[c]))[:1]
            if cands and t1_off(dens[cands[0]]) > 2.0:
                cands = []
        else:
            cands = sorted(cands, key=lambda c: mean_off(dens[c]))[:1]
            if cands and mean_off(dens[cands[0]]) > 4.0:
                cands = []
        if cands:
            cid = cands[0]
            ln = dens[cid]
            if km(ln[-1], drawn[0]) < km(ln[0], drawn[0]):
                ln = ln[::-1]  # drive it from the end nearer the start (outside) inwards
            bl = border_lines(fid)
            k = next((i for i, (p, q) in enumerate(zip(ln, ln[1:])) if any(crosses(p, q, b0, b1) for b0, b1 in bl)), 0)
            inside, acc = [0.0] * len(ln), 0.0
            for i in range(k + 1, len(ln)):
                acc += km(ln[i - 1], ln[i]); inside[i] = acc
            def trip(i):  # length of start -> channel start -> ln[i] -> end, the rest of the channel barred
                tot, br = 0.0, frozenset(ln[i + 1:])
                for u, v, b_ in ((start, ln[0], frozenset()), (ln[0], ln[i], frozenset()), (ln[i], end, br)):
                    d_, p_ = dijkstra(sub, cost, u, targets=[v], barred=b_)
                    if v not in d_:
                        return INF
                    pp = path_to(p_, u, v); tot += sum(km(p, q) for p, q in zip(pp, pp[1:]))
                return tot
            exit_i = len(ln) - 1
            if not a.get("stay_on_channel"):
                # junctions with an official road (directly or by a short link), at least EXIT_MIN_KM inside
                junc = [i for i in range(k + 1, len(ln) - 1) if inside[i] >= EXIT_MIN_KM and (
                    roadnet.official(sub, ln[i]) or any(roadnet.official(sub, m) for m, (L_, kd) in sub[ln[i]].items() if kd == "link"))]
                stay = trip(len(ln) - 1)
                # the first junction where leaving does not make the trip much longer (no 20 km detours)
                exit_i = next((i for i in junc if trip(i) <= 1.25 * stay), len(ln) - 1)
            if lead:  # a boat lands straight at the channel's coastal end
                seq = [ln[0], ln[exit_i]]
            else:
                seq += [ln[0], ln[exit_i]]
            barred = frozenset(ln[exit_i + 1:])
            chosen = (cid, ln, exit_i, inside[exit_i])
    seq.append(end)
    route = []
    for li, (u, v) in enumerate(zip(seq, seq[1:])):
        last = li == len(seq) - 2
        d_, p_ = dijkstra(sub, cost, u, targets=[v], barred=barred if last else frozenset())
        if v not in d_:
            if chosen:  # channel not reachable this way: route without it
                return route_actor(fid, NET, {**a, "channel": None, "_nochan": True}, None) if not a.get("_nochan") else None
            return None
        leg = path_to(p_, u, v)
        route += leg if not route else leg[1:]
    kinds = {}
    for p, q in zip(route, route[1:]):
        L, kd = sub[p][q]
        kinds[kd] = kinds.get(kd, 0) + L
    full = lead + [list(p) for p in route]
    L = sum(km(p, q) for p, q in zip(full, full[1:]))
    return full, L, profile, chosen, kinds, len(lead) > 0


WAIT_MIN = 15        # the group waits at the road for the van (assumed)
WALK_KMH = 4.0       # guided group on foot (assumed)
VAN_KMH = 40.0       # pickup van on forest and minor roads (assumed)
BOAT_KMH = 11.1   # 6 kt: low-freeboard rubber boat (from the team's research)
LAND_AT_MIN = 30  # the boat lands 30 min after the scenario start (22:00)
CROSS_AT_MIN = 10    # the group reaches the border 10 min after the scenario start (21:40)
PICKUP_MIN_KM = 1.0  # the pickup is at least this far inside the border


def hhmm(start, minutes):
    h, m = map(int, start.split(":"))
    tot = h * 60 + m + int(round(minutes))
    return f"{tot // 60 % 24:02d}:{tot % 60:02d}"


def stamp(points, t0, kmh):
    """[[lon, lat, minutes], ...] for points driven/walked at kmh from minute t0."""
    out, t = [[points[0][0], points[0][1], round(t0, 2)]], t0
    for p, q in zip(points, points[1:]):
        t += km(p, q) / kmh * 60
        out.append([q[0], q[1], round(t, 2)])
    return out


def main_event(fid, NET, sc, a, chosen, lead):
    """Rebuild the main event as the documented pattern: a guided group on foot crosses on the channel with
    handheld radios, a pickup van comes to the first official road; guide and driver coordinate by radio and
    phone around the pickup; the group boards and the van drives away inland."""
    cid, ln, _, _ = chosen
    bl = border_lines(fid)
    k = next((i for i, (p, q) in enumerate(zip(ln, ln[1:])) if any(crosses(p, q, b0, b1) for b0, b1 in bl)), 0)
    inside = [0.0] * len(ln)
    for i in range(k + 1, len(ln)):
        inside[i] = inside[i - 1] + km(ln[i - 1], ln[i])
    official = {n for n in NET if roadnet.official(NET, n)}

    ogrid = {}
    for m in official:
        ogrid.setdefault((int(m[0] * 100), int(m[1] * 100)), []).append(m)

    def road_near(n, r_km=1.0):  # the nearest official road node within r_km of n
        gx, gy = int(n[0] * 100), int(n[1] * 100)
        c = [m for i in (-1, 0, 1) for j in (-1, 0, 1) for m in ogrid.get((gx + i, gy + j), ()) if km(m, n) <= r_km]
        return min(c, key=lambda m: km(m, n)) if c else None
    # the pickup: the first point on the channel, at least PICKUP_MIN_KM inside, within 1 km of an official road
    start_i = 0 if lead else k
    w = next((i for i in range(start_i + 1, len(ln)) if (inside[i] if not lead else sum(km(p, q) for p, q in zip(ln[:i], ln[1:i + 1]))) >= PICKUP_MIN_KM and road_near(ln[i])), len(ln) - 1)
    R = road_near(ln[w], 3.0) or ln[w]
    # the group: from ~0.6 km outside the border (or the boat's landing) along the channel to the pickup road
    if lead:
        sea_pts = [tuple(p) for p in lead] + [ln[0]]
        sea_km = sum(km(p, q) for p, q in zip(sea_pts, sea_pts[1:]))
        boat = stamp(sea_pts, LAND_AT_MIN - sea_km / BOAT_KMH * 60, BOAT_KMH)  # under way long before the window opens
        k0 = 0
    else:
        k0, back = k, 0.0
        while k0 > 0 and back < 0.6:
            back += km(ln[k0 - 1], ln[k0]); k0 -= 1
        boat = None
    walk_pts = ln[k0:w + 1] + ([R] if R != ln[w] else [])
    out_km = sum(km(p, q) for p, q in zip(ln[k0:k + 1], ln[k0 + 1:k + 1]))
    t_start = (boat[-1][2] if boat else CROSS_AT_MIN - out_km / WALK_KMH * 60)
    walk = stamp(walk_pts, t_start, WALK_KMH)
    t_arr = walk[-1][2]
    t_pick = t_arr + WAIT_MIN  # the group waits hidden by the road until the van comes
    walk.append([walk[-1][0], walk[-1][1], round(t_pick, 2)])
    track = (boat[:-1] if boat else []) + walk
    # the van: from the inland end of the old route to the pickup road and back inland (car, else smuggler)
    home = tuple(a["route"][-1])
    def drive(u, v):
        for prof in ("car", "smuggler"):
            def cost(x, y, L, kind, prof=prof):
                c = COST[prof].get(kind, 2.0)
                return INF if c == INF else L * c
            d_, p_ = dijkstra(NET, cost, u, targets=[v])
            if v in d_:
                return path_to(p_, u, v)
        return [u, v]
    sub_home = home if home in NET else nearest_node(NET, home)
    vin, vout = drive(sub_home, R), drive(R, sub_home)
    lin = sum(km(p, q) for p, q in zip(vin, vin[1:]))
    van = stamp(vin, t_pick - 2 - lin / VAN_KMH * 60, VAN_KMH)
    van.append([R[0], R[1], round(t_pick, 2)])  # the group boards
    van += stamp(vout, t_pick, VAN_KMH)[1:]
    st0 = sc["start"]
    radio = lambda id_, on, off, period=150: {"id": id_, "label": "UHF handheld radio, 5 W (assumed)", "band": "UHF radio", "freq_mhz": 446,
                                              "eirp_dbm": 37, "period_s": period, "on": hhmm(st0, on), "off": hhmm(st0, off)}
    phone = lambda id_, on, off: {"id": id_, "label": "Phone uplink, up to 0.2 W (assumed)", "band": "cell uplink", "freq_mhz": 900,
                                  "eirp_dbm": 23, "period_s": 60, "on": hhmm(st0, on), "off": hhmm(st0, off)}
    group = {"id": "A1", "label": "Guided group on foot (main event)", "kind": "people", "handoff": "A1V",
             "track": [[round(x, 6), round(y, 6), t_] for x, y, t_ in track], "depart": hhmm(st0, track[0][2]),
             "route": [[round(x, 6), round(y, 6)] for x, y, _ in track], "speed_kmh": WALK_KMH,
             # radio checks while walking; a two-way exchange with the driver for the last 15 min; a phone call at the end
             "emitters": [radio("guide-radio", (LAND_AT_MIN - 1) if boat else CROSS_AT_MIN - 5, t_arr - 10), radio("guide-radio-talk", t_arr - 10, t_pick, 30),
                          phone("guide-phone", t_arr - 5, t_pick)],
             "route_note": f"On foot along documented illegal channel {cid} (simulated history) from {'the landing' if boat else 'just outside the border'} "
                           f"to the first road {inside[w]:.1f} km inside; {('by boat, then ' if boat else '')}{WALK_KMH:.0f} km/h walking (assumed).",
             "route_drawn": a.get("route_drawn"), "pickup": {"pos": [round(R[0], 6), round(R[1], 6)], "at": hhmm(st0, t_pick)}}
    vehicle = {"id": "A1V", "label": "Pickup van (main event)", "kind": "vehicle", "linger_min": 60,
               "track": [[round(x, 6), round(y, 6), t_] for x, y, t_ in van], "depart": hhmm(st0, van[0][2]),
               "route": [[round(x, 6), round(y, 6)] for x, y, _ in van], "speed_kmh": VAN_KMH,
               "emitters": [radio("driver-radio", t_arr - 10, t_pick, 30), phone("driver-phone", t_arr - 5, t_pick)],
               "route_note": f"Drives to the pickup road, waits, then back inland ({VAN_KMH:.0f} km/h, assumed)."}
    return group, vehicle, t_pick


def main(fields):
    for fid in fields:
        path = os.path.join(HERE, "scenarios", f"{fid}.json")
        sc = json.load(open(path))
        NET = roadnet.build(fid)
        if sc["actors"][0].get("source_actor"):  # rebuild from the original definition every run
            sc["actors"] = [sc["actors"][0]["source_actor"]] + [x for x in sc["actors"][1:] if x["id"] != "A1V"]
        t1 = next((t.get("line_drawn") or t.get("line") for t in sc.get("t1_changes", []) if t.get("line")), None)
        main_channel = None
        for ai, a in enumerate(sc["actors"]):
            a.setdefault("route_drawn", a["route"])
            a.setdefault("speed_drawn_kmh", a["speed_kmh"])
            r = route_actor(fid, NET, a, t1 if ai == 0 else None)
            if not r:
                print(fid, a["id"], "kept as drawn (no road network nearby)")
                continue
            route, L, profile, chosen, kinds, boat = r
            if ai == 0:
                main_channel = chosen
            old = sum(km(p, q) for p, q in zip(a["route_drawn"], a["route_drawn"][1:]))
            a["route"] = [[round(x, 6), round(y, 6)] for x, y in route]
            a["speed_kmh"] = round(a["speed_drawn_kmh"] * L / old, 1) if profile == "smuggler" else a["speed_drawn_kmh"]
            ways = ", ".join(f"{k} {v:.1f} km" for k, v in sorted(kinds.items(), key=lambda x: -x[1]))
            a["route_note"] = ((f"Drives documented illegal channel {chosen[0]} (incident history, simulated) across the border, "
                                f"leaves it {chosen[3]:.1f} km inside; " if chosen else "")
                               + f"{profile} profile over the shared road network ({ways}). "
                               + "Links are short unmapped connections. (c) OpenStreetMap contributors.")
            print(f"{fid} {a['id']}: {L:.1f} km (drawn {old:.1f}), {a['speed_kmh']} km/h, {ways}"
                  + (f", channel {chosen[0]} exit {chosen[3]:.1f} km in" if chosen else "") + (", boat lead kept" if boat else ""))
        for x in sc["actors"]:
            if x["id"] == "A2" and x.get("emitters"):  # rebuild with the current figures
                x["jammer"] = x.pop("jammer_drawn")
            if x["id"] == "A2" and x.get("jammer"):
                j = x.pop("jammer")
                x["jammer_drawn"] = j
                x["label"] = "Radio and phone on a forest road, low-prior area (contrast event)"
                x["emitters"] = [{"id": "radio", "label": "UHF handheld radio, 5 W (assumed)", "band": "UHF radio", "freq_mhz": 446, "eirp_dbm": 37, "period_s": 45, "on": j["on"], "off": j["off"]},
                                 {"id": "phone", "label": "Phone uplink, up to 0.2 W (assumed)", "band": "cell uplink", "freq_mhz": 900, "eirp_dbm": 23, "period_s": 60, "on": j["on"], "off": j["off"]}]
        for sh in sc.get("bft", {}).get("shadows", []):
            sh["label"] = "Vehicle with a GNSS jammer shadowing patrol F1 (escalation case, an extrapolation: not documented on this border)"
            sh["extrapolation"] = True
        a1 = sc["actors"][0]
        if main_channel and not a1.get("track"):
            lead = [p for p in a1["route"] if roadnet.sea_test(fid)(p)]
            group, van, t_pick = main_event(fid, NET, sc, a1, main_channel, lead)
            group["source_actor"] = a1
            rest = [x for x in sc["actors"][1:] if x["id"] != "A1V"]
            sc["actors"] = [group, van] + rest
            d_ = sc["t3_assets"]["drone"]
            d_.setdefault("release_drawn", d_.get("release"))
            d_["release"] = {"at": hhmm(sc["start"], t_pick + 30), "reason": "ground patrol on scene and the incident handed over (scripted)"}
            if d_.get("lock_loss"):
                d_["lock_loss"].update({"from": hhmm(sc["start"], t_pick + 12), "to": hhmm(sc["start"], t_pick + 14),
                                        "reason": "van under tree canopy (scripted to show the fallback to LiDAR and the posts)"})
            print(f"{fid}: group crosses {hhmm(sc['start'], CROSS_AT_MIN)}, pickup {hhmm(sc['start'], t_pick)}, release {d_['release']['at']}")
            # ROADMAP demo event: a small drone crosses on another documented channel with its control/video link on
            other = [c for c in roadnet.channels(fid) if c[0] != main_channel[0]]
            if other:
                sea = roadnet.sea_test(fid)
                cid2, _, line2 = min(other, key=lambda c: km(c[2][0], group["track"][0][:2]) if False else -len(c[2]))
                a_, b_ = line2[0], line2[-1]
                t_on = 125  # 23:35
                dr = stamp([a_, b_], t_on, 50.0)
                sc["actors"] = [x for x in sc["actors"] if x["id"] != "A4"] + [{
                    "id": "A4", "label": "Small drone with control/video link (roadmap event)", "kind": "uas", "roadmap": True,
                    "track": [[round(x, 6), round(y, 6), t_] for x, y, t_ in dr], "depart": hhmm(sc["start"], t_on),
                    "route": [[round(x, 6), round(y, 6)] for x, y, _ in dr], "speed_kmh": 50.0,
                    "emitters": [{"id": "uas-link", "label": "2.4 GHz drone control/video link, 0.1 W (assumed)", "band": "2.4 GHz drone link",
                                  "freq_mhz": 2440, "eirp_dbm": 20, "period_s": 30, "uas": True, "n": 2.8, "body_loss_db": 0,
                                  "on": hhmm(sc["start"], t_on), "off": hhmm(sc["start"], dr[-1][2])}],
                    "route_note": f"Flies over documented channel {cid2} (straight line, 50 km/h, assumed). Not documented on this border: shown as a capability."}]
            a1 = group
        for t in sc.get("t1_changes", []):
            if not t.get("line"):
                continue
            t.setdefault("line_drawn", t["line"])
            ld = t["line_drawn"]
            # T1 placeholder = the stretch of the main route along the channel (else beside the drawn change)
            ref, r_ = (main_channel[1], 0.05) if main_channel else (ld, 1.2)
            near = [k for k, q in enumerate(a1["route"]) if min(km(q, c) for c in ref) <= r_]
            runs, cur = [], []
            for k in near:
                if cur and k != cur[-1] + 1:
                    runs.append(cur); cur = []
                cur.append(k)
            if cur:
                runs.append(cur)
            best = max(runs, key=len) if runs else []
            if len(best) >= 2:
                seg = a1["route"][best[0]:best[-1] + 1]
                t["line"] = [p for i, p in enumerate(seg) if i == 0 or p != seg[i - 1]]
        json.dump(sc, open(path, "w"), indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1:] or ["strandzha", "blacksea", "evros", "podlasie"])
