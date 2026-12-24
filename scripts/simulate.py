"""HTTP workload. Use --audit-db when the client can read the same local DB."""
import argparse
import asyncio
import json
import math
import time
from collections import Counter
import httpx
from .client import BASE, CENTER, accept, inbox, move, place, prepare, seed, stage


def pct(values, q):
    return round(sorted(values)[max(0, math.ceil(q * len(values)) - 1)], 3)


def audit(ids, capacity):
    """Reconstruct occupancy from committed order events, ordered by DB sequence."""
    from app.db import transaction
    with transaction() as db:
        db.execute("CREATE TEMP TABLE run_ids(id TEXT PRIMARY KEY)")
        db.executemany("INSERT INTO run_ids VALUES(?)", [(i,) for i in ids])
        events = db.execute("""SELECT e.* FROM events e JOIN run_ids r ON e.order_id=r.id
                               ORDER BY seq""").fetchall()
    active, assignments, deliveries = Counter(), Counter(), set()
    ready, offered, accepted = {}, {}, {}
    peak, violations = 0, 0
    for e in events:
        k, oid, rid, t = e["kind"], e["order_id"], e["rider_id"], e["at"]
        if k == "READY":
            ready[oid] = t
        elif k == "OFFERED":
            offered.setdefault(oid, t)
        elif k == "ASSIGNED":
            assignments[oid] += 1
            accepted[oid] = t
            active[rid] += 1
            peak = max(peak, active[rid])
            violations += int(active[rid] > capacity)
        elif k == "DELIVERED":
            active[rid] -= 1
            deliveries.add(oid)
    if set(assignments) != ids or deliveries != ids or any(active.values()):
        raise RuntimeError("Audit is incomplete. Check DB_PATH and server identity.")
    duplicates = sum(n-1 for n in assignments.values())
    if duplicates or violations:
        raise RuntimeError(f"Duplicates={duplicates}, capacity violations={violations}")
    dispatch = [offered[i]-ready[i] for i in ids]
    return {"duplicate_assignments": duplicates, "capacity_violations": violations,
            "peak_active_per_rider": peak, "ready_to_offer_p95_s": pct(dispatch,.95),
            "ready_to_offer_max_s": pct(dispatch,1),
            "ready_to_accept_p95_s": pct([accepted[i]-ready[i] for i in ids],.95)}


async def run(args, transport=None, progress=None):
    async with httpx.AsyncClient(base_url=BASE, transport=transport, timeout=20, trust_env=False,
                                limits=httpx.Limits(max_connections=50, max_keepalive_connections=40)) as c:
        people = await seed(c, args.riders, min(50,args.orders), 5, args.capacity)
        ids, assigned, delivered = set(), set(), set()
        loads = Counter()
        start = time.monotonic()
        ping_count = 0
        peak = 0

        async def submit(i):
            await asyncio.sleep(max(0, start + i*args.seconds/args.orders - time.monotonic()))
            kitchen = people["restaurants"][i%5]
            customer = people["customers"][i%len(people["customers"])]
            order = await place(c, customer, kitchen)
            ids.add(order["id"])
            if progress:
                progress(len(ids), len(delivered))
            await prepare(c, order, kitchen)

        async def deliver(actor, oid):
            await stage(c, actor, oid, "PICKED_UP")
            await asyncio.sleep(args.trip_seconds)
            await stage(c, actor, oid, "DELIVERED")
            loads[actor["id"]] -= 1
            delivered.add(oid)
            if progress:
                progress(len(ids), len(delivered))

        async def ride(i, rider, group):
            nonlocal ping_count, peak
            await asyncio.sleep(i / args.riders)
            next_ping = time.monotonic()
            rid = rider["id"]
            while len(delivered) < args.orders:
                now = time.monotonic()
                if now >= next_ping:
                    angle = i*2.4 + (now-start)*0.08
                    radius = 0.0003 + 0.00004*(i%40)
                    await move(c, rider, {"lat": CENTER["lat"] + math.cos(angle)*radius,
                                          "lng": CENTER["lng"] + math.sin(angle)*radius})
                    ping_count += 1
                    next_ping += 5
                for offer in await inbox(c, rider):
                    oid = offer["order_id"]
                    if oid not in ids:
                        continue
                    row = await accept(c, rider, offer)
                    if oid in assigned or row["rider_id"] != rid:
                        raise RuntimeError("Inconsistent assignment")
                    assigned.add(oid)
                    loads[rid] += 1
                    peak = max(peak, loads[rid])
                    # The audit uses commit order, immune to HTTP reply reordering.
                    group.create_task(deliver(rider, oid))
                await asyncio.sleep(0.9)

        async with asyncio.timeout(args.seconds + 90 + args.trip_seconds):
            async with asyncio.TaskGroup() as tasks:
                for i, rider in enumerate(people["riders"]):
                    tasks.create_task(ride(i, rider, tasks))
                for i in range(args.orders):
                    tasks.create_task(submit(i))
        if ids != assigned or assigned != delivered or len(ids) != args.orders or any(loads.values()):
            raise RuntimeError("Incomplete run")
        stats = {"riders": args.riders, "capacity": args.capacity, "arrival_window_s": args.seconds,
                 "trip_seconds": args.trip_seconds, "elapsed_s": round(time.monotonic()-start, 2),
                 "pings": ping_count, "created": len(ids), "assigned": len(assigned),
                 "delivered": len(delivered), "client_peak": peak}
        if args.audit_db:
            stats["commit_audit"] = audit(ids, args.capacity)
        return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--orders", type=int, default=200)
    parser.add_argument("--riders", type=int, default=100)
    parser.add_argument("--seconds", type=float, default=20)
    parser.add_argument("--trip-seconds", type=float, default=4)
    parser.add_argument("--capacity", type=int, default=2)
    parser.add_argument("--audit-db", action="store_true")
    args = parser.parse_args()
    if min(args.orders,args.riders,args.capacity) < 1 or min(args.seconds,args.trip_seconds) < 0:
        parser.error("Counts must be positive and times nonnegative.")
    print(json.dumps(asyncio.run(run(args)), indent=2))
