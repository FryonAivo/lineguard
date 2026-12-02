"""Build the "border map only" field (data/strandzha-map/) from the Strandzha field.

Same real border line, AOI, posts, grid, terrain context and real Galileo / Sentinel pass panels,
but a quiet night: no threat actors, no T2 detections, no T1 corridor prior or change polygons,
no localisation, no cues, no tasking, no UAV, no history, no patrols. Posts report idle,
nominal readings (simulated, seeded). Run after sim/simulate.py:

    python3 c2_system/sim/map_only.py
"""
import json
import os
import random
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data")
SRC, DST = "strandzha", "strandzha-map"
SEED = 7


def rd(name):
    with open(os.path.join(DATA, SRC, name)) as f:
        return json.load(f)


def wr(name, obj):
    with open(os.path.join(DATA, DST, name), "w") as f:
        json.dump(obj, f, separators=(",", ":"))


def main():
    os.makedirs(os.path.join(DATA, DST), exist_ok=True)
    # Static, real or infrastructure layers: copied as they are.
    for name in ("aoi.geojson", "border.geojson", "posts.geojson", "landcover.json", "galileo.json", "passes.json"):
        shutil.copyfile(os.path.join(DATA, SRC, name), os.path.join(DATA, DST, name))

    # Grid: flat base prior everywhere (no T1 corridor).
    grid = rd("grid.geojson")
    base = min(f["properties"]["prior"] for f in grid["features"])
    for f in grid["features"]:
        f["properties"]["prior"] = base
    wr("grid.geojson", grid)

    # No detections of any tier, no incident history, no patrol routes.
    empty = {"type": "FeatureCollection", "features": []}
    for name in ("t1.geojson", "t1_real.geojson", "known_paths.geojson", "patrols.geojson"):
        wr(name, empty)

    # Context: keep the real OSM roads and settlements, drop the scripted benign route.
    ctx = rd("context.geojson")
    ctx["features"] = [f for f in ctx["features"] if f["properties"].get("kind") in ("road", "settlement")]
    wr("context.geojson", ctx)

    # Timeline: same clock and posts, every post idle.
    tl = rd("timeline.json")
    rng = random.Random(SEED)
    meta = tl["meta"]
    meta["scenario"] = "Strandzha border map (no activity)"
    meta["site"] = {**meta["site"], "id": DST, "name": "Strandzha · border map only"}
    meta["actors"] = []
    meta["stats"] = {"first_cue": None, "n_taskings": 0, "n_posts": len(tl["posts"])}
    meta["map_only"] = True
    meta.pop("geofence", None)
    for p in tl["posts"]:
        p["baseline"] = [0] * len(p.get("baseline", []))
    for fr in tl["frames"]:
        fr["posts"] = [[rng.choice((0, 0, 0, 1, 2)), round(rng.gauss(45.2, 0.6), 1), 1, "OK",
                        round(abs(rng.gauss(0, 1.5)), 1), 0, None, None] for _ in tl["posts"]]
        fr.update({"patrol": None, "actors": [], "loc": None, "loc_poly": None, "cells": {}, "track": None,
                   "uav": None, "uav_fixed_point": None, "friendlies": [], "bft": None, "ctx": None})
    tl["events"] = []
    wr("timeline.json", tl)
    print(f"data/{DST}: {len(tl['posts'])} posts, {len(tl['frames'])} frames, 0 events")


if __name__ == "__main__":
    main()
