"""Real T1 change detection: Sentinel-2 L2A NDVI difference over a field, year on year, same season.

Data: Copernicus Sentinel-2 L2A from the public "Sentinel-2 COGs" open dataset on AWS (Element 84 Earth Search STAC),
no account needed. Contains modified Copernicus Sentinel data [2025, 2026].
Method (simple and explainable):
  NDVI = (B08 - B04) / (B08 + B04) on the 20 m overview, valid pixels from the scene classification (SCL 4/5),
  loss where NDVI(old) > 0.65 and NDVI(old) - NDVI(new) > 0.3, only on forest (ESA WorldCover tree class),
  connected areas of >= MIN_PX pixels become change polygons (convex hull), tagged linear when elongated.
Only the overview tiles of each COG are downloaded (HTTP range requests into a sparse local file).
Writes data/<field>/t1_real.geojson. Usage: python3 sim/t1_ndvi.py <cache_dir> [worldcover_cache_dir] [field,field]
"""
import json, math, os, struct, sys, urllib.request
from PIL import Image, ImageMath

Image.MAX_IMAGE_PIXELS = None
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
STAC = "https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/"
SEARCH = "https://earth-search.aws.element84.com/v1/search"
# per field: (MGRS tile, before date, [after dates]), same season a year apart, picked for low cloud.
# A pixel only counts as loss when it shows in every "after" scene, which removes one-off haze, shadow and
# wet/dry flukes and keeps persistent clearings.
CONFIG = {
    "strandzha": [("35TMG", "2025-08-22", ["2026-08-22", "2026-08-17"]), ("35TNG", "2025-08-21", ["2026-08-06", "2026-08-24"])],
    "blacksea": [("35TNH", "2025-08-21", ["2026-08-24", "2026-09-05"])],
    "evros": [("35TMG", "2025-08-22", ["2026-08-22", "2026-08-17"]), ("35TMF", "2025-08-22", ["2026-08-22", "2026-08-12"])],
    "podlasie": [("34UFD", "2025-07-02", ["2026-06-27", "2026-07-26"]), ("34UFE", "2025-07-02", ["2026-06-27", "2026-08-06"])],
}


def scene_id(tile, day):
    """The scene of that tile on that day with the fewest no-data pixels."""
    body = {"collections": ["sentinel-2-l2a"], "datetime": f"{day}T00:00:00Z/{day}T23:59:59Z",
            "query": {"grid:code": {"eq": "MGRS-" + tile}}, "limit": 10}
    r = urllib.request.Request(SEARCH, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    fs = json.load(urllib.request.urlopen(r, timeout=60))["features"]
    if not fs:
        raise SystemExit(f"no scene for {tile} on {day}")
    return min(fs, key=lambda f: (f["properties"].get("s2:nodata_pixel_percentage", 0), f["properties"]["eo:cloud_cover"]))["id"]
MIN_PX = 6          # 6 x 20 m pixels = 0.24 ha
NDVI_OLD = 0.65
D_NDVI = 0.3
EV = ImageMath.unsafe_eval if hasattr(ImageMath, "unsafe_eval") else ImageMath.eval


def get(url, rng=None):
    req = urllib.request.Request(url, headers={"Range": f"bytes={rng[0]}-{rng[1]}"} if rng else {})
    return urllib.request.urlopen(req, timeout=120).read()


def ifds(head):
    """Parse classic little-endian TIFF IFDs from the header bytes: list of {tag: (type, count, value_or_offset)}."""
    assert head[:4] == b"II*\x00"
    off = struct.unpack("<I", head[4:8])[0]
    out = []
    while off and off + 2 < len(head):
        n = struct.unpack("<H", head[off:off + 2])[0]
        tags = {}
        for k in range(n):
            e = head[off + 2 + 12 * k: off + 14 + 12 * k]
            tag, typ, cnt = struct.unpack("<HHI", e[:8])
            tags[tag] = (typ, cnt, e[8:12])
        out.append(tags)
        off = struct.unpack("<I", head[off + 2 + 12 * n: off + 6 + 12 * n])[0]
    return out


def arr(head, ent):
    typ, cnt, raw = ent
    fmt, sz = {3: ("H", 2), 4: ("I", 4), 16: ("Q", 8)}[typ]
    if cnt * sz <= 4:
        return list(struct.unpack("<" + fmt * cnt, raw[:cnt * sz]))
    o = struct.unpack("<I", raw)[0]
    return list(struct.unpack("<" + fmt * cnt, head[o:o + cnt * sz]))


def fetch_level(url, path, level):
    """Download only the header and the tiles of one IFD into a sparse file that Pillow can open."""
    if os.path.exists(path + ".ok"):
        return
    head = get(url, (0, 2 ** 20 - 1))
    tags = ifds(head)[level]
    offs, cnts = arr(head, tags[324]), arr(head, tags[325])
    with open(path, "wb") as fh:
        fh.write(head)
        spans = sorted(zip(offs, cnts))
        i = 0
        while i < len(spans):  # merge neighbouring tiles into one request
            a, b = spans[i][0], spans[i][0] + spans[i][1]
            j = i + 1
            while j < len(spans) and spans[j][0] <= b + 65536 and spans[j][0] + spans[j][1] - a < 32 * 2 ** 20:
                b = max(b, spans[j][0] + spans[j][1]); j += 1
            fh.seek(a); fh.write(get(url, (a, b - 1)))
            i = j
    open(path + ".ok", "w").close()


def band(item, name, level, cache):
    url = item["assets"][name]["href"]
    p = os.path.join(cache, f"{item['id']}_{name}_L{level}.tif")
    fetch_level(url, p, level)
    im = Image.open(p)
    im.seek(level)
    im.load()
    return im


def utm_to_ll(E, N, zone):
    """Inverse transverse Mercator (WGS84), northern hemisphere."""
    a, f = 6378137.0, 1 / 298.257223563
    k0, e2 = 0.9996, f * (2 - f)
    ep2 = e2 / (1 - e2)
    x, y = E - 500000.0, N
    M = y / k0
    mu = M / (a * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    p1 = mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu) + (151 * e1 ** 3 / 96) * math.sin(6 * mu)
    C1, T1 = ep2 * math.cos(p1) ** 2, math.tan(p1) ** 2
    N1 = a / math.sqrt(1 - e2 * math.sin(p1) ** 2)
    R1 = a * (1 - e2) / (1 - e2 * math.sin(p1) ** 2) ** 1.5
    D = x / (N1 * k0)
    lat = p1 - (N1 * math.tan(p1) / R1) * (D ** 2 / 2 - (5 + 3 * T1 + 10 * C1 - 4 * C1 ** 2 - 9 * ep2) * D ** 4 / 24 + (61 + 90 * T1 + 298 * C1 + 45 * T1 ** 2 - 252 * ep2 - 3 * C1 ** 2) * D ** 6 / 720)
    lon = (D - (1 + 2 * T1 + C1) * D ** 3 / 6 + (5 - 2 * C1 + 28 * T1 - 3 * C1 ** 2 + 8 * ep2 + 24 * T1 ** 2) * D ** 5 / 120) / math.cos(p1)
    return [round(math.degrees(lon) + (zone - 1) * 6 - 180 + 3, 6), round(math.degrees(lat), 6)]


def hull(pts):
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts
    cr = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cr(lo[-2], lo[-1], p) <= 0: lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cr(up[-2], up[-1], p) <= 0: up.pop()
        up.append(p)
    return lo[:-1] + up[:-1]


def walk(c):
    if isinstance(c[0], (int, float)):
        yield c
    else:
        for x in c:
            yield from walk(x)


def main(cache, wc_cache, fields):
    for f in fields:
        run_field(f, cache, wc_cache)


def run_field(FIELD, cache, wc_cache):
    os.makedirs(cache, exist_ok=True)
    PAIRS = [(scene_id(t, b), [scene_id(t, a) for a in afters]) for t, b, afters in CONFIG[FIELD]]
    print(FIELD, PAIRS)
    aoi = json.load(open(os.path.join(ROOT, "data", FIELD, "aoi.geojson")))
    pts = [p for f in aoi["features"] for p in walk(f["geometry"]["coordinates"])]
    W_, S_, E_, N_ = min(p[0] for p in pts) - 0.05, min(p[1] for p in pts) - 0.05, max(p[0] for p in pts) + 0.05, max(p[1] for p in pts) + 0.05
    sys.path.insert(0, HERE)
    import landcover  # WorldCover reader (tree class = 10)
    feats = []
    for old_id, new_ids in PAIRS:
        old = json.load(urllib.request.urlopen(STAC + old_id, timeout=60))
        news = [json.load(urllib.request.urlopen(STAC + i, timeout=60)) for i in new_ids]
        new, new_id = news[0], new_ids[0]
        zone = int(old["properties"]["proj:epsg"]) - 32600
        tr = old["assets"]["scl"]["proj:transform"]  # 20 m grid
        x0, y0, px = tr[2], tr[5], tr[0]
        print("pair", old_id, new_ids)
        ndvi = lambda it: EV("(float(n) - float(r)) / (float(n) + float(r) + 1.0)", r=band(it, "red", 1, cache), n=band(it, "nir", 1, cache))
        okv = lambda it: band(it, "scl", 0, cache).point(lambda v: 255 if v in (4, 5) else 0)
        a, v0 = ndvi(old), okv(old)
        loss, dn = None, None
        for it in news:
            b = ndvi(it)
            l1 = EV("(a > %f) * ((a - b) > %f) * 255" % (NDVI_OLD, D_NDVI), a=a, b=b).convert("L")
            l1 = EV("min(min(l, p), q)", l=l1, p=v0, q=okv(it)).convert("L")
            loss = l1 if loss is None else EV("min(x, y)", x=loss, y=l1).convert("L")
            if dn is None:
                dn = EV("a - b", a=a, b=b)
        W, H = loss.size
        lp, dp = loss.load(), dn.load()
        on = set()
        for j in range(H):
            for i in range(W):
                if lp[i, j]:
                    on.add((i, j))
        print("  loss pixels", len(on))
        seen = set()
        for start in list(on):
            if start in seen:
                continue
            comp, stack = [], [start]
            seen.add(start)
            while stack:
                i, j = stack.pop(); comp.append((i, j))
                for di in (-1, 0, 1):
                    for dj in (-1, 0, 1):
                        q = (i + di, j + dj)
                        if q in on and q not in seen:
                            seen.add(q); stack.append(q)
            if len(comp) < MIN_PX:
                continue
            cx = sum(p[0] for p in comp) / len(comp); cy = sum(p[1] for p in comp) / len(comp)
            lon, lat = utm_to_ll(x0 + (cx + 0.5) * px, y0 - (cy + 0.5) * px, zone)
            if not (W_ <= lon <= E_ and S_ <= lat <= N_):
                continue
            tree = landcover.shares(lon, lat, wc_cache, 0.06).get("tree", 0)
            if tree < 50:  # forest only: crops and meadows change every season
                continue
            hp = hull([(i + di, j + dj) for (i, j) in comp for di in (0, 1) for dj in (0, 1)])
            ring = [utm_to_ll(x0 + i * px, y0 - j * px, zone) for (i, j) in hp]
            ring.append(ring[0])
            ext = max(math.hypot(p[0] - q[0], p[1] - q[1]) for p in hp for q in hp) * px if len(hp) < 60 else None
            area_ha = len(comp) * px * px / 1e4
            md = sum(dp[i, j] for i, j in comp) / len(comp)
            linear = ext is not None and ext > 150 and area_ha / max(ext, 1) * 1e4 / ext < 0.25
            feats.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}, "properties": {
                "id": f"T1R-{len(feats) + 1:03d}", "tier": 1, "type": "change", "time": new["properties"]["datetime"][:19] + "Z",
                "confidence": round(min(0.95, 0.4 + md + min(0.2, area_ha / 10)), 2),
                "source": f"Sentinel-2 L2A NDVI difference {old['properties']['datetime'][:10]} to {' and '.join(n['properties']['datetime'][:10] for n in news)} (tile {old_id.split('_')[1]})",
                "simulated": False,
                "details": {"area_ha": round(area_ha, 2), "length_m": round(ext) if ext else None, "d_ndvi": round(md, 2), "linear": linear,
                            "forest_pct": round(tree), "label": "linear clearing (possible new track)" if linear else "forest loss / clearing",
                            "old": old_id, "new": new_ids, "resolution_m": px}}})
        print("  features so far", len(feats))
    out = {"type": "FeatureCollection", "features": feats, "meta": {
        "method": f"NDVI(before) > {NDVI_OLD}, NDVI drop > {D_NDVI} in every after-scene, SCL 4/5 on all dates, forest >= 50% (WorldCover), >= {MIN_PX} px at 20 m",
        "attribution": "Contains modified Copernicus Sentinel data 2025-2026 (Sentinel-2 L2A via AWS open data); forest mask ESA WorldCover 2021"}}
    json.dump(out, open(os.path.join(ROOT, "data", FIELD, "t1_real.geojson"), "w"))
    print(FIELD, "written", len(feats), "change polygons")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/.cache/lineguard/s2"),
         sys.argv[2] if len(sys.argv) > 2 else "/tmp/worldcover",
         sys.argv[3].split(",") if len(sys.argv) > 3 else list(CONFIG))
