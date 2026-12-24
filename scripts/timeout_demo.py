"""Wait through one real dispatch timeout using two riders and a fresh database."""
import asyncio
import time
import httpx
from .client import BASE, CENTER, accept, auth, inbox, move, place, prepare, seed


async def demo():
    async with httpx.AsyncClient(base_url=BASE, timeout=12, trust_env=False) as c:
        people = await seed(c, 2)
        first, second = people["riders"]
        await move(c, first, CENTER)
        await move(c, second, {"lat":23.2699,"lng":77.4126})
        kitchen = people["restaurants"][0]
        order = await place(c, people["customers"][0], kitchen)
        await prepare(c, order, kitchen)
        async with asyncio.timeout(8):
            while not (items := await inbox(c, first)):
                await asyncio.sleep(0.1)
        original = next(o for o in items if o["order_id"] == order["id"])
        start = time.monotonic()
        async with asyncio.timeout(37):
            while not (items := await inbox(c, second)):
                await asyncio.sleep(0.2)
        elapsed = time.monotonic()-start
        replacement = next(o for o in items if o["order_id"] == order["id"])
        assert 29 <= elapsed <= 36, elapsed
        path = f"/api/riders/{first['id']}/offers/{original['offer_id']}/accept"
        late = await c.post(path,headers=auth(first))
        assert late.status_code == 409 and late.json()["error"]["code"] == "offer_expired"
        assigned = await accept(c, second, replacement)
        assert assigned["rider_id"] == second["id"]
        print(f"Reoffered after {elapsed:.2f}s. Late acceptance returned 409. Second rider assigned.")


if __name__ == "__main__":
    asyncio.run(demo())
