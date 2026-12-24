"""Local intent model -> authorized read tools -> deterministic response."""
import math
import re
import time
from collections import Counter
from fastapi import APIRouter
from . import config as cfg
from .auth import User, check, fail
from .db import transaction
from .models import Ask
from .orders import get_order
from .tracking import get_tracking, TERMINAL

router = APIRouter(tags=["Support"])
EXAMPLES = {
    "track": ["where is my order", "where is my food", "where is the rider now",
              "track my order", "what is my order status", "show current location",
              "when will my order arrive", "when will it reach me", "delivery eta",
              "estimated arrival time", "has my food been delivered", "order update",
              "mera order kahan hai", "rider kaha hai", "status please"],
    "delay": ["why is it late", "why is my order late", "why is my delivery delayed",
              "why is my food taking so long", "reason for delay", "what is the delay",
              "why am i waiting", "explain the delay", "order late kyun hai",
              "where is the delay", "why is it stuck", "why is the rider late",
              "late delivery", "still waiting for food", "why so slow"]
}
STOP = set("my me is the order it a i am has been what delivery hai food rider please for so".split())


def words(text):
    return [w for w in re.findall("[a-z]+", text.lower()) if w not in STOP]


COUNTS = {intent: Counter(w for s in samples for w in words(s))
          for intent, samples in EXAMPLES.items()}
VOCAB = set().union(*COUNTS.values())


def predict(question):
    # Multinomial Naive Bayes with equal priors, add-one smoothing and abstention.
    features = [w for w in words(question) if w in VOCAB]
    if not features:
        return "unknown"
    scores = {key: sum(math.log((freq[w] + 1) / (freq.total() + len(VOCAB)))
                       for w in features) for key, freq in COUNTS.items()}
    if abs(scores["delay"] - scores["track"]) < 0.25:
        return "unknown"
    return max(scores, key=scores.get)


def classify_delay(order, tracking, now):
    stage = order["status"]
    age = now - order["stage_at"]
    if stage in TERMINAL:
        return "CLOSED", "This order is closed."
    if tracking["stale"]:
        return "STALE_GPS", "Live tracking is unavailable. The cause of any delay is unknown."
    if stage == "PLACED" and not order["paid"]:
        return "AWAITING_PAYMENT", "Payment has not been confirmed."
    if stage == "PLACED" and age >= 300:
        return "RESTAURANT_PENDING", "The restaurant has not accepted the order yet."
    if stage == "ACCEPTED" and age >= 1200:
        return "PREPARATION", "The restaurant has not marked the food ready after 20 minutes."
    if stage == "READY" and not order["rider_id"] and age >= 60:
        return "DISPATCH", "It is still waiting for a rider."
    if stage == "READY" and order["assigned_at"] and now-order["assigned_at"] >= 600:
        return "PICKUP_PENDING", "Pickup has been pending for at least 10 minutes."
    if stage == "PICKED_UP" and age >= 1800:
        return "IN_TRANSIT", "It has been in transit for at least 30 minutes. The cause is unknown."
    return "NO_CONFIRMED_DELAY", "The available data does not confirm a delay."


def rate_limit(subject):
    bucket = int(time.time() // 60)
    with transaction(True) as db:
        hits = db.execute("""INSERT INTO limits VALUES(?,?,1) ON CONFLICT(subject)
            DO UPDATE SET window=excluded.window,
            hits=CASE WHEN limits.window=excluded.window THEN limits.hits+1 ELSE 1 END
            RETURNING hits""", (subject, bucket)).fetchone()[0]
    if hits > cfg.SUPPORT_LIMIT:
        fail(429, "rate_limited", "Support limit reached. Retry next minute")


@router.post("/api/support/ask")
def ask(body: Ask, actor: User):
    check(actor, {"customer", "admin"})
    rate_limit(actor["sub"])
    intent = predict(body.question)
    with transaction() as db:
        order = get_order(db, body.order_id, actor)
        if intent == "unknown":
            return {"answer": "Ask where your order is or why it is late.",
                    "tools": ["get_order"], "intent": intent}
        now = time.time()
        data = get_tracking(db, order, now)
        tools = ["get_order", "get_tracking"]
        answer = f"Your order is {data['status']}."
        code = None
        if intent == "delay":
            code, explanation = classify_delay(order, data, now)
            tools.append("classify_delay")
            answer += " " + explanation
        elif data["stale"]:
            answer += " Live tracking is unavailable."
        elif data["status"] == "READY" and not data["rider_id"]:
            answer += " Waiting for a rider."
        elif data["location"]:
            point = data["location"]
            answer += f" Rider location: {point['lat']:.5f}, {point['lng']:.5f}."
        if data["eta_seconds"] is not None and data["status"] not in TERMINAL:
            answer += f" Estimated delivery in {math.ceil(data['eta_seconds']/60)} min."
        return {**data, "answer": answer, "intent": intent, "delay_reason": code, "tools": tools}


@router.get("/api/admin/delays")
def delays(actor: User, offset: int = 0):
    check(actor, {"admin"})
    if offset < 0 or offset > 100_000_000:
        fail(422, "bad_offset", "Invalid offset")
    with transaction() as db:
        rows = db.execute("""SELECT * FROM orders WHERE status NOT IN ('DELIVERED','CANCELLED')
                             ORDER BY stage_at,id LIMIT 100 OFFSET ?""", (offset,)).fetchall()
        now = time.time()
        result = []
        for row in rows:
            code, text = classify_delay(row, get_tracking(db, row, now), now)
            result.append(dict(order_id=row["id"], status=row["status"], reason=code, evidence=text))
    return {"orders": result, "next_offset": offset+100 if len(rows) == 100 else None}
