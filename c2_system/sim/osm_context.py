#!/usr/bin/env python3
"""Turn a raw Overpass JSON export (settlements + public roads) into a compact context file.

Input:  raw Overpass JSON with place=town|village|hamlet nodes and highway=primary..unclassified ways
Output: sim/context/<site>.json  {"settlements": [...], "roads": [[[lon,lat],...], ...], "source": ...}

Settlement masks are circles around the OSM place point, radius by place type (approximate built-up
extent; a real deployment would use OSM landuse=residential polygons or Copernicus GHSL/Urban Atlas).
Data (c) OpenStreetMap contributors, ODbL.
Usage: python3 sim/osm_context.py <raw.json> <site>
"""
import json
import math
import os
import sys

R_KM = {"town": 1.2, "village": 0.6, "hamlet": 0.3}


def main():
    raw, site = sys.argv[1], sys.argv[2]
    with open(raw) as f:
        d = json.load(f)
    sett, roads = [], []
    for el in d["elements"]:
        tags = el.get("tags", {})
        if el["type"] == "node" and tags.get("place") in R_KM:
            sett.append({"name": tags.get("name:en") or tags.get("name") or "unnamed", "type": tags["place"],
                         "lon": round(el["lon"], 5), "lat": round(el["lat"], 5), "r_km": R_KM[tags["place"]]})
        elif el["type"] == "way" and "geometry" in el:
            pts, last = [], None
            for g in el["geometry"]:
                p = [round(g["lon"], 5), round(g["lat"], 5)]
                if last is None or math.hypot((p[0] - last[0]) * 82, (p[1] - last[1]) * 111) > 0.1:  # keep a point every ~100 m
                    pts.append(p)
                    last = p
            if el["geometry"]:
                end = [round(el["geometry"][-1]["lon"], 5), round(el["geometry"][-1]["lat"], 5)]
                if pts[-1] != end:
                    pts.append(end)
            if len(pts) >= 2:
                roads.append({"cls": tags.get("highway"), "name": tags.get("name:en") or tags.get("name") or tags.get("ref") or "", "pts": pts})
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "context", f"{site}.json")
    with open(out, "w") as f:
        json.dump({"source": "OpenStreetMap via Overpass API, (c) OpenStreetMap contributors, ODbL",
                   "settlement_radius_note": "circle around the OSM place point, radius by type (approximate built-up area)",
                   "settlements": sett, "roads": roads}, f, separators=(",", ":"))
    print(site, len(sett), "settlements", len(roads), "roads", os.path.getsize(out), "bytes")


if __name__ == "__main__":
    main()
