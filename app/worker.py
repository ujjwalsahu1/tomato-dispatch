"""A persistent timer queue. Each call processes at most one job atomically."""
import logging
import threading
import time
from . import config as cfg
from .db import init, record, transaction, uid
from .geo import nearest


def step():
    with transaction(True) as db:
        now = time.time()
        job = db.execute("""SELECT j.*,o.status,o.rider_id,a.lat,a.lng,d.rider AS demo_rider FROM jobs j
            JOIN orders o ON o.id=j.order_id JOIN actors a ON a.id=o.restaurant_id
            LEFT JOIN demo_sessions d ON d.customer=o.customer_id
            WHERE j.due_at<=? ORDER BY j.due_at LIMIT 1""", (now,)).fetchone()
        if not job:
            return False
        oid, round_no = job["order_id"], job["round"]
        if job["status"] != "READY" or job["rider_id"]:
            db.execute("DELETE FROM jobs WHERE order_id=?", (oid,))
            return True
        pending = db.execute("SELECT * FROM offers WHERE order_id=? AND state='PENDING'",
                             (oid,)).fetchone()
        if pending:
            if pending["expires_at"] > now:
                db.execute("UPDATE jobs SET due_at=? WHERE order_id=?", (pending["expires_at"], oid))
                return True
            db.execute("UPDATE offers SET state='EXPIRED' WHERE id=?", (pending["id"],))
            record(db, oid, "EXPIRED", now, pending["rider_id"])
        tried = {r[0] for r in db.execute(
            "SELECT rider_id FROM offers WHERE order_id=? AND round=?", (oid, round_no))}
        candidate = nearest(db, job["lat"], job["lng"], now, tried, job["demo_rider"])
        if candidate:
            _, rider, slot = candidate
            start = time.time()
            due = start + cfg.OFFER_SECONDS
            db.execute("""INSERT INTO offers(id,order_id,rider_id,slot,round,state,created_at,expires_at)
                          VALUES(?,?,?,?,?,'PENDING',?,?)""",
                       (uid(), oid, rider, slot, round_no, start, due))
            record(db, oid, "OFFERED", start, rider)
        else:
            # Delay before starting over so a rider cannot immediately reclaim an expired offer.
            if tried:
                round_no += 1
            due = now + 1
        db.execute("UPDATE jobs SET due_at=?,round=? WHERE order_id=?", (due, round_no, oid))
        return True


def run(stop):
    while not stop.is_set():
        try:
            if not step():
                stop.wait(0.1)
        except Exception:
            logging.exception("Dispatch rolled back. Will retry.")
            stop.wait(0.5)


if __name__ == "__main__":
    init()
    run(threading.Event())
