"""The R-tree prefilter is approximate. Final distance uses full-precision points."""
from math import asin, cos, degrees, radians, sin, sqrt
from . import config as cfg

EARTH_KM = 6371.0088


def ping(db, pk, lat, lng, now):
    db.execute("""INSERT INTO positions VALUES(?,?,?,?)
        ON CONFLICT(pk) DO UPDATE SET lat=excluded.lat,lng=excluded.lng,seen_at=excluded.seen_at""",
               (pk, lat, lng, now))
    db.execute("INSERT OR REPLACE INTO geo VALUES(?,?,?,?,?)", (pk, lat, lat, lng, lng))


def km(lat, lng, other_lat, other_lng):
    x = sin(radians(other_lat - lat) / 2)**2
    y = cos(radians(lat)) * cos(radians(other_lat)) * sin(radians(other_lng - lng) / 2)**2
    return 2 * EARTH_KM * asin(sqrt(min(1.0, max(0.0, x + y))))


def nearest(db, lat, lng, now, excluded, demo_rider=None):
    angle = cfg.RADIUS / EARTH_KM
    dy = degrees(angle)
    dx = 180 if abs(lat) + dy >= 90 else degrees(asin(min(1, sin(angle)/cos(radians(lat)))))
    # Near the date line, keep the latitude filter and let Haversine handle wraparound.
    if abs(lng) + dx >= 180:
        dx = 360
    rows = db.execute("""
        SELECT a.id,p.lat,p.lng,
            (SELECT min(number) FROM slots s WHERE s.rider_id=a.id
             AND NOT EXISTS (SELECT 1 FROM offers f
              WHERE f.rider_id=s.rider_id AND f.slot=s.number
              AND f.state IN ('PENDING','ACCEPTED'))) AS slot
        FROM geo g CROSS JOIN positions p ON p.pk=g.pk
        CROSS JOIN actors a ON a.pk=p.pk
        WHERE g.min_lat<=? AND g.max_lat>=? AND g.min_lng<=? AND g.max_lng>=?
        AND p.seen_at>? AND a.role='rider'
        AND ((? IS NOT NULL AND a.id=?) OR
             (? IS NULL AND NOT EXISTS(SELECT 1 FROM demo_sessions ds WHERE ds.rider=a.id)))
    """, (lat + dy, lat - dy, lng + dx, lng - dx, now - cfg.FRESH_SECONDS,
          demo_rider, demo_rider, demo_rider))
    best = None
    for row in rows:
        if row["id"] in excluded or row["slot"] is None:
            continue
        distance = km(lat, lng, row["lat"], row["lng"])
        candidate = (distance, row["id"], row["slot"])
        if distance <= cfg.RADIUS and (best is None or candidate < best):
            best = candidate
    return best
