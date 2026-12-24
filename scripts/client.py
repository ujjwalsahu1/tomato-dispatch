"""Small evaluator client. The webhook signer is independent of the server."""
import hashlib
import hmac
import json
import os
import time
from uuid import uuid4
from dotenv import load_dotenv

load_dotenv(".env")
BASE = os.getenv("BASE_URL", "http://127.0.0.1:8000").rstrip("/")
CENTER = {"lat": 23.2599, "lng": 77.4126}


def auth(actor):
    return {"Authorization": "Bearer " + actor["token"]}


def sign(oid, amount, event_id=None, timestamp=None, secret=None):
    t = int(time.time()) if timestamp is None else timestamp
    secret = secret or os.getenv("WEBHOOK_SECRET", "whsec_aiopen_r2_test")
    raw = json.dumps({"id": event_id or uuid4().hex, "type": "payment.succeeded",
                      "data": {"order_id": oid, "amount": amount}}, separators=(",", ":")).encode()
    digest = hmac.new(secret.encode(), str(t).encode() + b"." + raw, hashlib.sha256).hexdigest()
    return {"content": raw, "headers": {"Content-Type": "application/json",
                                       "X-Signature": f"t={t},v1={digest}"}}


async def post(c, path, actor=None, body=None, **kwargs):
    if actor:
        kwargs.setdefault("headers", {}).update(auth(actor))
    if body is not None:
        kwargs["json"] = body
    resp = await c.post("/api/" + path, **kwargs)
    if resp.is_error:
        raise RuntimeError(f"{path}: {resp.status_code} {resp.text[:200]}")
    return resp.json()


async def seed(c, riders, customers=1, restaurants=1, capacity=2):
    return await post(c, "eval/actors", body={"riders": riders, "restaurants": restaurants,
                      "customers": customers, "near": CENTER, "rider_capacity": capacity})


async def place(c, customer, kitchen):
    body = {"restaurant_id": kitchen["id"], "items": [{"sku": "THALI", "quantity": 2}],
            "dropoff": {"lat": 23.265, "lng": 77.420}}
    return await post(c, "orders", customer, body, headers={"Idempotency-Key": uuid4().hex})


async def stage(c, actor, oid, status):
    return await post(c, f"orders/{oid}/status", actor, {"status": status})


async def prepare(c, order, kitchen):
    oid = order["id"]
    await post(c, "payments/webhook", **sign(oid, order["total"]))
    await stage(c, kitchen, oid, "ACCEPTED")
    return await stage(c, kitchen, oid, "READY")


async def inbox(c, rider):
    r = await c.get(f"/api/riders/{rider['id']}/offers", headers=auth(rider))
    return r.raise_for_status().json()["offers"]


async def accept(c, rider, offer):
    return await post(c, f"riders/{rider['id']}/offers/{offer['offer_id']}/accept", rider)


async def move(c, rider, position):
    return await post(c, f"riders/{rider['id']}/location", rider, position)
