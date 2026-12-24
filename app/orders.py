import hashlib
import json
import time
from typing import Annotated
from fastapi import APIRouter, Header, Response
from . import config as cfg
from .auth import User, check, fail
from .db import record, transaction, uid
from .models import NewOrder, Order, Status

router = APIRouter(tags=["Orders"])
NEXT = {"PLACED": "ACCEPTED", "ACCEPTED": "READY", "READY": "PICKED_UP",
        "PICKED_UP": "DELIVERED"}


def get_order(db, order_id, actor=None):
    row = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if row is None:
        fail(404, "not_found", "Order not found")
    if actor and actor["role"] != "admin":
        key = {"customer": "customer_id", "restaurant": "restaurant_id",
               "rider": "rider_id"}.get(actor["role"])
        if key is None or row[key] != actor["sub"]:
            fail(403, "forbidden", "Access denied")
    return row


def public(row):
    result = {k: row[k] for k in ("id","status","total","customer_id","restaurant_id","rider_id")}
    return dict(result, paid=bool(row["paid"]), dropoff={"lat": row["lat"], "lng": row["lng"]})


@router.post("/api/orders", response_model=Order, status_code=201,
             responses={200: {"model": Order, "description": "Idempotent retry"}})
def create(body: NewOrder, actor: User, response: Response,
           key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]):
    """Use menu items or, for evaluation only, an integer total in paise."""
    check(actor, {"customer"})
    if not key.strip() or (body.items is None) == (body.total is None):
        fail(422, "invalid_order", "Provide a nonblank key and exactly one of items or total")
    if body.total is not None and not cfg.EVAL:
        fail(422, "menu_required", "Use menu items")
    request = body.model_dump(exclude_none=True)
    fingerprint = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
    customer = actor["sub"]
    with transaction(True) as db:
        existing = db.execute("SELECT * FROM orders WHERE customer_id=? AND idem=?",
                              (customer, key)).fetchone()
        if existing:
            if existing["fingerprint"] != fingerprint:
                fail(409, "idempotency_conflict", "Key already used with different content")
            response.status_code = 200
            return public(existing)
        restaurant = db.execute("SELECT 1 FROM actors WHERE id=? AND role='restaurant'",
                                (body.restaurant_id,)).fetchone()
        home = db.execute("SELECT lat,lng FROM actors WHERE id=? AND role='customer'",
                          (customer,)).fetchone()
        if not restaurant or not home:
            fail(404, "not_found", "Restaurant or customer not found")
        group = db.execute("SELECT * FROM demo_sessions WHERE customer=? OR restaurant=?",
                           (customer, body.restaurant_id)).fetchone()
        if group:
            if group["customer"] != customer or group["restaurant"] != body.restaurant_id:
                fail(403, "forbidden", "Use your own demo kitchen")
            if db.execute("""SELECT 1 FROM orders WHERE customer_id=?
                          AND status NOT IN ('CANCELLED','DELIVERED')""", (customer,)).fetchone():
                fail(409, "active_order", "Finish or cancel your current demo order first")
        point = request.get("dropoff", home)
        total = body.total or sum(cfg.MENU[i.sku]*i.quantity for i in body.items)
        now, oid = time.time(), uid()
        db.execute("""INSERT INTO orders(id,customer_id,restaurant_id,lat,lng,total,idem,
                      fingerprint,items,status,created_at,stage_at)
                      VALUES(?,?,?,?,?,?,?,?,?,'PLACED',?,?)""",
                   (oid, customer, body.restaurant_id, point["lat"], point["lng"], total, key,
                    fingerprint, json.dumps(request.get("items", [])), now, now))
        record(db, oid, "PLACED", now)
        return public(get_order(db, oid))


@router.get("/api/orders/{id}", response_model=Order)
def read(id: str, actor: User):
    with transaction() as db:
        return public(get_order(db, id, actor))


@router.post("/api/orders/{id}/status", response_model=Order)
def change(id: str, body: Status, actor: User):
    with transaction(True) as db:
        row = get_order(db, id, actor)
        old, new, rider = row["status"], body.status, row["rider_id"]
        now = time.time()
        if new == "CANCELLED":
            check(actor, {"customer", "restaurant", "admin"})
            allowed = {"PLACED", "ACCEPTED"}
            if actor["role"] != "customer":
                allowed.add("READY")
            if old not in allowed:
                fail(409, "invalid_transition", "Cancellation unavailable at this stage")
        else:
            if NEXT.get(old) != new:
                fail(409, "invalid_transition", f"Cannot move from {old} to {new}")
            if new in ("ACCEPTED", "READY"):
                check(actor, {"restaurant"})
                if not row["paid"]:
                    fail(409, "payment_required", "Payment has not succeeded")
            else:
                if not rider:
                    fail(409, "unassigned", "A rider must accept an offer first")
                check(actor, {"rider"}, rider)
        db.execute("UPDATE orders SET status=?,stage_at=? WHERE id=?", (new, now, id))
        record(db, id, new, now, rider)
        if new == "READY":
            db.execute("INSERT INTO jobs(order_id,due_at) VALUES(?,?)", (id, now))
        elif new in ("CANCELLED", "DELIVERED"):
            db.execute("DELETE FROM jobs WHERE order_id=?", (id,))
            db.execute("""UPDATE offers SET state=? WHERE order_id=?
                          AND state IN ('PENDING','ACCEPTED')""",
                       ("CANCELLED" if new == "CANCELLED" else "DONE", id))
        return public(get_order(db, id))
