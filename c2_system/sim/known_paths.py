#!/usr/bin/env python3
"""Build data/<field>/known_paths.geojson: the incident and route history the C2 map can toggle.

Everything here is SIMULATED (deterministic seed) or APPROXIMATE. Nothing is a real incident record.

Contents
  kind = "jamming"    Past GNSS-jamming incidents: the jammer track as the posts and UAV saw it, with date,
                      peak jamInd, posts that heard it and the outcome (confirmed / cleared / unresolved).
                      Incidents cluster on the T1 corridor, which is what a high T1 prior should mean.
  kind = "migration"  Migration / smuggling corridors as 5 km bands. Approximate: the general direction follows
                      public reporting for the field (see ROUTE_NOTE); the corridor geometry is invented.
  kind = "jamming" with valid_from on Day 0: tonight's route, which joins the history once T3 confirms it.

Usage (from c2_system/):
  python3 sim/known_paths.py [--field strandzha|blacksea|evros|podlasie|all] [--seed 7]
"""
import argparse
import json
import math
import os
import random
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_ROOT = os.path.join(HERE, '..', 'data')
FIELDS = ['strandzha', 'blacksea', 'evros', 'podlasie']
ROUTE_NOTE = {
    'strandzha': 'Eastern Mediterranean route, Turkey to Bulgaria land border',
    'evros': 'Eastern Mediterranean route, Turkey to Greece across the Evros river',
    'podlasie': 'Eastern Borders route, Belarus to Poland',
    'blacksea': 'Sea landings on the Bulgarian Black Sea coast. Rarely reported; direction is illustrative only',
}
KM_LAT = 1 / 110.57


def km_lon(lat):
    return 1 / (111.32 * math.cos(math.radians(lat)))


class Field:
    def __init__(self, fid):
        self.id, self.dir = fid, os.path.join(DATA_ROOT, fid)

    def load(self, name):
        with open(os.path.join(self.dir, name)) as f:
            return json.load(f)


class Border:
    """The border as a polyline in local km, with a normal that points to our side (where the posts are)."""

    def __init__(self, pts, posts):
        self.lat0 = sum(p[1] for p in pts) / len(pts)
        self.xy = [self.to_km(p) for p in pts]
        self.cum = [0.0]
        for a, b in zip(self.xy, self.xy[1:]):
            self.cum.append(self.cum[-1] + math.dist(a, b))
        self.posts = [self.to_km(p) for p in posts]

    def to_km(self, p):
        return p[0] / km_lon(self.lat0), p[1] / KM_LAT

    def to_ll(self, x, y):
        return [round(x * km_lon(self.lat0), 5), round(y * KM_LAT, 5)]

    def at(self, s):
        """Point, unit tangent and inland unit normal at fraction s (0-1) along the border."""
        d = s * self.cum[-1]
        i = next((k for k in range(len(self.cum) - 1) if self.cum[k + 1] >= d), len(self.xy) - 2)
        (ax, ay), (bx, by) = self.xy[i], self.xy[i + 1]
        seg = math.dist((ax, ay), (bx, by)) or 1
        f = (d - self.cum[i]) / seg
        px, py = ax + (bx - ax) * f, ay + (by - ay) * f
        # direction smoothed over a few vertices so a wiggly border does not swing the tracks around
        (qx, qy), (rx, ry) = self.xy[max(0, i - 3)], self.xy[min(len(self.xy) - 1, i + 4)]
        n = math.dist((qx, qy), (rx, ry)) or 1
        tx, ty = (rx - qx) / n, (ry - qy) / n
        nx, ny = -ty, tx
        near = sorted(self.posts, key=lambda q: math.dist(q, (px, py)))[:7]  # our side = where most nearby posts are
        if sum((qx - px) * nx + (qy - py) * ny > 0 for qx, qy in near) < len(near) / 2:
            nx, ny = -nx, -ny
        return (px, py), (tx, ty), (nx, ny)

    def nearest_s(self, p):
        x, y = self.to_km(p)
        k = min(range(len(self.xy)), key=lambda i: math.dist((x, y), self.xy[i]))
        return self.cum[k] / self.cum[-1]


def border_of(field):
    parts = []
    for f in field.load('border.geojson')['features']:
        g = f['geometry']
        parts += [g['coordinates']] if g['type'] == 'LineString' else g['coordinates']
    posts = [f['geometry']['coordinates'] for f in field.load('posts.geojson')['features']]
    return Border(chain(parts), posts)


def chain(parts):
    """Join the border's pieces into one ordered polyline by attaching the nearest piece at either end."""
    parts = [list(p) for p in parts if len(p) >= 2]
    line = parts.pop(max(range(len(parts)), key=lambda i: len(parts[i])))
    d = lambda p, q: math.hypot(p[0] - q[0], p[1] - q[1])
    while parts:
        options = []
        for i, p in enumerate(parts):
            options += [(d(line[-1], p[0]), i, 'tail', False), (d(line[-1], p[-1]), i, 'tail', True),
                        (d(line[0], p[-1]), i, 'head', False), (d(line[0], p[0]), i, 'head', True)]
        _, i, end, rev = min(options)
        p = parts.pop(i)
        p = p[::-1] if rev else p
        line = line + p if end == 'tail' else p + line
    return line


def track(rng, border, s0, out_km, in_km, n=8, drift_km=2.5):
    """A track crossing the border at fraction s0, from out_km outside to in_km inside, wandering sideways."""
    (px, py), (tx, ty), (nx, ny) = border.at(s0)
    pts, off = [], 0.0
    for i in range(n):
        d = -out_km + (out_km + in_km) * i / (n - 1)
        off += rng.uniform(-drift_km, drift_km) / n
        pts.append(border.to_ll(px + nx * d + tx * off, py + ny * d + ty * off))
    return pts


def band(center, half_km):
    """Polygon around a polyline, half_km either side (flat-earth, fine at this scale)."""
    left, right = [], []
    for i, (x, y) in enumerate(center):
        a, b = center[max(0, i - 1)], center[min(len(center) - 1, i + 1)]
        dx, dy = (b[0] - a[0]) / km_lon(y), (b[1] - a[1]) / KM_LAT
        n = math.hypot(dx, dy) or 1
        nx, ny = -dy / n * half_km, dx / n * half_km
        left.append([round(x + nx * km_lon(y), 5), round(y + ny * KM_LAT, 5)])
        right.append([round(x - nx * km_lon(y), 5), round(y - ny * KM_LAT, 5)])
    ring = left + right[::-1]
    return ring + [ring[0]]


def build(field, a, rng):
    def feature(geom_type, coords, props):
        return {'type': 'Feature', 'geometry': {'type': geom_type, 'coordinates': coords}, 'properties': {'field': field.id, **props}}

    border = border_of(field)
    tl = field.load('timeline.json')
    day0 = datetime.fromisoformat(tl['frames'][0]['t'])
    t1 = field.load('t1.geojson')['features'][0]['geometry']['coordinates']
    t1_s = border.nearest_s(t1[0])
    # only use the stretch of border the post network covers
    post_s = sorted(border.nearest_s(border.to_ll(*q)) for q in border.posts)
    s_lo, s_hi = post_s[0], post_s[-1]
    t1_s = min(s_hi, max(s_lo, t1_s))
    feats = []

    # migration corridors (approximate bands, invented geometry)
    far = s_lo + 0.25 * (s_hi - s_lo) if t1_s - s_lo > s_hi - t1_s else s_hi - 0.25 * (s_hi - s_lo)
    for name, s0, note in [('a', far, 'Inland, away from the T1-detected track'),
                           ('b', t1_s, 'Inland along the T1-detected track')]:
        c = track(rng, border, s0, 6, 22, n=14, drift_km=16)
        feats.append(feature('Polygon', [band(c, 2.5)], {
            'id': f'mig-{name}', 'kind': 'migration', 'name': f'Illustrative route {name.upper()} (invented)',
            'provenance': 'approximate', 'width_km': 5,
            'source': f'General direction from public reporting ({ROUTE_NOTE[field.id]}). Corridor geometry is invented for the demo.',
            'note': note,
        }))

    # past jamming incidents: ~60% on the T1 corridor, the rest scattered along the segment
    for _ in range(a.n):
        on_corridor = rng.random() < 0.6
        s0 = rng.gauss(t1_s, 0.012 * (s_hi - s_lo)) if on_corridor else rng.uniform(s_lo, s_hi)
        when = day0 - timedelta(days=rng.randint(12, 365))
        when = when.replace(hour=rng.choice([21, 22, 23, 0, 1, 2, 3]), minute=rng.choice([0, 10, 20, 30, 40, 50]))
        outcome = rng.choices(['confirmed', 'cleared', 'unresolved'], weights=[5, 3, 2] if on_corridor else [2, 5, 3])[0]
        inland = rng.uniform(4, 10) if outcome != 'cleared' else rng.uniform(1.5, 4)
        feats.append(feature('LineString', track(rng, border, s0, rng.uniform(1, 3), inland), {
            'id': '', 'kind': 'jamming', 'name': f'Jamming incident {when:%Y-%m-%d}',
            'provenance': 'simulated', 'date': when.isoformat(timespec='minutes'),
            'outcome': outcome, 'on_t1_corridor': on_corridor,
            'peak_jamInd': rng.randint(45, 230), 'posts_heard': rng.randint(2, 5), 'duration_min': rng.randint(8, 55),
            'note': {'confirmed': 'T3 found a vehicle on the track.',
                     'cleared': 'T3 found nothing; likely a passing jammer or a false alarm.',
                     'unresolved': 'No T3 asset was available in time.'}[outcome],
        }))

    # tonight's main-event route joins the history once it is confirmed
    conf = [e['properties'] for e in tl['events'] if e['properties']['type'] == 'confirmation'
            and e['properties']['details'].get('result') == 'CONFIRMED']
    if conf:
        c, act = conf[0], tl['meta']['actors'][0]
        feats.append(feature('LineString', act['route'], {
            'id': 'hist-day0', 'kind': 'jamming', 'name': 'Tonight: confirmed route', 'provenance': 'simulated',
            'date': c['time'][:16], 'outcome': 'confirmed', 'on_t1_corridor': True, 'valid_from': c['time'],
            'note': f"Added when T3 confirmed task {c['details']['task']} (scenario main event).",
        }))

    feats.sort(key=lambda f: (f['properties']['kind'] != 'migration', f['properties'].get('date', '')))
    k = 0
    for f in feats:  # number past incidents in date order
        if f['properties']['id'] == '':
            k += 1
            f['properties']['id'] = f'hist-{k:02d}'
    out = os.path.join(field.dir, 'known_paths.geojson')
    with open(out, 'w') as f:
        json.dump({'type': 'FeatureCollection',
                   'meta': {'simulated': True, 'seed': a.seed, 'field': field.id, 'day0': day0.isoformat(), 'route_note': ROUTE_NOTE[field.id]},
                   'features': feats}, f, separators=(',', ':'))
    n = lambda kind: sum(f['properties']['kind'] == kind for f in feats)
    print(f'{field.id}: wrote {out}: {n("jamming")} jamming tracks, {n("migration")} migration corridors')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--field', default='all', choices=FIELDS + ['all'])
    ap.add_argument('--seed', type=int, default=7)
    ap.add_argument('--n', type=int, default=16, help='number of past jamming incidents per field')
    a = ap.parse_args()
    for fid in FIELDS if a.field == 'all' else [a.field]:
        field = Field(fid)
        if os.path.exists(os.path.join(field.dir, 'timeline.json')):
            build(field, a, random.Random(f'{a.seed}-{fid}'))


if __name__ == '__main__':
    main()
