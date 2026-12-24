import hashlib
import hmac
import re
import time
from typing import Annotated
from fastapi import APIRouter, Header, Request
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool
from . import config as cfg
from .auth import fail
from .db import record, transaction
from .models import Webhook
from .orders import get_order

router = APIRouter(tags=["Payments"])


def apply_payment(raw: bytes, signature: str):
    match = re.fullmatch(r"t=([0-9]{1,12}),\s*v1=([0-9a-fA-F]{64})", signature)
    if not match or abs(time.time() - int(match[1])) > 300:
        fail(401, "bad_signature", "Invalid or stale signature")
    expected = hmac.new(cfg.WEBHOOK_SECRET.encode(), match[1].encode() + b"." + raw,
                        hashlib.sha256).hexdigest()
    if not hmac.compare_digest(match[2].lower(), expected):
        fail(401, "bad_signature", "Invalid or stale signature")
    try:
        event = Webhook.model_validate_json(raw)
    except ValidationError:
        fail(422, "invalid_event", "Invalid payment event")
    oid = event.data.order_id
    with transaction(True) as db:
        if db.execute("SELECT 1 FROM payments WHERE id=?", (event.id,)).fetchone():
            fail(409, "replayed_event", "Payment event already used")
        row = get_order(db, oid)
        if row["status"] != "PLACED" or row["paid"]:
            fail(409, "not_payable", "Order cannot receive another payment")
        if event.data.amount != row["total"]:
            fail(409, "amount_mismatch", "Wrong payment amount")
        now = time.time()
        db.execute("INSERT INTO payments VALUES(?,?,?,?)", (event.id, oid, row["total"], now))
        db.execute("UPDATE orders SET paid=1 WHERE id=?", (oid,))
        record(db, oid, "PAID", now)
    return {"order_id": oid, "paid": True}


@router.post("/api/payments/webhook", openapi_extra={"requestBody": {"required": True,
    "content": {"application/json": {"schema": {
        "type": "object", "required": ["id", "type", "data"],
        "properties": {"id": {"type": "string"}, "type": {"const": "payment.succeeded"},
                       "data": {"type": "object", "required": ["order_id","amount"],
                                "properties": {"order_id": {"type": "string"},
                                               "amount": {"type": "integer","minimum": 1}}}},
        "example": {"id": "evt_01", "type": "payment.succeeded",
                    "data": {"order_id": "replace-me", "amount": 30000}}
    }}}}})
async def webhook(request: Request, signature: Annotated[str, Header(alias="X-Signature")]):
    """Sign timestamp, a dot and the exact raw bytes with HMAC-SHA256."""
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 16384:
            fail(413, "too_large", "Webhook exceeds 16 KiB")
        raw.extend(chunk)
    return await run_in_threadpool(apply_payment, bytes(raw), signature)
