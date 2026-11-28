"""The one road network of a field, shared by the scenario router (route_actors.py) and the simulator's
drawn-vehicle tracker (simulate.py), so the true route and the drawn vehicle use exactly the same ways.

Sources
  OSM ways  highway = track, path, bridleway, unclassified, tertiary, secondary, primary, residential, service
            (cached Overpass extracts in ~/.cache/lineguard/osm/<field>_*.json; (c) OpenStreetMap contributors, ODbL)
  channel   documented illegal crossing channels: past incident tracks in data/<field>/known_paths.geojson
            (SIMULATED history), densified every ~100 m
  s2        real Sentinel-2 "linear clearing (possible new track)" detections in data/<field>/t1_real.geojson,
            each as its long axis
Joins (kind "link": short unmapped connections, a few hundred metres at most)
  - every channel / s2 node joins the nearest OSM node within LINK_EXTRA_KM (where a road crosses or passes it)
  - every dead end joins the nearest other node within LINK_DEAD_KM (gaps in the mapping)

Nodes are (lon, lat) rounded to 6 decimals. NET[node] = {neighbour: (km, kind)}.
"""
import glob
import json
import math
import os
import pickle

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
OSM_CACHE = os.path.expanduser("~/.cache/lineguard/osm")
NET_CACHE = os.path.expanduser("~/.cache/lineguard/net")
WAY_KINDS = {"track", "path", "bridleway", "unclassified", "tertiary", "secondary", "primary", "residential",
             "service", "tertiary_link", "secondary_link", "primary_link"}
OFFICIAL_KINDS = {"unclassified", "tertiary", "secondary", "primary", "residential", "service"}
LINK_EXTRA_KM = 0.3
LINK_DEAD_KM = 0.4
VERSION = 5
LINK_END_KM = 1.0  # a channel's ends join the nearest OSM node within this (an unmapped track to the road)
SEA_FIELDS = {"blacksea"}  # fields whose "border" is a coastline (sea to the east)


def km(a, b):
    return math.hypot((b[0] - a[0]) * 111.32 * math.cos(math.radians((a[1] + b[1]) / 2)), (b[1] - a[1]) * 111.32)


def key(p):
    return (round(p[0], 6), round(p[1], 6))


def _inputs(fid):
    files = sorted(glob.glob(os.path.join(OSM_CACHE, f"{fid}_*.json")))
    files += [os.path.join(DATA, fid, "known_paths.geojson"), os.path.join(DATA, fid, "t1_real.geojson")]
    return [(f, os.path.getmtime(f)) for f in files if os.path.exists(f)]


def sea_test(fid):
    """For a coast field: p -> True when p is at sea. A ray cast east from a point on land crosses the
    coastline an odd number of times (Natural Earth 10 m coastline, so about +/- 0.5 km). Other fields: never."""
    if fid not in SEA_FIELDS:
        return lambda p: False
    segs = []
    for f in json.load(open(os.path.join(DATA, fid, "border.geojson")))["features"]:
        g = f["geometry"]
        for line in (g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]):
            segs += list(zip(line, line[1:]))

    def at_sea(p):
        x, y, n = p[0], p[1], 0
        for (x1, y1), (x2, y2) in segs:
            if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                n += 1
        return n % 2 == 0
    return at_sea


def channels(fid):
    """Documented illegal crossing channels: [(id, [lonlat, ...]), ...] (simulated history)."""
    p = os.path.join(DATA, fid, "known_paths.geojson")
    out = []
    if os.path.exists(p):
        for f in json.load(open(p))["features"]:
            pr = f["properties"]
            if pr.get("kind") == "jamming" and not pr.get("valid_from") and f["geometry"]["type"] == "LineString":
                out.append((pr.get("id"), pr, [tuple(c) for c in f["geometry"]["coordinates"]]))
    return out


def densify(line, step_km=0.1):
    pts = []
    for a, b in zip(line, line[1:]):
        n = max(1, int(km(a, b) / step_km))
        pts += [(a[0] + (b[0] - a[0]) * q / n, a[1] + (b[1] - a[1]) * q / n) for q in range(n)]
    pts.append(tuple(line[-1]))
    return [key(p) for p in pts]


def build(fid, use_cache=True):
    ins = _inputs(fid)
    os.makedirs(NET_CACHE, exist_ok=True)
    cp = os.path.join(NET_CACHE, f"{fid}.pkl")
    if use_cache and os.path.exists(cp):
        c = pickle.load(open(cp, "rb"))
        if c.get("inputs") == ins and c.get("version") == VERSION:
            return c["net"]
    NET = {}

    def add(a, b, kind):
        if a == b:
            return
        d = km(a, b)
        old = NET.get(a, {}).get(b)
        if old and old[1] != "link" and kind == "link":
            return
        NET.setdefault(a, {})[b] = (d, kind)
        NET.setdefault(b, {})[a] = (d, kind)

    seen = set()
    for fn, _ in ins:
        if not fn.startswith(OSM_CACHE):
            continue
        for el in json.load(open(fn)).get("elements", []):
            if el.get("id") in seen:
                continue
            seen.add(el.get("id"))
            hw = el.get("tags", {}).get("highway", "")
            if hw not in WAY_KINDS:
                continue
            g = [key((q["lon"], q["lat"])) for q in el.get("geometry", [])]
            for a, b in zip(g, g[1:]):
                add(a, b, hw.replace("_link", ""))
    osm_nodes = set(NET)
    extra, ends = set(), set()
    sea = sea_test(fid)
    for cid, _, line in channels(fid):
        d = [n for n in densify(line) if not sea(n)]  # a channel's sea part is not a way
        if len(d) >= 2:
            ends.update((d[0], d[-1]))
        for a, b in zip(d, d[1:]):
            add(a, b, "channel")
        extra.update(d)
    t1r = os.path.join(DATA, fid, "t1_real.geojson")
    if os.path.exists(t1r):
        for f in json.load(open(t1r))["features"]:
            if f["properties"].get("details", {}).get("linear"):
                ring = [tuple(v) for v in f["geometry"]["coordinates"][0]]
                a, b = max(((u, v) for u in ring for v in ring), key=lambda uv: km(*uv))
                d = densify([a, b], 0.05)
                for u, v in zip(d, d[1:]):
                    add(u, v, "s2")
                extra.update(d)
    # spatial index of nodes (0.01 deg cells)
    grid = {}
    for n in NET:
        grid.setdefault((int(n[0] * 100), int(n[1] * 100)), []).append(n)

    def near(p, r_km, pool):
        gx, gy = int(p[0] * 100), int(p[1] * 100)
        out, w = [], 1 if r_km <= 0.5 else 2
        for i in range(-w, w + 1):
            for j in range(-w, w + 1):
                for m in grid.get((gx + i, gy + j), ()):
                    if m != p and m in pool and km(m, p) <= r_km:
                        out.append(m)
        return out

    for n in list(extra):
        c = near(n, LINK_END_KM if n in ends else LINK_EXTRA_KM, osm_nodes)
        if c:
            add(n, min(c, key=lambda m: km(m, n)), "link")
    allnodes = set(NET)
    for n in list(NET):
        if len(NET[n]) == 1:
            c = [m for m in near(n, LINK_DEAD_KM, allnodes) if m not in NET[n]]
            if c:
                add(n, min(c, key=lambda m: km(m, n)), "link")
    pickle.dump({"inputs": ins, "version": VERSION, "net": NET}, open(cp, "wb"))
    return NET


def official(NET, n):
    return any(k in OFFICIAL_KINDS for _, k in NET.get(n, {}).values())


if __name__ == "__main__":
    import sys
    for fid in sys.argv[1:] or ["strandzha", "blacksea", "evros", "podlasie"]:
        N = build(fid, use_cache=False)
        kinds = {}
        for a in N:
            for b, (d, k) in N[a].items():
                if a < b:
                    kinds[k] = kinds.get(k, 0) + d
        print(fid, len(N), "nodes", {k: round(v, 1) for k, v in sorted(kinds.items(), key=lambda x: -x[1])})
