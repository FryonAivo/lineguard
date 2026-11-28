"""Real Galileo satellites over each field during the Day 0 recording.

Reads the IGS merged multi-GNSS broadcast navigation file for the day (RINEX 3, public, no login:
igs.bkg.bund.de/root_ftp/IGS/BRDC/<yyyy>/<doy>/BRDC00IGS_R_<yyyy><doy>0000_01D_MN.rnx.gz), takes the Galileo
I/NAV ephemerides as broadcast, computes each satellite's position with the standard broadcast-ephemeris
algorithm (Galileo OS SIS ICD 5.1.1) and its azimuth/elevation from the field centre every 2 minutes.
Health is the signal-health and data-validity status the satellites broadcast that day.
Writes data/<field>/galileo.json. Usage: python3 sim/galileo_sky.py [cache_dir]
"""
import gzip, json, math, os, sys, urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIELDS = ["strandzha", "blacksea", "evros", "podlasie"]
MU, OMEGA_E = 3.986004418e14, 7.2921151467e-5
GPS_EPOCH = datetime(1980, 1, 6, tzinfo=timezone.utc)
LEAP = 18  # GPS/GST - UTC, seconds


def fnum(s):
    s = s.strip().replace("D", "E")
    return float(s) if s else 0.0


def parse(path):
    eph = []
    with gzip.open(path, "rt") as fh:
        lines = fh.read().splitlines()
    i = next(k for k, l in enumerate(lines) if "END OF HEADER" in l) + 1
    while i < len(lines):
        l = lines[i]
        sys_ = l[:1]
        n = {"G": 8, "E": 8, "C": 8, "J": 8, "I": 8, "R": 4, "S": 4}.get(sys_, 1)
        if sys_ == "E":
            vals = [fnum(l[23 + 19 * k: 42 + 19 * k]) for k in range(3)]
            for j in range(1, 8):
                b = lines[i + j]
                vals += [fnum(b[4 + 19 * k: 23 + 19 * k]) for k in range(4)]
            t = datetime(int(l[4:8]), int(l[9:11]), int(l[12:14]), int(l[15:17]), int(l[18:20]), int(l[21:23]), tzinfo=timezone.utc)
            names = ["af0", "af1", "af2", "iod", "crs", "dn", "m0", "cuc", "e", "cus", "sqa", "toe", "cic", "om0", "cis", "i0", "crc", "w",
                     "omd", "idot", "src", "week", "sp1", "sisa", "health", "bgda", "bgdb", "ttm", "sp2", "sp3", "sp4"]
            r = dict(zip(names, vals))
            r["prn"], r["toc"] = l[:3], t
            eph.append(r)
        i += n
    return eph


def sat_ecef(r, tow):
    A = r["sqa"] ** 2
    n = math.sqrt(MU / A ** 3) + r["dn"]
    tk = tow - r["toe"]
    if tk > 302400: tk -= 604800
    if tk < -302400: tk += 604800
    M = r["m0"] + n * tk
    E = M
    for _ in range(12):
        E = M + r["e"] * math.sin(E)
    v = math.atan2(math.sqrt(1 - r["e"] ** 2) * math.sin(E), math.cos(E) - r["e"])
    phi = v + r["w"]
    du = r["cus"] * math.sin(2 * phi) + r["cuc"] * math.cos(2 * phi)
    dr = r["crs"] * math.sin(2 * phi) + r["crc"] * math.cos(2 * phi)
    di = r["cis"] * math.sin(2 * phi) + r["cic"] * math.cos(2 * phi)
    u, rad, inc = phi + du, A * (1 - r["e"] * math.cos(E)) + dr, r["i0"] + di + r["idot"] * tk
    x, y = rad * math.cos(u), rad * math.sin(u)
    om = r["om0"] + (r["omd"] - OMEGA_E) * tk - OMEGA_E * r["toe"]
    return (x * math.cos(om) - y * math.cos(inc) * math.sin(om), x * math.sin(om) + y * math.cos(inc) * math.cos(om), y * math.sin(inc))


def azel(rx_ll, s):
    lon, lat = map(math.radians, rx_ll)
    a, e2 = 6378137.0, 6.69437999014e-3
    N = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
    rx = (N * math.cos(lat) * math.cos(lon), N * math.cos(lat) * math.sin(lon), N * (1 - e2) * math.sin(lat))
    d = [s[k] - rx[k] for k in range(3)]
    e = -math.sin(lon) * d[0] + math.cos(lon) * d[1]
    nn = -math.sin(lat) * math.cos(lon) * d[0] - math.sin(lat) * math.sin(lon) * d[1] + math.cos(lat) * d[2]
    u = math.cos(lat) * math.cos(lon) * d[0] + math.cos(lat) * math.sin(lon) * d[1] + math.sin(lat) * d[2]
    return (math.degrees(math.atan2(e, nn)) % 360, math.degrees(math.atan2(u, math.hypot(e, nn))))


def walk(c):
    if isinstance(c[0], (int, float)):
        yield c
    else:
        for x in c:
            yield from walk(x)


def main(cache):
    os.makedirs(cache, exist_ok=True)
    for fid in FIELDS:
        meta = json.load(open(os.path.join(ROOT, "data", fid, "timeline.json")))["meta"]
        t0 = datetime.fromisoformat(meta["start"]).astimezone(timezone.utc)
        t1 = datetime.fromisoformat(meta["end"]).astimezone(timezone.utc)
        doy = t0.timetuple().tm_yday
        name = f"BRDC00IGS_R_{t0.year}{doy:03d}0000_01D_MN.rnx.gz"
        p = os.path.join(cache, name)
        if not os.path.exists(p):
            urllib.request.urlretrieve(f"https://igs.bkg.bund.de/root_ftp/IGS/BRDC/{t0.year}/{doy:03d}/{name}", p)
        eph = [r for r in parse(p) if int(r["src"]) & 1]  # I/NAV (E1-B) records
        aoi = json.load(open(os.path.join(ROOT, "data", fid, "aoi.geojson")))
        pts = [q for f in aoi["features"] for q in walk(f["geometry"]["coordinates"])]
        ctr = [(min(q[0] for q in pts) + max(q[0] for q in pts)) / 2, (min(q[1] for q in pts) + max(q[1] for q in pts)) / 2]
        steps = []
        t = t0
        while t <= t1 + timedelta(minutes=1):
            gps = t + timedelta(seconds=LEAP)
            tow = (gps - GPS_EPOCH).total_seconds() % 604800
            sats = []
            for prn in sorted({r["prn"] for r in eph}):
                cands = [r for r in eph if r["prn"] == prn and abs((r["toc"] - gps).total_seconds()) <= 4 * 3600]
                if not cands:
                    continue
                r = min(cands, key=lambda r: abs((r["toc"] - gps).total_seconds()))
                az, el = azel(ctr, sat_ecef(r, tow))
                if el >= 5:
                    sats.append([prn, round(az, 1), round(el, 1), int(r["health"]) == 0])
            steps.append({"t": t.strftime("%Y-%m-%dT%H:%M:%SZ"), "sats": sats})
            t += timedelta(minutes=2)
        out = {"source": f"IGS broadcast navigation {name} (Galileo I/NAV as broadcast on Day 0), positions from the broadcast ephemeris",
               "centre": ctr, "step_min": 2, "steps": steps,
               "unhealthy_note": "health = signal-health/data-validity flags broadcast in the navigation message that day"}
        json.dump(out, open(os.path.join(ROOT, "data", fid, "galileo.json"), "w"))
        n = [len(s["sats"]) for s in steps]
        print(fid, "steps", len(steps), "sats in view min/max", min(n), max(n), "unhealthy:", sorted({s[0] for st in steps for s in st["sats"] if not s[3]}))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/.cache/lineguard/gnss"))
