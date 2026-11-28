"""Real Sentinel-1 / Sentinel-2 acquisitions over each field, from the Copernicus Data Space Ecosystem catalogue.

Public OData catalogue, no account needed. Writes data/<field>/passes.json with every Sentinel-1 IW GRD and
Sentinel-2 L2A acquisition over the field's AOI in the last DAYS days (one entry per sensing time and platform),
with cloud cover for Sentinel-2. Usage: python3 sim/cdse_passes.py
"""
import json, os, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
API = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"
FIELDS = ["strandzha", "blacksea", "evros", "podlasie"]
DAYS = 60


def walk(c):
    if isinstance(c[0], (int, float)):
        yield c
    else:
        for x in c:
            yield from walk(x)


def bbox(fid):
    a = json.load(open(os.path.join(ROOT, "data", fid, "aoi.geojson")))
    pts = [p for f in a["features"] for p in walk(f["geometry"]["coordinates"])]
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


def query(col, extra, poly, since):
    out, skip = [], 0
    while True:
        f = (f"Collection/Name eq '{col}' and OData.CSC.Intersects(area=geography'SRID=4326;{poly}') "
             f"and ContentDate/Start gt {since}{extra}")
        q = urllib.parse.urlencode({"$filter": f, "$orderby": "ContentDate/Start desc", "$top": "100", "$skip": str(skip), "$expand": "Attributes"})
        d = json.load(urllib.request.urlopen(f"{API}?{q}", timeout=60))
        out += d["value"]
        if len(d["value"]) < 100:
            return out
        skip += 100


def main():
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    for fid in FIELDS:
        w, s, e, n = bbox(fid)
        poly = f"POLYGON(({w} {s},{e} {s},{e} {n},{w} {n},{w} {s}))"
        passes = {}
        for mission, col, extra in [("S1", "SENTINEL-1", " and contains(Name,'IW_GRDH')"), ("S2", "SENTINEL-2", " and contains(Name,'MSIL2A')")]:
            for p in query(col, extra, poly, since):
                t = p["ContentDate"]["Start"][:19] + "Z"
                plat = p["Name"][:3]
                key = (mission, plat, t[:16])
                attrs = {a["Name"]: a.get("Value") for a in p.get("Attributes", [])}
                cc = attrs.get("cloudCover")
                rec = passes.setdefault(key, {"mission": mission, "platform": plat, "time": t, "products": 0,
                                               "orbit_dir": attrs.get("orbitDirection"), "cloud_pct": None, "tiles": []})
                rec["products"] += 1
                if cc is not None:
                    rec["cloud_pct"] = round(cc if rec["cloud_pct"] is None else min(rec["cloud_pct"], cc), 1)
                if mission == "S2":
                    tile = p["Name"].split("_")[5] if len(p["Name"].split("_")) > 5 else None
                    if tile and tile not in rec["tiles"]:
                        rec["tiles"].append(tile)
        lst = sorted(passes.values(), key=lambda r: r["time"], reverse=True)
        out = {"source": "Copernicus Data Space Ecosystem catalogue (catalogue.dataspace.copernicus.eu), real acquisitions",
               "fetched": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "days": DAYS, "bbox": [w, s, e, n], "passes": lst}
        json.dump(out, open(os.path.join(ROOT, "data", fid, "passes.json"), "w"), indent=1)
        print(fid, "S1", sum(r["mission"] == "S1" for r in lst), "S2", sum(r["mission"] == "S2" for r in lst))


if __name__ == "__main__":
    main()
