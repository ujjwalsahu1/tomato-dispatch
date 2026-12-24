"""Exercise real ASGI handlers and SQLite transactions with isolated test data."""
import asyncio
import concurrent.futures
import sqlite3
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from app import config as cfg, worker
from app.auth import token
from app.db import init, transaction
from app.main import app
from app.tracking import snapshot
from scripts.client import (CENTER, accept, auth, inbox, move, place, post, prepare,
                            seed, sign, stage)


class BackendTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings = patch.multiple(cfg, DB_PATH=str(Path(tmp.name)/"test.db"), EVAL=True,
                                  JWT_SECRET="test-only-key-"*4, WEBHOOK_SECRET="whsec_aiopen_r2_test",
                                  RADIUS=5, SUPPORT_LIMIT=30)
        settings.start()
        self.addCleanup(settings.stop)
        signer = patch.dict(os.environ, WEBHOOK_SECRET=cfg.WEBHOOK_SECRET)
        signer.start()
        self.addCleanup(signer.stop)
        init()
        self.c = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.c.aclose)
        people = await seed(self.c, 2, customers=2, restaurants=2, capacity=1)
        self.user, self.other = people["customers"]
        self.kitchen, self.other_kitchen = people["restaurants"]
        self.near, self.far = people["riders"]
        await move(self.c, self.near, CENTER)
        await move(self.c, self.far, dict(lat=23.27, lng=77.41))

    async def ready(self):
        order = await place(self.c, self.user, self.kitchen)
        return (await prepare(self.c, order, self.kitchen))["id"]

    def count(self, sql):
        with transaction() as db:
            return db.execute(sql).fetchone()[0]

    def update(self, sql, params=()):
        with transaction(True) as db:
            db.execute(sql, params)

    def error(self, response, status):
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(set(response.json()), {"error"})
        self.assertEqual(set(response.json()["error"]), {"code", "message"})

    async def status(self, oid, actor, value):
        return await self.c.post(f"/api/orders/{oid}/status", headers=auth(actor), json={"status": value})

    async def test_routes_and_eval_flag(self):
        self.assertEqual((await self.c.get("/docs")).status_code, 200)
        paths = (await self.c.get("/openapi.json")).json()["paths"]
        self.assertIn("/api/riders/{id}/offers/{offerId}/accept", paths)
        self.assertIn("/api/orders/{id}/track", paths)
        self.assertEqual(set(self.near), {"id","token","capacity"})
        self.assertEqual(set(self.user), {"id","token"})
        with patch.object(cfg, "EVAL", False):
            self.error(await self.c.post("/api/eval/actors", json=dict(
                riders=1, customers=1, restaurants=1, near=CENTER)), 404)
            self.error(await self.c.post("/api/orders", headers={**auth(self.user),"Idempotency-Key":"x"},
                             json={"restaurant_id":self.kitchen["id"],"total":10}), 422)

    async def test_auth_and_validation(self):
        oid = await self.ready()
        url = f"/api/orders/{oid}"
        self.error(await self.c.get(url), 401)
        self.error(await self.c.get(url, headers={"Authorization":"Bearer invalid"}), 401)
        for actor in [self.other, self.other_kitchen, self.near]:
            self.error(await self.c.get(url, headers=auth(actor)), 403)
        self.error(await self.c.get(url+"/track", headers=auth(self.other)), 403)
        path = "/api/riders/"+self.near["id"]+"/location"
        self.error(await self.c.post(path, headers=auth(self.far), json=CENTER), 403)
        self.error(await self.c.post(path, headers=auth(self.near), json={"lat":91,"lng":0}), 422)
        self.error(await self.c.post("/api/orders", headers=auth(self.user), json={}), 422)
        self.error(await self.c.get("/absent"), 404)

    async def test_parallel_idempotency_and_key_scope(self):
        async def create(actor, total):
            return await self.c.post("/api/orders", headers={**auth(actor),"Idempotency-Key":"abc"},
                                     json={"restaurant_id": self.kitchen["id"], "total":total})
        replies = await asyncio.gather(*(create(self.user, 12500) for _ in range(12)))
        self.assertEqual([r.status_code for r in replies].count(201),1)
        self.assertEqual(len({r.json()["id"] for r in replies}),1)
        self.assertEqual(self.count("SELECT count(*) FROM events WHERE kind='PLACED'"),1)
        self.error(await create(self.user, 12501),409)
        self.assertEqual((await create(self.other, 12500)).status_code,201)

    async def test_payment_and_state_guards(self):
        order = await place(self.c, self.user, self.kitchen)
        self.assertEqual(order["total"], 30000)
        oid, total = order["id"], order["total"]
        self.error(await self.status(oid, self.kitchen, "ACCEPTED"), 409)
        path = "/api/payments/webhook"

        def signed(amount=total, **kw):
            return sign(oid, amount, secret=cfg.WEBHOOK_SECRET, **kw)

        tampered = signed()
        tampered["content"] += b" "
        for bad in [tampered, signed(timestamp=int(time.time())-400),
                    signed(timestamp=int(time.time())+400), sign(oid,total,secret="wrong")]:
            self.error(await self.c.post(path, **bad),401)
        self.error(await self.c.post(path, **signed(total+1)),409)
        self.assertEqual(self.count("SELECT paid FROM orders"),0)
        good = signed()
        results = await asyncio.gather(*(self.c.post(path, **good) for _ in range(6)))
        self.assertEqual(sorted(r.status_code for r in results),[200]+[409]*5)
        self.error(await self.c.post(path, **signed()),409)
        self.assertEqual(self.count("SELECT count(*) FROM payments"),1)
        self.assertEqual(self.count("SELECT count(*) FROM events WHERE kind='PAID'"),1)
        self.error(await self.status(oid, self.user, "ACCEPTED"),403)
        self.error(await self.status(oid, self.kitchen, "READY"),409)
        await stage(self.c, self.kitchen, oid, "ACCEPTED")
        await stage(self.c, self.kitchen, oid, "READY")
        self.error(await self.status(oid, self.kitchen, "PICKED_UP"),409)
        self.error(await self.status(oid, self.user, "CANCELLED"),409)
        self.assertEqual(self.count("SELECT count(*) FROM jobs"),1)
        self.assertEqual(self.count("SELECT count(*) FROM offers"),0)

    async def test_worker_and_accept_races(self):
        oid = await self.ready()
        barrier = threading.Barrier(6)

        def competing_worker():
            barrier.wait(5)
            return worker.step()

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(lambda _: competing_worker(),range(6))),1)
        self.assertEqual(self.count("SELECT count(*) FROM offers"),1)
        offer, = await inbox(self.c, self.near)
        self.assertEqual(offer["order_id"], oid)
        self.assertEqual(await inbox(self.c, self.far),[])
        path = "/api/riders/"+self.near["id"]+"/offers/"+offer["offer_id"]+"/accept"
        self.error(await self.c.post(path, headers=auth(self.far)),403)
        replies = await asyncio.gather(*(self.c.post(path, headers=auth(self.near)) for _ in range(12)))
        self.assertEqual(sorted(r.status_code for r in replies),[200]+[409]*11)
        self.assertEqual(self.count("SELECT count(*) FROM events WHERE kind='ASSIGNED'"),1)
        self.assertEqual(self.count("SELECT count(*) FROM jobs"),0)
        self.error(await self.status(oid,self.far,"PICKED_UP"),403)
        await stage(self.c, self.near, oid, "PICKED_UP")
        self.error(await self.status(oid,self.kitchen,"CANCELLED"),409)
        await stage(self.c,self.near,oid,"DELIVERED")
        self.error(await self.status(oid,self.near,"PICKED_UP"),409)
        self.assertEqual(self.count("SELECT count(*) FROM offers WHERE state='DONE'"),1)

    async def test_capacity_race_and_release(self):
        # Leave one rider with two slots and four simultaneous jobs.
        await move(self.c, self.far, {"lat":23.6,"lng":77.4})
        self.update("INSERT INTO slots VALUES(?,2)", (self.near["id"],))
        for _ in range(4):
            await self.ready()
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _: worker.step(), range(4)))
        offers = await inbox(self.c, self.near)
        self.assertEqual(len(offers), 2)
        await asyncio.gather(*(accept(self.c, self.near, o) for o in offers))
        self.assertEqual(self.count("SELECT count(*) FROM offers WHERE state='ACCEPTED'"),2)
        self.assertEqual(self.count("SELECT count(*) FROM jobs"),2)
        await stage(self.c, self.kitchen, offers[0]["order_id"], "CANCELLED")
        self.update("UPDATE jobs SET due_at=0")
        worker.step()
        self.assertEqual(len(await inbox(self.c,self.near)),1)
        self.assertEqual(self.count("SELECT count(*) FROM offers WHERE state IN ('PENDING','ACCEPTED')"),2)
        with self.assertRaises(sqlite3.IntegrityError):
            self.update("UPDATE offers SET state='ACCEPTED' WHERE state='CANCELLED'")

    async def test_late_accept_before_cleanup_then_next_rider(self):
        await self.ready()
        worker.step()
        offer, = await inbox(self.c, self.near)
        self.assertEqual(self.count("SELECT expires_at-created_at FROM offers"),30)
        self.update("UPDATE offers SET expires_at=0")
        path = "/api/riders/"+self.near["id"]+"/offers/"+offer["offer_id"]+"/accept"
        self.error(await self.c.post(path, headers=auth(self.near)),409)
        self.assertEqual(await inbox(self.c,self.near),[])
        self.update("UPDATE jobs SET due_at=0")
        worker.step()
        other, = await inbox(self.c, self.far)
        await accept(self.c,self.far,other)
        self.error(await self.c.post(path,headers=auth(self.near)),409)
        self.assertEqual(self.count("SELECT rider_id FROM orders"),self.far["id"])

    async def test_offline_no_rider_retry_and_restart(self):
        await self.ready()
        self.update("UPDATE positions SET seen_at=?", (time.time()-60,))
        worker.step()
        self.assertEqual(self.count("SELECT count(*) FROM offers"),0)
        self.assertEqual(self.count("SELECT count(*) FROM jobs"),1)
        await move(self.c,self.far, CENTER)
        self.update("UPDATE jobs SET due_at=0")
        init()
        worker.step()
        offer, = await inbox(self.c,self.far)
        self.update("UPDATE positions SET seen_at=0")
        path = "/api/riders/"+self.far["id"]+"/offers/"+offer["offer_id"]+"/accept"
        self.error(await self.c.post(path, headers=auth(self.far)),409)
        self.assertEqual(self.count("SELECT count(*) FROM geo"),2)
        self.assertEqual(self.count("SELECT count(*) FROM positions"),2)

    async def test_cancellation_closes_pending_offer(self):
        oid = await self.ready()
        worker.step()
        offer, = await inbox(self.c, self.near)
        await stage(self.c, self.kitchen, oid,"CANCELLED")
        path = "/api/riders/"+self.near["id"]+"/offers/"+offer["offer_id"]+"/accept"
        self.error(await self.c.post(path, headers=auth(self.near)),409)
        self.assertEqual(self.count("SELECT count(*) FROM jobs"),0)
        self.assertEqual(self.count("SELECT count(*) FROM offers WHERE state='PENDING'"),0)

    async def test_grounded_tools_tracking_and_admin(self):
        oid = await self.ready()
        body = {"question":"Why is it late?", "order_id":oid}
        path = "/api/support/ask"
        self.error(await self.c.post(path,headers=auth(self.other),json=body),403)
        self.update("UPDATE orders SET stage_at=stage_at-250")
        answer = await post(self.c,"support/ask",self.user,body)
        self.assertEqual(answer["delay_reason"],"DISPATCH")
        self.assertEqual(answer["tools"],["get_order","get_tracking","classify_delay"])
        self.assertIsNone(answer["eta_seconds"])
        admin = {"token":token("test-admin","admin")}
        resp = await self.c.get("/api/admin/delays", headers=auth(admin))
        self.assertEqual(resp.json()["orders"][0]["reason"],"DISPATCH")
        self.error(await self.c.get("/api/admin/delays",headers=auth(self.user)),403)
        worker.step()
        offer, = await inbox(self.c,self.near)
        await accept(self.c,self.near,offer)
        await stage(self.c,self.near,oid,"PICKED_UP")
        who = {"role":"customer", "sub":self.user["id"]}
        first = snapshot(oid, who)
        await move(self.c,self.near,dict(lat=23.264,lng=77.419))
        body["question"] = "where is my order?"
        second = await post(self.c,"support/ask",self.user,body)
        self.assertEqual(second["status"],"PICKED_UP")
        self.assertLess(second["eta_seconds"],first["eta_seconds"])
        self.update("UPDATE positions SET seen_at=0")
        self.assertTrue(snapshot(oid,who)["stale"])
        self.assertIsNone(snapshot(oid,who)["location"])
        body["question"] = "what is the weather?"
        self.assertEqual((await post(self.c,"support/ask",self.user,body))["intent"],"unknown")
        await stage(self.c,self.near,oid,"DELIVERED")
        result = await self.c.get(f"/api/orders/{oid}/track",headers=auth(self.user))
        self.assertIn("event: tracking",result.text)
        self.assertIn('"location":null',result.text)
        self.assertIn('"eta_seconds":0',result.text)

    async def test_support_rate_limit(self):
        oid = await self.ready()
        body = dict(order_id=oid,question="where is my order?")
        with patch.object(cfg,"SUPPORT_LIMIT",1), patch("app.support.time.time",return_value=time.time()):
            await post(self.c,"support/ask",self.user,body)
            self.error(await self.c.post("/api/support/ask",headers=auth(self.user),json=body),429)

    async def test_storefront_and_flag(self):
        self.assertIn("Flavours of Jodhpur", (await self.c.get("/")).text)
        for asset in ["app.js", "icons.js", "style.css", "art/jodhpur.webp", "type/title.woff"]:
            self.assertEqual((await self.c.get("/ui/"+asset)).status_code, 200)
        self.assertEqual((await self.c.get("/api/demo/menu")).json()["prices"]["THALI"], 15000)
        self.error(await self.c.get("/api/demo/simulation", headers=auth(self.user)), 403)
        with patch.object(cfg, "EVAL", False):
            self.error(await self.c.post("/api/demo/session"), 404)
            self.error(await self.c.get("/api/demo/menu"), 404)

    async def test_demo_isolation_and_manual_controls(self):
        from app.demo import KITCHEN, tick
        first, other = [await post(self.c, "demo/session") for _ in range(2)]
        customer, restaurant, rider = (first[k] for k in ("customer", "restaurant", "rider"))
        # Even a regular evaluation rider at the kitchen must never be given this job.
        await move(self.c, self.near, dict(lat=KITCHEN[0],lng=KITCHEN[1]))
        oid = (await place(self.c, customer, restaurant))["id"]
        self.error(await self.c.post("/api/orders", headers={**auth(other["customer"]),
                    "Idempotency-Key":"cross"}, json=dict(restaurant_id=restaurant["id"],total=10)), 403)
        url = f"demo/orders/{oid}/pay"
        self.error(await self.c.post("/api/"+url, headers=auth(other["customer"]), json={}), 403)
        await post(self.c,url,customer, {"automatic":False})
        self.update("UPDATE orders SET stage_at=0 WHERE id=?", (oid,))
        tick()
        await stage(self.c, restaurant, oid, "ACCEPTED")
        await stage(self.c, restaurant, oid, "READY")
        worker.step()
        self.assertFalse(await inbox(self.c, other["rider"]))
        self.assertFalse(await inbox(self.c, self.near))
        offer = (await inbox(self.c, rider))[0]
        await accept(self.c, rider, offer)
        await stage(self.c, rider, oid, "PICKED_UP")
        await stage(self.c, rider, oid, "DELIVERED")
        outsider = await self.c.get("/api/demo/overview", headers=auth(other["customer"]))
        self.assertFalse(outsider.json()["orders"])

    async def test_demo_automatic_delivery(self):
        from app.demo import tick
        group = await post(self.c, "demo/session")
        customer = group["customer"]
        oid = (await place(self.c, customer, group["restaurant"]))["id"]
        await post(self.c, f"demo/orders/{oid}/pay", customer, {"automatic":True})
        for expected in ["ACCEPTED","READY","READY","PICKED_UP","DELIVERED"]:
            self.update("UPDATE orders SET stage_at=stage_at-35,assigned_at=assigned_at-6 WHERE id=?", (oid,))
            worker.step()
            tick()
            view = (await self.c.get("/api/demo/overview",headers=auth(customer))).json()
            order = view["orders"][0]
            self.assertTrue(order["paid"])
            self.assertEqual(order["status"], expected)
            if expected=="PICKED_UP":
                self.assertEqual(order["rider_id"], group["rider"]["id"])
                self.assertIsNotNone(order["location"])
                self.assertIsNotNone(order["eta_seconds"])
        self.assertIsNone(order["location"])

