import time
from fastapi import APIRouter
from . import config as cfg
from .auth import User, check, fail
from .db import record, transaction
from .models import Inbox, Order
from .orders import get_order, public

router = APIRouter(tags=["Dispatch"])


@router.get("/api/riders/{id}/offers", response_model=Inbox)
def offers(id: str, actor: User):
    check(actor, {"rider"}, id)
    with transaction() as db:
        rows = db.execute("""SELECT id AS offer_id,order_id FROM offers
            WHERE rider_id=? AND state='PENDING' AND expires_at>? ORDER BY created_at""",
            (id, time.time()))
        return {"offers": [dict(r) for r in rows]}


@router.post("/api/riders/{id}/offers/{offerId}/accept", response_model=Order)
def accept(id: str, offerId: str, actor: User):
    check(actor, {"rider"}, id)
    with transaction(True) as db:
        offer = db.execute("SELECT * FROM offers WHERE id=? AND rider_id=?", (offerId,id)).fetchone()
        if not offer:
            fail(404, "not_found", "Offer not found")
        now = time.time()  # Read the clock after acquiring the writer lock.
        if offer["state"] == "EXPIRED" or (offer["state"] == "PENDING" and now >= offer["expires_at"]):
            fail(409, "offer_expired", "Deadline has passed")
        if offer["state"] != "PENDING":
            fail(409, "offer_closed", "Offer is no longer pending")
        fresh = db.execute("""SELECT 1 FROM positions p JOIN actors a ON p.pk=a.pk
                            WHERE a.id=? AND p.seen_at>?""", (id, now-cfg.FRESH_SECONDS)).fetchone()
        if not fresh:
            fail(409, "offline", "Send a fresh location first")
        oid = offer["order_id"]
        updated = db.execute("""UPDATE orders SET rider_id=?,assigned_at=?
            WHERE id=? AND status='READY' AND rider_id IS NULL""", (id,now,oid))
        if updated.rowcount != 1:
            fail(409, "order_unavailable", "Order cannot be assigned")
        # The offer retains its original numbered slot through acceptance.
        db.execute("UPDATE offers SET state='ACCEPTED' WHERE id=?", (offerId,))
        db.execute("DELETE FROM jobs WHERE order_id=?", (oid,))
        record(db, oid, "ASSIGNED", now, id)
        return public(get_order(db, oid))
