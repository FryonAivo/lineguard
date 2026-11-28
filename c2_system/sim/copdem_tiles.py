"""Build MapLibre terrain tiles (Terrarium RGB encoding) from the Copernicus DEM GLO-30.

Source: Copernicus DEM GLO-30 (ESA / Copernicus, (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH
2014-2018, provided under COPERNICUS by the European Union and ESA), public COGs on the AWS Open Data registry.
Output: data/dem/{z}/{x}/{y}.png for every field's map bounds (bounds padded like the 2D map lock).
Needs only Pillow. Usage: python3 sim/copdem_tiles.py <cache_dir>   (cache keeps the 1x1 degree source tiles)
"""
import json, math, os, sys, urllib.request
from PIL import Image, ImageMath

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = "https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif"
ZOOMS = range(8, 12)  # z8..z11; MapLibre overzooms above that
FIELDS = ["strandzha", "blacksea", "evros", "podlasie"]


def walk(c):
    if isinstance(c[0], (int, float)):
        yield c
    else:
        for x in c:
            yield from walk(x)


def field_bounds(fid):
    a = json.load(open(os.path.join(ROOT, "data", fid, "aoi.geojson")))
    pts = [p for f in a["features"] for p in walk(f["geometry"]["coordinates"])]
    w, e = min(p[0] for p in pts), max(p[0] for p in pts)
    s, n = min(p[1] for p in pts), max(p[1] for p in pts)
    dx, dy = (e - w) * 0.25, (n - s) * 0.25  # a bit more than the 2D lock's 15 % pad
    return w - dx, s - dy, e + dx, n + dy


def tile_name(lat, lon):
    ns, ew = ("N" if lat >= 0 else "S"), ("E" if lon >= 0 else "W")
    return f"Copernicus_DSM_COG_10_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM"


def get_src(lat, lon, cache):
    n = tile_name(lat, lon)
    p = os.path.join(cache, n + ".tif")
    if not os.path.exists(p):
        try:
            urllib.request.urlretrieve(SRC.format(n=n), p + ".part")
            os.replace(p + ".part", p)
        except Exception as ex:  # sea-only cells have no tile
            print("  no tile", n, ex)
            open(p + ".none", "w").close()
            return None
    if os.path.exists(p + ".none"):
        return None
    im = Image.open(p)
    im.load()
    im = im.convert("F")
    # z11 pixels are ~57 m at these latitudes: keep the source at ~60 m to save memory
    return im.resize((im.size[0] // 2, im.size[1] // 2), Image.BILINEAR)


def lonlat_of(z, x, y):
    n = 2 ** z
    lon = x / n * 360 - 180
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lon, lat


def main(cache):
    os.makedirs(cache, exist_ok=True)
    out = os.path.join(ROOT, "data", "dem")
    boxes = [field_bounds(f) for f in FIELDS]
    srcs = {}
    for (w, s, e, n) in boxes:
        for lat in range(math.floor(s), math.floor(n) + 1):
            for lon in range(math.floor(w), math.floor(e) + 1):
                if (lat, lon) not in srcs:
                    print("source", tile_name(lat, lon))
                    srcs[(lat, lon)] = get_src(lat, lon, cache)
    count = 0
    for z in ZOOMS:
        n2 = 2 ** z
        tiles = set()
        for (w, s, e, n) in boxes:
            x0, x1 = int((w + 180) / 360 * n2), int((e + 180) / 360 * n2)
            ty = lambda lat: int((1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n2)
            for x in range(x0, x1 + 1):
                for y in range(ty(n), ty(s) + 1):
                    tiles.add((x, y))
        for (x, y) in sorted(tiles):
            tile = Image.new("F", (256, 256), 0.0)
            # resample row bands so the Mercator stretch within a tile is respected
            for band in range(0, 256, 32):
                lonw, latn = lonlat_of(z, x, y + band / 256)
                lone, lats = lonlat_of(z, x + 1, y + (band + 32) / 256)
                for (lat, lon), im in srcs.items():
                    if im is None:
                        continue
                    # source cell covers lon..lon+1, lat..lat+1; pixel 0,0 = NW corner
                    cw, ce, cs, cn = max(lonw, lon), min(lone, lon + 1), max(lats, lat), min(latn, lat + 1)
                    if cw >= ce or cs >= cn:
                        continue
                    W, H = im.size
                    box = ((cw - lon) * W, (lat + 1 - cn) * H, (ce - lon) * W, (lat + 1 - cs) * H)
                    px0 = round((cw - lonw) / (lone - lonw) * 256)
                    px1 = round((ce - lonw) / (lone - lonw) * 256)
                    py0 = band + round((latn - cn) / (latn - lats) * 32)
                    py1 = band + round((latn - cs) / (latn - lats) * 32)
                    if px1 <= px0 or py1 <= py0:
                        continue
                    part = im.resize((px1 - px0, py1 - py0), Image.BILINEAR, box=box)
                    tile.paste(part, (px0, py0))
            # Terrarium: h = R*256 + G + B/256 - 32768
            ev = ImageMath.unsafe_eval if hasattr(ImageMath, "unsafe_eval") else ImageMath.eval
            v = ev("max(a, 0.0) + 32768.0", a=tile)
            r = ev("int(v / 256.0)", v=v)
            g = ev("int(v) - r * 256", v=v, r=r)
            b = ev("int((v - int(v)) * 256.0)", v=v)
            rgb = Image.merge("RGB", [x.convert("L") for x in (r, g, b)])
            d = os.path.join(out, str(z), str(x))
            os.makedirs(d, exist_ok=True)
            rgb.save(os.path.join(d, f"{y}.png"), optimize=True)
            count += 1
        print(f"z{z}: {len(tiles)} tiles")
    json.dump({"source": "Copernicus DEM GLO-30 (ESA/Copernicus; (c) DLR e.V. 2010-2014 and (c) Airbus Defence and Space GmbH 2014-2018, provided under COPERNICUS by the European Union and ESA)",
               "encoding": "terrarium", "minzoom": min(ZOOMS), "maxzoom": max(ZOOMS), "tiles": count,
               "bounds": boxes}, open(os.path.join(out, "meta.json"), "w"), indent=1)
    print("done", count)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/copdem")
