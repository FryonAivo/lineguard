"""Land cover around every post (and where the UAV loses the vehicle) from ESA WorldCover 2021 v200.

ESA WorldCover is a 10 m global land-cover map produced by ESA from Copernicus Sentinel-1 and Sentinel-2 data
(public COGs on AWS Open Data, CC BY 4.0). We read the ~30 m overview, which is plenty for 1 km neighbourhoods.
Writes data/<field>/landcover.json. Usage: python3 sim/landcover.py <cache_dir>
"""
import json, math, os, sys, urllib.request
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{n}_Map.tif"
FIELDS = ["strandzha", "blacksea", "evros", "podlasie"]
CLASSES = {10: "tree", 20: "shrub", 30: "grass", 40: "crop", 50: "built", 60: "bare", 70: "snow", 80: "water", 90: "wetland", 95: "mangrove", 100: "moss"}
LEVEL = 2  # overview index: 9000 px per 3 degrees (~30 m)
R_KM = 1.0

_cache = {}


def tile_name(lat, lon):
    la, lo = math.floor(lat / 3) * 3, math.floor(lon / 3) * 3
    return f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}", la, lo


def tile(lat, lon, cache):
    n, la, lo = tile_name(lat, lon)
    if n not in _cache:
        p = os.path.join(cache, n + ".tif")
        if not os.path.exists(p):
            print("download", n)
            urllib.request.urlretrieve(URL.format(n=n), p + ".part")
            os.replace(p + ".part", p)
        im = Image.open(p)
        im.seek(LEVEL)
        im.load()
        _cache[n] = (im, la, lo)
    return _cache[n]


def shares(lon, lat, cache, r_km=R_KM):
    im, la, lo = tile(lat, lon, cache)
    W = im.size[0]
    px_deg = W / 3.0
    dy = r_km / 111.32 * px_deg
    dx = r_km / (111.32 * math.cos(math.radians(lat))) * px_deg
    cx, cy = (lon - lo) * px_deg, (la + 3 - lat) * px_deg
    crop = im.crop((int(cx - dx), int(cy - dy), int(cx + dx) + 1, int(cy + dy) + 1))
    w, h = crop.size
    pix = crop.load()
    cnt, tot = {}, 0
    for j in range(h):
        for i in range(w):
            if ((i - w / 2) / (w / 2)) ** 2 + ((j - h / 2) / (h / 2)) ** 2 <= 1:
                v = pix[i, j]
                if v == 0:
                    continue
                cnt[v] = cnt.get(v, 0) + 1
                tot += 1
    return {CLASSES.get(k, str(k)): round(100 * v / tot, 1) for k, v in sorted(cnt.items(), key=lambda kv: -kv[1])} if tot else {}


def main(cache):
    os.makedirs(cache, exist_ok=True)
    for fid in FIELDS:
        posts = json.load(open(os.path.join(ROOT, "data", fid, "posts.geojson")))
        out = {"source": "ESA WorldCover 10 m 2021 v200 (ESA, from Copernicus Sentinel-1/2; CC BY 4.0), read at ~30 m",
               "radius_km": R_KM, "posts": {}}
        for f in posts["features"]:
            lon, lat = f["geometry"]["coordinates"]
            out["posts"][f["properties"]["id"]] = shares(lon, lat, cache)
        tl = json.load(open(os.path.join(ROOT, "data", fid, "timeline.json")))
        lost = next((fr for fr in tl["frames"] if fr.get("uav") and str(fr["uav"].get("phase", "")).startswith("lock lost")), None)
        if lost:
            lon, lat = lost["uav"]["pos"]
            out["lock_loss"] = {"time": lost["t"], "pos": [lon, lat], "radius_km": 0.3, "shares": shares(lon, lat, cache, 0.3)}
        trees = sorted(v.get("tree", 0) for v in out["posts"].values())
        out["posts_tree_median"] = trees[len(trees) // 2] if trees else None
        json.dump(out, open(os.path.join(ROOT, "data", fid, "landcover.json"), "w"), indent=1)
        print(fid, "median tree cover around posts", out["posts_tree_median"], "lock loss", out.get("lock_loss", {}).get("shares"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/worldcover")
