"""Run one complete delivery against a development instance."""
import asyncio
import json
import httpx
from .client import BASE, CENTER, accept, auth, inbox, move, place, post, prepare, seed, stage


async def event(lines):
    async with asyncio.timeout(8):
        async for line in lines:
            if line.startswith("data: "):
                return json.loads(line[6:])
    raise RuntimeError("SSE stream ended early")


async def demo():
    async with httpx.AsyncClient(base_url=BASE, timeout=12, trust_env=False) as c:
        actors = await seed(c, 1)
        customer, kitchen, rider = [actors[k][0] for k in ("customers","restaurants","riders")]
        await move(c, rider, CENTER)
        order = await place(c, customer, kitchen)
        oid = order["id"]
        print("Placed", oid, "total", order["total"], "paise")
        await prepare(c, order, kitchen)
        for _ in range(60):
            offers = [o for o in await inbox(c, rider) if o["order_id"] == oid]
            if offers:
                break
            await asyncio.sleep(0.1)
        else:
            raise RuntimeError("No offer. Check worker and use a clean evaluation DB.")
        await accept(c, rider, offers[0])
        async with c.stream("GET", f"/api/orders/{oid}/track", headers=auth(customer)) as res:
            res.raise_for_status()
            lines = res.aiter_lines()
            ready = await event(lines)
            assert ready["status"] == "READY" and ready["rider_id"] == rider["id"]
            await stage(c, rider, oid, "PICKED_UP")
            before = await event(lines)
            assert before["status"] == "PICKED_UP"
            await move(c, rider, {"lat": 23.264, "lng": 77.419})
            after = await event(lines)
            assert after["location"] != before["location"]
            assert after["eta_seconds"] < before["eta_seconds"]
            print("Live ETA in seconds", before["eta_seconds"], "->", after["eta_seconds"])
            for question in ("Where is my order?", "Why is it late?"):
                result = await post(c, "support/ask", customer, {"order_id": oid, "question": question})
                assert result["status"] == after["status"]
                print(question, result["answer"])
            await stage(c, rider, oid, "DELIVERED")
            end = await event(lines)
            assert end["status"] == "DELIVERED" and end["location"] is None and end["eta_seconds"] == 0
            print("Delivered. Tracking closed.")


if __name__ == "__main__":
    asyncio.run(demo())
