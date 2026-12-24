"""Web-only walkthroughs. The admin preview is strictly scoped to one demo."""
import hashlib
import hmac
import json
import logging
import time
from fastapi import APIRouter, Depends, HTTPException
from . import config as cfg
from .auth import User, check, fail, token
from .benchmark import simulation
from .db import transaction, uid
from .dispatch import accept
from .geo import ping
from .models import Status, Input
from .orders import change, get_order, public
from .payments import apply_payment
from .support import classify_delay
from .tracking import get_tracking

KITCHEN = (26.2952, 73.0242)
HOME = (26.2811, 73.0360)


def enabled():
    if not cfg.EVAL:
        fail(404, "not_found", "Demo disabled")


router = APIRouter(prefix="/api/demo", tags=["Web demo"], dependencies=[Depends(enabled)])


class Mode(Input):
    automatic: bool = True


def group_for(db, actor):
    check(actor, {"customer"})
    group = db.execute("SELECT * FROM demo_sessions WHERE customer=? AND expires_at>?",
                       (actor["sub"], time.time())).fetchone()
    if not group:
        fail(403, "demo_only", "A web demo session is required")
    return group


@router.get("/menu")
def menu():
    return {"prices": cfg.MENU, "kitchen": KITCHEN}


@router.post("/session")
def start():
    people = {}
    with transaction(True) as db:
        now = time.time()
        for role in ("restaurant", "rider", "customer"):
            ident = uid()
            pos = HOME if role == "customer" else KITCHEN
            pk = db.execute("INSERT INTO actors(id,role,lat,lng) VALUES(?,?,?,?)",
                            (ident, role, *pos)).lastrowid
            if role == "rider":
                db.execute("INSERT INTO slots VALUES(?,1)", (ident,))
                ping(db, pk, *KITCHEN, now)
            people[role] = {"id": ident, "token": token(ident, role)}
        db.execute("INSERT INTO demo_sessions VALUES(?,?,?,?)",
                   (people["customer"]["id"], people["restaurant"]["id"],
                    people["rider"]["id"], now + 86400))
    return dict(people, expires_at=now + 86400)


@router.get("/overview")
def overview(actor: User):
    with transaction() as db:
        group = group_for(db, actor)
        now = time.time()
        rows = db.execute("""SELECT o.*,t.automatic FROM orders o LEFT JOIN demo_trips t
                            ON t.order_id=o.id WHERE customer_id=? ORDER BY created_at DESC LIMIT 50""",
                          (group["customer"],)).fetchall()
        history = []
        for row in rows:
            info = get_tracking(db, row, now)
            reason, text = classify_delay(row, info, now)
            history.append({**public(row), **info, "items": json.loads(row["items"]),
                            "created_at": row["created_at"], "automatic": bool(row["automatic"]),
                            "stage_at":row["stage_at"], "reason": reason, "evidence": text})
        offer = db.execute("""SELECT id AS offer_id,order_id,expires_at FROM offers
            WHERE rider_id=? AND state='PENDING' AND expires_at>?""", (group["rider"],now)).fetchone()
        fix = db.execute("""SELECT p.seen_at FROM positions p JOIN actors a ON p.pk=a.pk
                            WHERE a.id=?""", (group["rider"],)).fetchone()
        return {"orders": history, "offer": dict(offer) if offer else None,
                "online": bool(fix and now-fix[0] < cfg.FRESH_SECONDS), "now": now}


@router.post("/orders/{oid}/pay")
def pay(oid: str, mode: Mode, actor: User):
    """Sign only a demo customer's own test invoice. Never expose the secret to JS."""
    with transaction() as db:
        group_for(db, actor)
        order = get_order(db, oid, actor)
        if order["status"] != "PLACED":
            fail(409, "not_payable", "This order has already advanced")
    if not order["paid"]:
        raw = json.dumps({"id": "demo-"+oid, "type": "payment.succeeded",
                          "data": {"order_id":oid, "amount":order["total"]}}).encode()
        t = str(int(time.time()))
        digest = hmac.new(cfg.WEBHOOK_SECRET.encode(), t.encode()+b"."+raw, hashlib.sha256)
        apply_payment(raw, f"t={t},v1={digest.hexdigest()}")
    with transaction(True) as db:
        db.execute("INSERT OR IGNORE INTO demo_trips VALUES(?,?)", (oid,int(mode.automatic)))
    return {"paid": True}


@router.post("/orders/{oid}/mode")
def mode(oid: str, body: Mode, actor: User):
    with transaction(True) as db:
        group_for(db,actor)
        order = get_order(db,oid,actor)
        if not order["paid"] or order["status"] in ("DELIVERED","CANCELLED"):
            fail(409,"not_active","Requires an active paid demo order")
        db.execute("INSERT OR REPLACE INTO demo_trips VALUES(?,?)", (oid,int(body.automatic)))
    return {"automatic": body.automatic}


def advance(row, now):
    """Simulate only the web demo actors. All writes still use normal state guards."""
    kitchen = {"sub":row["restaurant_id"],"role":"restaurant"}
    rider = {"sub":row["courier"],"role":"rider"}
    oid, stage = row["id"], row["status"]
    age = now - row["stage_at"]
    if now >= row["expires_at"] or now - row["created_at"] > 3600:
        if stage != "PICKED_UP":
            change(oid, Status(status="CANCELLED"), kitchen)
            return
    if not row["automatic"]:
        return
    if stage == "PLACED" and age >= 3:
        change(oid, Status(status="ACCEPTED"), kitchen)
    elif stage == "ACCEPTED" and age >= 5:
        change(oid, Status(status="READY"), kitchen)
    elif stage == "READY" and not row["rider_id"] and row["pending"]:
        accept(row["courier"], row["pending"], rider)
    elif stage == "READY" and row["assigned_at"] and now - row["assigned_at"] >= 4:
        change(oid, Status(status="PICKED_UP"), rider)
    elif stage == "PICKED_UP" and age >= 31:
        change(oid, Status(status="DELIVERED"), rider)


def tick():
    now = time.time()
    with transaction() as db:
        rows = db.execute("""SELECT o.*, d.rider AS courier, d.expires_at, t.automatic,
             a.pk AS courier_pk, p.seen_at, f.id AS pending
             FROM demo_sessions d JOIN orders o ON o.customer_id=d.customer
             JOIN actors a ON a.id=d.rider JOIN positions p ON p.pk=a.pk
             LEFT JOIN demo_trips t ON t.order_id=o.id
             LEFT JOIN offers f ON f.order_id=o.id AND f.state='PENDING'
             WHERE o.status IN ('PLACED','ACCEPTED','READY','PICKED_UP')""").fetchall()
    for row in rows:
        try:
            if row["automatic"] and (now-row["seen_at"]>=5 or row["seen_at"]<row["stage_at"]):
                fraction = min(1, (now-row["stage_at"])/30) if row["status"]=="PICKED_UP" else 0
                point = [x+(y-x)*fraction for x,y in zip(KITCHEN,(row["lat"],row["lng"]))]
                with transaction(True) as db:
                    ping(db,row["courier_pk"],*point,now)
            advance(row, now)
        except HTTPException as exc:
            # A manual click or an expiry can win the race with the simulator.
            if exc.status_code != 409:
                logging.exception("Demo action failed")


def run(stop):
    while not stop.wait(.5):
        try:
            tick()
        except Exception:
            logging.exception("Demo tick rolled back")


@router.get("/simulation")
def report(actor: User):
    with transaction() as db:
        group_for(db, actor)
    return simulation()


@router.post("/simulation")
def test_dispatch(actor: User):
    with transaction() as db:
        group_for(db, actor)
    return simulation(start=True)
