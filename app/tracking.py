import asyncio
import json
import math
import time
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from . import config as cfg
from .auth import User, check
from .db import transaction
from .geo import km
from .orders import get_order

router = APIRouter(tags=["Tracking"])
TERMINAL = {"CANCELLED", "DELIVERED"}


def get_tracking(db, order, now):
    status = order["status"]
    result = dict(id=order["id"], status=status, paid=bool(order["paid"]),
                  rider_id=order["rider_id"], location=None, seen_at=None,
                  eta_seconds=0 if status == "DELIVERED" else None, stale=False)
    if not order["rider_id"] or status in TERMINAL:
        return result
    point = db.execute("""SELECT p.* FROM positions p JOIN actors a ON a.pk=p.pk
                          WHERE a.id=?""", (order["rider_id"],)).fetchone()
    if not point or now - point["seen_at"] >= cfg.FRESH_SECONDS:
        result["stale"] = True
        return result
    here = (point["lat"], point["lng"])
    target = (order["lat"], order["lng"])
    if status == "READY":
        pickup = tuple(db.execute("SELECT lat,lng FROM actors WHERE id=?",
                                  (order["restaurant_id"],)).fetchone())
        distance = km(*here, *pickup) + km(*pickup, *target)
        overhead = 120
    else:
        distance, overhead = km(*here, *target), 0
    result.update(location=dict(lat=here[0], lng=here[1]), seen_at=point["seen_at"],
                  eta_seconds=overhead + math.ceil(distance * 1.25 * 3600 / 20))
    return result


def snapshot(oid, actor):
    with transaction() as db:
        return get_tracking(db, get_order(db, oid, actor), time.time())


@router.get("/api/orders/{id}/track", response_class=StreamingResponse,
            responses={200: {"description": "Latest state followed by tracking changes",
                             "content": {"text/event-stream": {"schema": {"type": "string"}}}}})
async def track(id: str, actor: User, request: Request):
    """Bearer-authenticated SSE. Reconnect for the latest snapshot."""
    check(actor, {"customer", "admin"})
    first = await run_in_threadpool(snapshot, id, actor)

    async def stream():
        current, previous, last = first, None, time.monotonic()
        while time.time() < actor["exp"] and not await request.is_disconnected():
            if current != previous:
                yield "event: tracking\ndata: " + json.dumps(current, separators=(",", ":")) + "\n\n"
                previous, last = current, time.monotonic()
            elif time.monotonic() - last > 12:
                yield ": keepalive\n\n"
                last = time.monotonic()
            if current["status"] in TERMINAL:
                return
            await asyncio.sleep(0.5)
            current = await run_in_threadpool(snapshot, id, actor)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache, no-transform",
                                      "X-Accel-Buffering": "no"})
