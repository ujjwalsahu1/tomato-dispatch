# Tomato Dispatch

A single-host delivery backend for one city. Customers create and track orders, restaurants prepare them, and riders receive time-limited offers. The API and a background queue worker can run in one process.

Read [BUILD.md](BUILD.md) for the 12 implementation steps. See [RESULTS.md](RESULTS.md) for measured local runs.

## Try the Jodhpur storefront

[Open Tomato](https://tomato-api-evaluation.up.railway.app/) · [API docs](https://tomato-api-evaluation.up.railway.app/docs) · [Service health](https://tomato-api-evaluation.up.railway.app/health)

1. Search the menu, save a dish with the heart or pick a delivery area from the Jodhpur button.
2. Select **Add**, open **Cart** and choose **Place demo order**. The included mock payment does not charge a card.
3. With **Automatic demo delivery** enabled, watch **My orders** for about 45 seconds. The server simulates restaurant actions, offer acceptance and location pings. The illustrated route uses the rider’s current progress and the API’s ETA at normal travel speed. Select **Support** to ask about the current or most recent order.
4. For manual testing, turn off automatic delivery in the cart. In **Restaurant**, select **Accept order** and **Mark food ready**. Switch to **Rider**, accept the timed offer, pick up, move the rider and mark the order delivered. You can resume the automatic demo at any point during an active paid order.
5. Open the top-right role selector and choose **Admin** for your session’s latest 50 orders, delay reports and the dispatch simulator. **Run simulation** starts a fixed 200-order, 100-rider test with the same API code and worker in a separate process using a temporary database. All visitors share its aggregate progress and results. The service allows one run at a time and one start every two minutes.

The storefront uses vanilla JavaScript and CSS served by FastAPI. Photos are generated illustrations. Font licenses are included in `app/web/type/`. Local development uses the same interface at [localhost](http://127.0.0.1:8000/). No frontend build step is required.

The web demo requires `ENABLE_EVAL=1`. Its public bootstrap routes are `GET /api/demo/menu` and `POST /api/demo/session`. The browser stores temporary customer, restaurant and rider JWTs locally for one day. Each demo has a dedicated rider and kitchen, and supports one active order. The dashboard does not issue admin credentials. Other demo routes require the demo customer’s bearer token. Orders, status changes, dispatch, tracking and support use the regular API. The server signs only the session’s own mock payment. Keep this setup restricted to synthetic evaluation data.


## Run locally

Use Python 3.12 with a patched SQLite build and R-tree support. Run commands from this folder. On Windows, substitute `py -3.12` for `python3.12` and activate with `.venv\Scripts\Activate.ps1`.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m scripts.init_env
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [Swagger UI](http://127.0.0.1:8000/docs) or [OpenAPI JSON](http://127.0.0.1:8000/openapi.json). For Postman, import the included openapi.json and set the base URL to http://127.0.0.1:8000. In a second terminal, activate the same environment.

```sh
python -m scripts.demo
python -m unittest discover -v
```

The first command performs a full HTTP delivery and reads live SSE updates. The second runs isolated integration tests without requiring a running server. No paid account, map key or external model is required.

## Components

| Module | Responsibility |
|---|---|
| app/main.py | FastAPI lifespan, validation errors, health and OpenAPI |
| app/auth.py, app/actors.py | Signed bearer credentials, permissions, eval seeds and GPS ingestion |
| app/orders.py, app/payments.py | State machine, idempotency, price calculation and signed payments |
| app/db.py, app/schema.sql | SQLite WAL, R-tree, foreign keys, slot constraints, audit history and jobs |
| app/geo.py, app/worker.py | Haversine ranking, async offers, expiry and retry rounds |
| app/dispatch.py | Rider inbox and transactional acceptance |
| app/tracking.py | Server-sent events and route-based distance estimate |
| app/support.py | Local intent model, read-only order tools, delay codes and per-actor rate limiting |
| app/web/, app/demo.py, app/benchmark.py | Storefront, session-scoped controls and isolated simulation |
| scripts/ | Setup, admin provisioning, webhook signer, demo and workload generator |

## API contract

Except for public web assets, demo bootstrap, health, docs, the isolated seed hook and the signed webhook, use `Authorization: Bearer <token>`. In Swagger click **Authorize** and paste only the JWT. Ids are opaque strings. Monetary amounts are integer paise. Times stored in the database are Unix seconds. The service validates all JSON fields and rejects unknown fields.

| Method and route | Caller and behavior |
|---|---|
| GET /health | Checks database access and the embedded worker thread |
| POST /api/eval/actors | Requires ENABLE_EVAL=1. Creates test actors and fresh initial rider positions |
| POST /api/orders | Customer. Requires Idempotency-Key. New 201, same request 200, changed request 409 |
| POST /api/payments/webhook | Mock provider, raw body authenticated with X-Signature |
| POST /api/orders/{id}/status | Owning restaurant, customer, assigned rider or admin according to transition |
| GET /api/orders/{id} | Owning customer, restaurant, assigned rider or admin |
| POST /api/riders/{id}/location | Same rider. Send lat and lng every five seconds |
| GET /api/riders/{id}/offers | Same rider. Only pending, unexpired offers |
| POST /api/riders/{id}/offers/{offerId}/accept | Same rider. No body. Returns the assigned order |
| GET /api/orders/{id}/track | Customer owner or admin. SSE snapshots with location and ETA |
| POST /api/support/ask | Customer owner or admin. Body contains order_id and question |
| GET /api/admin/delays?offset=0 | Admin. Classifications for up to 100 open orders per page |

All application errors use `{"error":{"code":"...","message":"..."}}`. Expect 401 for missing credentials or a bad signature, 403 for denied access, 404 for a missing resource, 409 for a state conflict or replay, 422 for invalid inputs, 429 for the support limit and 503 for a temporary database failure.

### 1. Get evaluation tokens

POST /api/eval/actors

```json
{"riders":2,"restaurants":1,"customers":1,"near":{"lat":23.2599,"lng":77.4126},"rider_capacity":2}
```

The response uses the following shape with one entry per requested actor. The abbreviated values below stand for generated IDs and JWTs.

```json
{
  "riders":[{"id":"r1","token":"jwt1","capacity":2},{"id":"r2","token":"jwt2","capacity":2}],
  "restaurants":[{"id":"k1","token":"jwt3"}],
  "customers":[{"id":"c1","token":"jwt4"}]
}
```

Restaurants and customer homes are at the supplied center. Rider coordinates start within 0.001 degrees on each axis. Send explicit rider pings to test ranking. The actor hook never issues an admin token. Run `python -m scripts.admin` as the operator on the server to mint one. Treat its output as a secret. JWTs expire after 24 hours. There is no production onboarding or account recovery flow.

### 2. Create an order

POST /api/orders with the customer bearer token and `Idempotency-Key: lunch-001`.

```json
{"restaurant_id":"k1","items":[{"sku":"THALI","quantity":2}],"dropoff":{"lat":23.265,"lng":77.42}}
```

Menu prices are THALI 15000, BAATI 19000, KACHORI 6500, GATTE 16000, MIRCHI 5500, POHA 5000, GHEWAR 12000 and CHAI 2000. The server calculates the total. During isolated evaluation only, the short payload `{"restaurant_id":"k1","total":30000}` is also valid. Use exactly one of items and total. The drop-off defaults to the customer's seeded home. Responses include id, status, total, paid, restaurant_id, customer_id, rider_id and dropoff. The canonical request fingerprint is scoped to the customer and idempotency key. A retry returns the current record.

### 3. Sign payment and advance the order

POST /api/payments/webhook with the exact body bytes and header below. Use the order's returned total.

```text
X-Signature: t=<unix seconds>,v1=<hex HMAC-SHA256>
{"id":"evt_01","type":"payment.succeeded","data":{"order_id":"o1","amount":30000}}
```

Runnable signer after replacing the order ID, from a terminal with the project environment activated.

```python
import httpx
from scripts.client import BASE, sign
response = httpx.post(BASE + "/api/payments/webhook", **sign("replace-order-id", 30000))
print(response.status_code, response.json())
```

The HMAC input is the ASCII timestamp, a single dot and the raw bytes. The server enforces a 300-second clock window, checks the event type, compares the exact amount and records one successful payment per event and order. A replay returns 409 with no additional side effects. Payment sets paid=true. The owning restaurant explicitly accepts using POST /api/orders/{id}/status with `{"status":"ACCEPTED"}`, then sends `{"status":"READY"}`.

| From | To | Who |
|---|---|---|
| PLACED | ACCEPTED | Restaurant after payment |
| ACCEPTED | READY | Restaurant, atomically inserts a job |
| READY | PICKED_UP | Assigned rider after offer acceptance |
| PICKED_UP | DELIVERED | Assigned rider, releases the slot |
| PLACED or ACCEPTED | CANCELLED | Customer, restaurant or admin |
| READY | CANCELLED | Restaurant or admin, including when a rider is assigned |

Terminal orders cannot be reopened. The mock provider does not implement refunds.

### 4. Dispatch

Send `{"lat":23.2602,"lng":77.4119}` to the rider location route. GET the same rider's offers to receive `{"offers":[{"offer_id":"f1","order_id":"o1"}]}`. Accept by posting to the offer URL. The order stays READY until the rider sends PICKED_UP.

The worker runs independently of HTTP. It looks up due jobs every 100 ms when idle. Candidate selection filters nearby points, requires a ping younger than 60 seconds and ranks by distance to the restaurant within 5 km. At equal distance, rider ID breaks ties. Each pending offer reserves a slot. A timed-out offer expires after 30 seconds and the next eligible rider is tried. If nobody is eligible, retry in a second. After everyone has been tried a new round begins. A stale assigned rider loses live tracking but keeps their accepted slot until cancellation or completion. This avoids silently transferring an in-progress delivery.

A job, its order and its reservation share a transaction. A job row stays durable until assignment or cancellation. Indexed predicates enforce at most one live offer per order and per numbered rider slot. The permanent assignment event also has a unique order index. Acceptance reads the clock under the same writer lock used by expiry and cancellation. Concurrent losers receive 409. A late accept is rejected even before worker cleanup.

### 5. Tracking and support

```sh
curl -N -H "Authorization: Bearer $CUSTOMER_TOKEN" "$BASE_URL/api/orders/$ORDER_ID/track"
```

Set the three shell variables to the customer JWT, base URL and order ID. Example of one SSE event with placeholder values follows.

```text
event: tracking
data: {"id":"o1","status":"PICKED_UP","paid":true,"rider_id":"r1","location":{"lat":23.264,"lng":77.419},"seen_at":1798080000,"eta_seconds":34,"stale":false}

```

The first snapshot is immediate. Each subscriber reads current state every half second and receives changed snapshots, so intermediate updates can coalesce. Keepalive comments arrive about every 12 seconds when idle. The stream ends at a terminal status or token expiry. Reconnect for latest state, with no historical replay. Browser clients can use streaming fetch to pass the Authorization header. Coordinates disappear when stale or terminal. The estimated speed is 20 km/h, with 1.25 times straight-line distance and a two-minute pickup allowance. Traffic and multi-stop detours are outside this model.

Ask `{"order_id":"o1","question":"Where is my order?"}` or `{"order_id":"o1","question":"Why is it late?"}`. A small local Naive Bayes text classifier selects the intent. The handlers call authorized Python tools get_order, get_tracking and classify_delay. The response lists tools, observed status, ETA and a templated answer. Unknown questions can trigger a clarification. There is no remote LLM. Test the admin overview with GET /api/admin/delays.

Delay codes are observations. A paid PLACED order pending 5 minutes, 20 minutes in preparation, 60 seconds without assignment, 10 minutes awaiting pickup after assignment and 30 minutes in transit each trigger distinct codes. The PLACED timer starts at placement. Missing payment and stale GPS have separate codes. These thresholds do not measure a promised delivery deadline. The support endpoint enforces 30 requests per actor per fixed minute by default. Request 31 returns 429. This is the implemented bonus feature.

## Run race and load checks

Use a fresh test database per demo or load scenario. Other test riders in the same city may receive offers. Assign a different DB_PATH in .env and restart the server for each run. For local database audits the client must use that same path.

```sh
python -m unittest discover -v
python -m scripts.timeout_demo
python -m scripts.simulate --audit-db
python -m scripts.simulate --orders 300 --riders 100 --seconds 120 --audit-db
```

The timeout demo waits a real 30 seconds. The simulator creates paid orders using HTTP, polls every 0.9 seconds per rider, updates positions every five seconds and compresses a trip to four seconds by default. The arrival window excludes final deliveries. Use --trip-seconds to change occupancy. The optional database audit reconstructs active assignments in commit order. For a remote instance set BASE_URL on the client and omit --audit-db unless you have local access to the server database. HTTP-only checks cannot prove the complete server history.

## Deployment

### Railway evaluation service

Build the root Dockerfile from the main branch with a single replica. Attach a dedicated volume at /data, set DB_PATH=/data/tomato.db, PORT=8000 and RUN_WORKER=1. Route HTTPS traffic to the same port and set the health check to /health. The container starts by preparing the mounted data directory and drops privileges before launching the API. The root URL serves the storefront. Swagger UI remains at /docs.

Set JWT_SECRET privately to a freshly generated random value of at least 32 bytes. For isolated evaluation only, set ENABLE_EVAL=1 and WEBHOOK_SECRET=whsec_aiopen_r2_test. This service is for synthetic orders only. The evaluator key is public and the seed route creates mock identities. Never use personal data or real payments. To verify the public service, set BASE_URL to its HTTPS origin and run python -m scripts.demo.

### Self-hosted alternative

1. Prepare a Linux VM with Docker Compose and a persistent local disk. Generate a unique .env with `python -m scripts.init_env`. Keep the evaluation hook and shared webhook key strictly on a disposable evaluator deployment. They allow anyone with this brief to create identities and mock payments.
2. Start `docker compose up --build -d`. Check `docker compose ps`, `docker compose logs api` and `curl http://127.0.0.1:8000/health`. The named orders volume stores /data/tomato.db. Compose forces one embedded worker. For a native standalone worker set RUN_WORKER=0 on the API and start `python -m app.worker` on the same host with the same DB_PATH.
3. Point a hostname at the VM and enable HTTPS on the host reverse proxy. A Caddy example is included. Replace the hostname. Allow HTTP/HTTPS through the firewall for the proxy. Keep port 8000 local. Verify /docs and the SSE demo through the external URL.
4. Set ENABLE_EVAL=1 and WEBHOOK_SECRET=whsec_aiopen_r2_test for the evaluation contract. Supply a unique, private JWT_SECRET of at least 32 random bytes. The default DISPATCH_RADIUS_KM is 5 and SUPPORT_PER_MINUTE is 30. Before any real use, disable seeding, rotate both secrets and replace the mock payment integration.
5. Share the API base URL and /docs link with the evaluators. Never publish the private JWT key, real data or the local .env file.

### Limits and upgrades

This reference service uses one local SQLite writer, latest-position storage and snapshot-based SSE. Deploy on one host with a SQLite build containing the [WAL reset fix](https://sqlite.org/wal.html#the_wal_reset_bug). Do not share the WAL file over a network filesystem. Watch queue lag, p95 offer time, SQLite busy errors and subscriber counts. Add operational monitoring, backups, retention, access controls and a real identity provider before real customer use.

For multi-host scale, migrate the order and capacity transactions to PostgreSQL with locked due jobs and consistent row lock order. Keep the database uniqueness rules. Move location preselection to Redis GEO with freshness timestamps and cleanup. Fan out committed changes via a broker. Re-run tests with real traffic distributions, especially large numbers of SSE clients. Two simultaneous deliveries are supported by capacity. Route-optimized batching and surge-aware assignment are not implemented.
