import random
import time
from fastapi import APIRouter
from .auth import User, check, fail, token
from .db import transaction, uid
from .geo import ping
from .models import Actors, Point, Seed
from . import config as cfg

router = APIRouter(tags=["Actors"])


@router.post("/api/eval/actors", response_model=Actors)
def seed(body: Seed):
    """Create disposable accounts, only when ENABLE_EVAL=1."""
    if not cfg.EVAL:
        fail(404, "not_found", "Route disabled")
    result = {"riders": [], "restaurants": [], "customers": []}
    with transaction(True) as db:
        for group in result:
            role = group[:-1]
            for _ in range(getattr(body, group)):
                subject = uid()
                delta = 0.001 if role == "rider" else 0
                lat = min(90, max(-90, body.near.lat + random.uniform(-delta, delta)))
                lng = min(180, max(-180, body.near.lng + random.uniform(-delta, delta)))
                pk = db.execute("INSERT INTO actors(id,role,lat,lng) VALUES(?,?,?,?)",
                                (subject, role, lat, lng)).lastrowid
                info = {"id": subject, "token": token(subject, role)}
                if role == "rider":
                    info["capacity"] = body.rider_capacity
                    db.executemany("INSERT INTO slots VALUES(?,?)",
                                   [(subject, s+1) for s in range(body.rider_capacity)])
                    ping(db, pk, lat, lng, time.time())
                result[group].append(info)
    return result


@router.post("/api/riders/{id}/location")
def location(id: str, point: Point, actor: User):
    check(actor, {"rider"}, id)
    with transaction(True) as db:
        rider = db.execute("SELECT pk FROM actors WHERE id=? AND role='rider'", (id,)).fetchone()
        if not rider:
            fail(404, "not_found", "Rider not found")
        now = time.time()
        ping(db, rider["pk"], point.lat, point.lng, now)
    return {"ok": True, "seen_at": now}
