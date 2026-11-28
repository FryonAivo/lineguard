"""Put the scenario vehicles on real ways: route each actor over OpenStreetMap tracks and roads.

The scenario routes were drawn as straight polylines, so the vehicles drove through forest. This routes every
land actor through the drawn route's start, middle and end over OSM ways plus real Sentinel-2 linear-clearing detections (highway=track, unclassified,
tertiary, residential, service, secondary, primary), fetched from the Overpass API. Smugglers prefer forest
tracks and minor roads; the "contrast" car prefers proper roads. Where the network has no link across the
border (the fence), the vehicle crosses on foot-track distance at the closest point (a short straight leg,
flagged as a border breach). Sea legs (boats) are kept as drawn up to the landing point.
The T1 placeholder track is replaced by the routed track section it described.

Writes the routes back into sim/scenarios/<field>.json (original kept as route_drawn).
Usage: python3 sim/route_actors.py [field ...]      Data: (c) OpenStreetMap contributors, ODbL.
"""
import heapq, json, math, os, sys, time, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.expanduser("~/.cache/lineguard/osm")
API = "https://overpass-api.de/api/interpreter"
KINDS = "path|bridleway|track|unclassified|tertiary|residential|service|secondary|primary|tertiary_link|secondary_link"
COST = {  # relative cost per km by road class: smuggler vs ordinary car
    "smuggler": {"path": 1.8, "bridleway": 1.6, "track": 1.0, "unclassified": 1.1, "service": 1.3, "tertiary": 1.6, "residential": 2.2, "secondary": 2.5, "primary": 3.5},
    "car": {"path": 8.0, "bridleway": 8.0, "track": 1.8, "unclassified": 1.2, "service": 1.5, "tertiary": 1.0, "residential": 1.3, "secondary": 0.9, "primary": 0.9},
}


def km(a, b):
    return math.hypot((b[0] - a[0]) * 111.32 * math.cos(math.radians((a[1] + b[1]) / 2)), (b[1] - a[1]) * 111.32)


def fetch(bbox, key):
    os.makedirs(CACHE, exist_ok=True)
    p = os.path.join(CACHE, key + ".json")
    if os.path.exists(p):
        return json.load(open(p))
    w, s, e, n = bbox
    q = f'[out:json][timeout:90];way["highway"~"^({KINDS})$"]({s},{w},{n},{e});out geom;'
    for attempt in range(4):
        try:
            req = urllib.request.Request(API, data=urllib.parse.urlencode({"data": q}).encode(), headers={"User-Agent": "lineguard-c2-demo"})
            d = json.load(urllib.request.urlopen(req, timeout=120))
            json.dump(d, open(p, "w"))
            return d
        except Exception as ex:
            print("  overpass retry", attempt + 1, ex)
            time.sleep(5 * (attempt + 1))
    raise SystemExit("Overpass unreachable")


def seg_km(p, a, b):
    cosl = math.cos(math.radians(p[1]))
    vx, vy, wx, wy = (b[0] - a[0]) * cosl, b[1] - a[1], (p[0] - a[0]) * cosl, p[1] - a[1]
    L = vx * vx + vy * vy
    t = 0 if L == 0 else max(0, min(1, (wx * vx + wy * vy) / L))
    return math.hypot(wx - t * vx, wy - t * vy) * 111.32


def graph(osm, profile, corridor):
    """Edges cost distance x road-class factor x a penalty for straying from the drawn corridor, so the
    route keeps the scenario's shape (and timing) while using real ways."""
    G, P = {}, {}
    off = (lambda p: min(seg_km(p, a, b) for a, b in zip(corridor, corridor[1:]))) if corridor else (lambda p: 0.0)
    for el in osm["elements"]:
        hw = el.get("tags", {}).get("highway", "")
        base = hw.replace("_link", "")
        c = COST[profile].get(base, 2.0)
        pts = [(round(g["lon"], 6), round(g["lat"], 6)) for g in el.get("geometry", [])]
        for a, b in zip(pts, pts[1:]):
            dev = off(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
            d = km(a, b) * c * (1 + (dev / 1.5) ** 2)
            G.setdefault(a, []).append((b, d)); G.setdefault(b, []).append((a, d))
            P[a] = a; P[b] = b
    return G


VIA_KM = 1.5  # how far off the drawn corridor a detected track may be and still be used
S2_COST = 0.4  # relative cost per km on a Sentinel-2 detected (illegal) track: preferred over any official road


def add_s2_tracks(G, fid, profile, corridor):
    """Real Sentinel-2 'linear clearing (possible new track)' detections (data/<fid>/t1_real.geojson) join the
    network as tracks: the polygon's long axis becomes a way, linked to the nearest ways within 400 m.
    Only smugglers use them (cost as a forest track); an ordinary car keeps to OSM roads."""
    p = os.path.join(HERE, "..", "data", fid, "t1_real.geojson")
    if profile != "smuggler" or not os.path.exists(p):
        return 0
    off = lambda q: min(seg_km(q, a, b) for a, b in zip(corridor, corridor[1:]))
    nodes, n, s2_ends = list(G), 0, []
    add_s2_tracks.axes = []
    for f in json.load(open(p))["features"]:
        if not f["properties"].get("details", {}).get("linear"):
            continue
        ring = [tuple(v) for v in f["geometry"]["coordinates"][0]]
        a, b = max(((u, v) for u in ring for v in ring), key=lambda uv: km(*uv))
        a, b = (round(a[0], 6), round(a[1], 6)), (round(b[0], 6), round(b[1], 6))
        if off(a) > 5 and off(b) > 5:
            continue
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        d = km(a, b) * S2_COST * (1 + (off(mid) / 4.0) ** 2)  # illegal tracks first: cheapest, and worth a detour
        G.setdefault(a, []).append((b, d)); G.setdefault(b, []).append((a, d))
        s2_ends += [a, b]
        add_s2_tracks.axes.append((a, b))
        for e in (a, b):
            near = sorted((q for q in nodes + s2_ends if q != e and abs(q[0] - e[0]) < 0.008 and abs(q[1] - e[1]) < 0.006), key=lambda q: km(q, e))[:3]
            for q in near:
                if km(q, e) <= 0.6:
                    w = km(q, e) * 2.0  # short cross-country link (clearing edge) between tracks
                    G[e].append((q, w)); G[q].append((e, w))
        n += 1
    return n


def comp_of(G, s):
    seen, st = {s}, [s]
    while st:
        u = st.pop()
        for v, _ in G[u]:
            if v not in seen:
                seen.add(v); st.append(v)
    return seen


def nearest(G, p, within=None):
    best = min((km(p, q), q) for q in (within or G))
    return best[1], best[0]


def dijkstra(G, s, t):
    dist, prev, pq = {s: 0}, {}, [(0, s)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == t:
            break
        if d > dist.get(u, 1e18):
            continue
        for v, w in G[u]:
            nd = d + w
            if nd < dist.get(v, 1e18):
                dist[v], prev[v] = nd, u
                heapq.heappush(pq, (nd, v))
    if t not in dist:
        return None
    path = [t]
    while path[-1] != s:
        path.append(prev[path[-1]])
    return path[::-1]


def leg(G, a, b):
    """Route a->b; if they sit in different network pieces (e.g. split by the border fence), join the
    pieces at their closest pair of nodes with a short straight 'breach' leg."""
    sa, da = nearest(G, a)
    sb, db = nearest(G, b)
    p = dijkstra(G, sa, sb)
    if p:
        return p, None
    ca, cb = comp_of(G, sa), comp_of(G, sb)
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    A = sorted(ca, key=lambda q: km(q, mid))[:400]
    B = sorted(cb, key=lambda q: km(q, mid))[:400]
    x, y = min(((u, v) for u in A for v in B), key=lambda uv: km(*uv) * 3 + km(uv[0], mid) + km(uv[1], mid))
    p1, p2 = dijkstra(G, sa, x), dijkstra(G, y, sb)
    return (p1 or [sa]) + (p2 or [sb]), (x, y)


def simplify(pts, tol_km=0.012):
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    def dseg(p):
        ax, ay, bx, by = a[0], a[1], b[0], b[1]
        cosl = math.cos(math.radians(p[1]))
        vx, vy, wx, wy = (bx - ax) * cosl, by - ay, (p[0] - ax) * cosl, p[1] - ay
        L = vx * vx + vy * vy
        t = 0 if L == 0 else max(0, min(1, (wx * vx + wy * vy) / L))
        return math.hypot(wx - t * vx, wy - t * vy) * 111.32
    i, dm = max(((k, dseg(p)) for k, p in enumerate(pts[1:-1], 1)), key=lambda kv: kv[1])
    if dm > tol_km:
        return simplify(pts[:i + 1], tol_km)[:-1] + simplify(pts[i:], tol_km)
    return [a, b]


def route_actor(fid, a):
    drawn = a.get("route_drawn") or a["route"]
    pts = [tuple(p) for p in drawn]
    w, e = min(p[0] for p in pts) - 0.05, max(p[0] for p in pts) + 0.05
    s, n = min(p[1] for p in pts) - 0.04, max(p[1] for p in pts) + 0.04
    osm = fetch((w, s, e, n), f"{fid}_{a['id']}_v2")
    profile = "car" if a.get("speed_drawn_kmh", a.get("speed_kmh", 20)) >= 40 else "smuggler"
    G = graph(osm, profile, pts if profile == "smuggler" else None)  # an ordinary car just takes the roads
    if not G:
        return None
    ns2 = add_s2_tracks(G, fid, profile, pts)
    if ns2:
        print(f"  {fid} {a['id']}: {ns2} Sentinel-2 track detections added to the network")
    # boats: keep the drawn sea legs until the first point that is near the road network (the landing)
    lead = []
    while pts and nearest(G, pts[0])[1] > 1.2:
        lead.append(list(pts.pop(0)))
    if len(pts) < 2:
        return None
    # The drawn route becomes a cross-country fallback chain (cost x CROSS), linked to nearby ways, so
    # Dijkstra uses tracks and roads wherever they exist and only goes off-road where nothing connects
    # (typically the border fence). Off-road distance is reported.
    CROSS = 15.0
    chain = []
    for p, q in zip(pts, pts[1:]):
        n = max(1, int(km(p, q) / 0.1))
        chain += [(round(p[0] + (q[0] - p[0]) * k / n, 6), round(p[1] + (q[1] - p[1]) * k / n, 6)) for k in range(n)]
    chain.append(pts[-1])
    nodes = list(G)
    for c in chain:
        G.setdefault(c, [])
    for c, d in zip(chain, chain[1:]):
        w_ = km(c, d) * CROSS
        G[c].append((d, w_)); G[d].append((c, w_))
    for c in chain:
        near = [q for q in nodes if abs(q[0] - c[0]) < 0.02 and abs(q[1] - c[1]) < 0.015 and km(q, c) <= 1.2]
        for q in sorted(near, key=lambda q: km(q, c))[:3]:
            w_ = km(q, c) * CROSS
            G[c].append((q, w_)); G[q].append((c, w_))
    # Illegal tracks first: a smuggler drives the Sentinel-2 detected tracks near its corridor (up to
    # VIA_KM off the drawn line, nearest 2), in order along the corridor, and uses official roads
    # only to get between them and to the end.
    seq = [chain[0]]
    if profile == "smuggler" and ns2:
        def along(q):
            best, at, acc = 1e9, 0.0, 0.0
            for p0, p1 in zip(pts, pts[1:]):
                d = seg_km(q, p0, p1)
                if d < best:
                    best, at = d, acc + km(p0, q)
                acc += km(p0, p1)
            return best, at
        vias = []
        for va, vb in getattr(add_s2_tracks, "axes", []):
            (da, ta), (db, tb) = along(va), along(vb)
            if min(da, db) <= VIA_KM:
                vias.append((min(da, db), min(ta, tb), (va, vb) if ta <= tb else (vb, va)))
        for _, _, (va, vb) in sorted(sorted(vias)[:2], key=lambda v: v[1]):
            seq += [va, vb]
    seq.append(chain[-1])
    clean = []
    for u, v in zip(seq, seq[1:]):
        p = dijkstra(G, u, v)
        if p is None:
            clean = None; break
        clean += p if not clean else p[1:]
    if not clean:
        clean = dijkstra(G, chain[0], chain[-1])
    elif len(seq) > 2:
        print(f"  {fid} {a['id']}: drives {(len(seq) - 2) // 2} Sentinel-2 detected track(s) on the way")
    chainset = set(chain)
    # start and finish on the network: drop off-road lead-in/lead-out (the drawn end points are notional)
    while len(clean) > 2 and clean[0] in chainset and clean[1] in chainset:
        clean.pop(0)
    while len(clean) > 2 and clean[-1] in chainset and clean[-2] in chainset:
        clean.pop()
    if clean[0] in chainset: clean.pop(0)
    if clean[-1] in chainset: clean.pop()
    # an off-road run between two points on the network: cut it to the straight line when that is shorter
    out, k, cut = [clean[0]], 1, 0.0
    while k < len(clean):
        if clean[k] in chainset:
            j = k
            while j < len(clean) and clean[j] in chainset:
                j += 1
            if j < len(clean):
                run = [out[-1]] + clean[k:j + 1]
                if km(run[0], run[-1]) < 0.8 * sum(km(p, q) for p, q in zip(run, run[1:])):
                    cut += km(run[0], run[-1]); out.append(clean[j]); k = j + 1
                    continue
            out += clean[k:j]; k = j
        else:
            out.append(clean[k]); k += 1
    clean = out
    off = cut + sum(km(p, q) for p, q in zip(clean, clean[1:]) if p in chainset or q in chainset)
    breaches = [off]
    route = lead + [list(p) for p in simplify(clean)]
    L = sum(km(p, q) for p, q in zip(route, route[1:]))
    return route, breaches, L, profile


def main(fields):
    for fid in fields:
        path = os.path.join(HERE, "scenarios", f"{fid}.json")
        sc = json.load(open(path))
        for a in sc["actors"]:
            r = route_actor(fid, a)
            if not r:
                print(fid, a["id"], "kept as drawn (no road network nearby)")
                continue
            route, breaches, L, profile = r
            a.setdefault("route_drawn", a["route"])
            old = sum(km(p, q) for p, q in zip(a["route_drawn"], a["route_drawn"][1:]))
            a["route"] = [[round(x, 5), round(y, 5)] for x, y in route]
            a.setdefault("speed_drawn_kmh", a["speed_kmh"])
            if profile == "smuggler":  # keep the scripted timing: same trip duration as the drawn route
                a["speed_kmh"] = round(a["speed_drawn_kmh"] * L / old, 1)
            a["route_note"] = (f"Routed over OpenStreetMap ways{' and Sentinel-2 detected tracks' if profile == 'smuggler' else ''} ({profile} profile: "
                               f"{'prefers forest tracks and minor roads' if profile == 'smuggler' else 'prefers proper roads'}); "
                               f"{breaches[0]:.1f} km off-road where no way connects (e.g. the border fence). (c) OpenStreetMap contributors.")
            print(f"{fid} {a['id']}: {len(route)} pts, {L:.1f} km (drawn {old:.1f} km), off-road {breaches[0]:.1f} km")
        # T1 placeholder: the main actor's routed track section that the placeholder described
        a1 = sc["actors"][0]
        for t in sc.get("t1_changes", []):
            line = t.get("line")
            if not line:
                continue
            t.setdefault("line_drawn", line)
            ld = t["line_drawn"]
            i0 = min(range(len(a1["route"])), key=lambda k: km(a1["route"][k], ld[0]))
            i1 = min(range(len(a1["route"])), key=lambda k: km(a1["route"][k], ld[-1]))
            if abs(i1 - i0) >= 1:
                lo, hi = sorted((i0, i1))
                t["line"] = a1["route"][lo:hi + 1]
        json.dump(sc, open(path, "w"), indent=2, ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1:] or ["strandzha", "blacksea", "evros", "podlasie"])
