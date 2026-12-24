# Tomato delivery backend

## Build a live delivery backend

Start with one city and one complete delivery. Then run competing requests to prove that each order and each rider slot have only one owner.

Customer and restaurant requests enter FastAPI. SQLite stores the order and dispatch job together. A worker reads jobs and writes offers. The tracking gateway reads committed state and streams updates to customers.

### Choose a small stack you can explain

| Component | Implementation |
|---|---|
| Python 3.12 + FastAPI | Build typed REST endpoints with Pydantic validation, Swagger UI at /docs and OpenAPI at /openapi.json. Run with Uvicorn. |
| SQLite + R-tree | Keep orders, offers and one latest position per rider on a persistent local disk. Use a spatial index to narrow the search. |
| Durable SQL queue | Save a due job with READY. A background worker owns all rider selection, timeouts and retries. No external broker is required. |
| SSE + HTTPX | Stream status and movement over one HTTP connection. Use HTTPX for the demo, concurrent tests and load simulation. |
| JWT + local ML | Check role and ownership. A small intent classifier selects read-only support tools. Ground each reply in their results. |

### Build in this order

Set up the server and actors first. Complete one paid order, then add the rider index and worker. Prove dispatch safety before implementing tracking, support and the load test. The last pages cover deployment and walkthrough questions.

**Scope of this implementation**  This is a single-host reference project. A one-day average of 50,000 orders is about 0.58 orders per second. The specified two-minute test averages 2.5 per second. Neither figure establishes peak production capacity.

## Run your first delivery

Use Python 3.12, Git and a terminal. Extract the project and open the tomato folder containing requirements.txt. The commands below assume you are in that folder.

### 1. Create a private Python environment

```
# Windows PowerShell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1

# macOS or Linux
python3.12 -m venv .venv
source .venv/bin/activate
```

### 2. Install packages and start the API

```
python -m pip install -r requirements.txt
python -m scripts.init_env
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

The setup script writes an ignored local .env with a random JWT key and evaluation settings. It leaves an existing file alone. Startup creates the database and starts one worker. Keep this terminal running.

### 3. Verify the complete flow in a second terminal

Activate the same environment in the project folder. Visit http://127.0.0.1:8000/docs for Swagger UI. Check /health, then run the demo.

```
python -m scripts.demo
python -m unittest discover -v
```

The demo seeds actors, pays a mock order, requests an offer, accepts it and checks live tracking and support before delivery. Tests use disposable databases.

**Troubleshooting**  If the command py is unavailable, use your installed Python 3.12 executable. If PowerShell blocks activation, use .venv\Scripts\python.exe instead of python. If the eval route returns 404, check ENABLE_EVAL and restart the server.

## Create actors and prove ownership

Start with app/auth.py and app/main.py. A valid token establishes who is calling. Each operation must separately check what that person is allowed to do.

### 1. Seed a small, repeatable test in Bhopal

```
POST /api/eval/actors
{"riders":2,"restaurants":1,"customers":2,
 "near":{"lat":23.2599,"lng":77.4126},"rider_capacity":2}
```

Return riders with id, token and capacity. Restaurants and customers get id and token. Use the first customer to place an order and the second to check that another person cannot read it. Actors start near the supplied coordinates.

### 2. Define permissions for each role

| Component | Implementation |
|---|---|
| Customer | Create, read, track and ask about owned orders. Cancel during PLACED or ACCEPTED. |
| Restaurant | Read its own orders. Accept after payment, mark READY or cancel before pickup. |
| Rider | Write only its own pings, list and accept its own offers. Mark only assigned orders as picked up or delivered. |
| Admin | Inspect orders and delay classifications. Cancel before pickup. Provision through an operator command, never the public seed hook. |
| Payment provider | Prove the origin of raw webhook bytes with the separate signing secret. A customer token cannot mark an order paid. |

### 3. Give every error the same shape

```
Authorization: Bearer <token>
{"error":{"code":"forbidden","message":"Access denied"}}
```

Use 401 for invalid credentials, 403 for permission failures, 404 for missing resources, 409 for conflicts and 422 for bad values. Check the fixed JWT algorithm, issuer, audience, subject, role and expiry. Validate latitude and longitude bounds.

**Checkpoint**  Do not publish a real JWT signing key. The evaluation hook mints tokens on demand. Enable it only for a disposable test deployment.

## Design the data before the routes

Use app/schema.sql as the starting point. Keep the facts needed to recover from an API crash or worker restart in the same database.

| Component | Implementation |
|---|---|
| actors + slots | Persist identity, role and home or restaurant coordinates. Create capacity numbered slots for each rider. A slot holds at most one active offer. |
| orders | Store one customer, restaurant, drop-off, integer total, payment flag, status, optional rider, timestamps, idempotency key and request fingerprint. |
| payments | Make event ID and order ID unique. One order receives at most one successful payment. |
| positions + geo | Overwrite one latest GPS row per rider. Update its R-tree entry in the same transaction. Keep high-frequency pings out of the order log. |
| jobs | Use order_id as the primary key and index due_at. The job persists while waiting for a rider or a deadline. |
| offers | Keep the rider, slot, order, creation time, deadline and state. Enforce unique active offers for each order and each slot. |
| events | Append a small audit record on status, payment and assignment changes. Use it to measure time to offer and audit the load test. |

### Make retries safe

Validate the customer payload and normalize it to canonical JSON. Use a unique pair of customer ID and Idempotency-Key. Inside one write transaction, compare any existing request fingerprint before creating an order.

```
same customer + key + same body     -> same order ID
same customer + key + changed body  -> 409
different customer + same key       -> independent order
```

**Checkpoint**  Race two POST requests with one key. Expect a single database row and one PLACED event. Keep the key in the database so a restart preserves this guarantee.

## Place, pay and prepare an order

The brief does not specify item fields, amount units or cancellation policy. This implementation makes those choices explicit so clients and tests can agree.

### 1. Place as the customer

```
POST /api/orders
Idempotency-Key: lunch-001
{"restaurant_id":"<restaurant-id>",
 "items":[{"sku":"THALI","quantity":2}],
 "dropoff":{"lat":23.265,"lng":77.420}}
```

The server prices two THALI items at 15,000 paise each. Expect id, status PLACED and total 30000. In evaluation mode you can provide total alone with restaurant_id. Omitted dropoff defaults to the customer’s seeded position.

### 2. Confirm payment, then use POST /api/orders/{id}/status

```
{"status":"ACCEPTED"}
```

| Component | Implementation |
|---|---|
| PLACED to ACCEPTED | The owning restaurant acts after a verified payment. The webhook sets paid=true. Restaurant acceptance remains explicit. |
| ACCEPTED to READY | The restaurant marks the food ready. Insert the dispatch job before committing. Return immediately. |
| READY to PICKED_UP | Only the assigned rider can pick up. Accepting an offer attaches a rider and leaves food status READY. |
| PICKED_UP to DELIVERED | The assigned rider completes delivery. Close its active offer so the slot becomes available again. |
| To CANCELLED | Customers can cancel through ACCEPTED. A restaurant or admin can also cancel READY. Remove the job and close the active offer atomically. |

### 3. Reject every other transition

DELIVERED and CANCELLED are terminal. Reject skips and reversals with 409. The mock provider has no refunds endpoint. A real integration would need a separate refund workflow for paid cancellations.

**Checkpoint**  Try ACCEPTED before payment and PICKED_UP before assignment. Inspect GET /api/orders/{id} after each rejection to verify nothing changed.

## Verify the exact webhook bytes

Keep signature verification in app/payments.py. Have the demo send the same byte string it signs. A new JSON serialization can change whitespace or key ordering.

### 1. Match the evaluator’s contract

```
POST /api/payments/webhook
Content-Type: application/json
X-Signature: t=<unix seconds>,v1=<hex digest>

{"id":"evt_01","type":"payment.succeeded",
 "data":{"order_id":"<order-id>","amount":30000}}
```

### 2. Sign the timestamp, a dot and the raw body

```
signed = str(t).encode() + b"." + raw
digest = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
header = f"t={t},v1={digest}"
```

Set WEBHOOK_SECRET=whsec_aiopen_r2_test on the isolated evaluation instance. Use separate private credentials elsewhere. Keep the server clock synchronized.

### 3. Validate before changing any state

| Component | Implementation |
|---|---|
| Signature | Require the expected header format and timestamp within 300 seconds of server time. Compare with hmac.compare_digest. Reject failures with 401. |
| Payload | Validate the type, event ID, order ID and positive integer amount. Confirm the order exists and the amount exactly matches its stored total. |
| Transaction | Require PLACED, unpaid and a new event ID. Insert the payment and update the order in one transaction. Reject duplicates with 409 and no additional effects. |

### 4. Test the failure paths

Start from one valid signed request. Change only the body after signing, sign an old timestamp, sign the wrong amount and resend a successful event. Verify exactly one payment row and one paid event.

**Why two checks matter**  The clock check limits how old a request can be. The unique event ID catches a replay even if it arrives within the allowed time window.

## Find the closest eligible rider

Implement app/geo.py before the worker. A rider can be nearby and still be ineligible because their last ping is old or all their slots are reserved.

### 1. Ingest a ping every five seconds

```
POST /api/riders/{id}/location
{"lat":23.2602,"lng":77.4119}
```

Authenticate the rider and check the path ID. Validate coordinates. Use server receipt time for freshness. Upsert the rider’s latest position, then replace the corresponding R-tree point in the same write transaction.

### 2. Reduce the search area before sorting

| Component | Implementation |
|---|---|
| Bounding rectangle | Start at the restaurant, with a default search radius of 5 km. Query overlapping R-tree points in the surrounding rectangle. |
| Freshness | Require seen_at > now - 60. At exactly 60 seconds a rider is offline, even if their index entry is still present. Recheck when accepting. |
| Free slot | Skip slots held by pending or accepted offers. Skip riders who already timed out in this round for this order. |
| Distance | Use the original coordinates and the Haversine formula to remove points outside the circle. Choose the smallest distance and break ties by rider ID. |

### 3. Budget for GPS traffic

100 riders send about 20 updates per second. At 5,000 simultaneous riders the same interval produces 1,000 per second. Keep only the latest fix in the serving path. Measure write wait time and job lag as you add riders.

For a larger fleet, partition Redis GEO by city, maintain last-seen times separately and remove expired entries. Continue checking freshness at read time. Keep durable slot ownership in the transactional database.

**Checkpoint**  Send pings from two riders at known distances, then age the nearest one by 60 seconds in a test fixture. Only the second rider should receive the offer.

## Reserve a slot in a worker

The HTTP request only records READY and the queue job. Run app/worker.py in the background. Its deadline is stored in SQL, so a restart cannot reset the timer.

### 1. Claim a due job and check its current state

```
BEGIN IMMEDIATE
read one due job and its order
if no longer READY or already assigned: remove job
else: expire any due offer and select the closest eligible rider
if available: reserve one slot and reschedule job for expiry
otherwise: retry the job shortly
COMMIT
```

Keep this transaction short. A worker that crashes before commit leaves a due job for another attempt. After commit the offer and its deadline are durable together. The job is never removed merely because no rider is available.

### 2. Protect the two independent rules

| Component | Implementation |
|---|---|
| One rider per order | A partial unique index limits each order to one PENDING or ACCEPTED offer. A conditional update also requires an unassigned READY order. |
| One order per slot | Each valid slot is a numbered row belonging to one rider. A composite foreign key and a second partial unique index prevent overlapping claims on the same slot. |
| One writer at a time | BEGIN IMMEDIATE serializes writers on this host. Check all conditions after obtaining the write lock. Use a busy timeout and retry transient failures. |

### 3. Accept before the deadline

Check rider identity, PENDING state, current server time, rider freshness and the order inside a write transaction. Change the same reserved offer to ACCEPTED, attach the rider and remove the job together. A failed check rolls back all changes.

**What happens at 30 seconds?**  At or after expires_at the API returns 409, even when the worker is delayed. The worker expires that offer and tries the next rider. After trying everyone, start another round with new offer IDs. A late request cannot revive an old offer.

## Stream movement and ETA

Use app/tracking.py. A customer needs a one-way feed and can keep sending commands through normal HTTP. Server-sent events fit this direction of traffic.

### 1. Establish a private stream

```
curl -N -H "Authorization: Bearer $CUSTOMER_TOKEN" \
  "http://127.0.0.1:8000/api/orders/$ORDER_ID/track"
```

In PowerShell use curl.exe on one line. Authorize the owner before opening the response. A browser client can use fetch with a Bearer header and read the response stream. Keep tokens out of URLs.

### 2. Send a snapshot and follow committed changes

```
event: tracking
data: {"status":"READY","rider_id":"r1","eta_seconds":720,
       "location":{"lat":23.26,"lng":77.41}}
```

The example is shortened for reading. On the wire each JSON payload occupies one data line followed by a blank line. Poll a short database snapshot every 0.5 seconds. Send only changes and occasional keepalive comments. Reconnect for current state.

### 3. Calculate a defensible estimate

| Component | Implementation |
|---|---|
| Before assignment | Return a null ETA. With no rider fix, there is insufficient evidence for a delivery estimate. |
| Before pickup | Sum rider-to-kitchen and kitchen-to-drop-off distances. Apply a road-distance factor of 1.25 and an assumed 20 km/h speed, then add 120 seconds for pickup. |
| After pickup | Use only the remaining rider-to-customer distance. Example: 2 km in a straight line becomes 2.5 km and about 450 seconds. |
| Offline or complete | Suppress stale coordinates and ETA after 60 seconds. Stop exposing GPS after delivery or cancellation. Return zero seconds for delivered orders. |

**Checkpoint**  Move a rider toward the customer after pickup. Check that a new fix arrives and ETA falls. For production, replace assumptions with measured travel times and fan out updates through a broker if many customers subscribe.

## Answer only from order facts

Use app/support.py. The local model recognizes a small set of questions. The order database remains the source of every status, location and time estimate.

### 1. Accept a question with an explicit order ID

```
POST /api/support/ask
{"order_id":"<order-id>","question":"Why is it late?"}
```

Train a small multinomial Naive Bayes classifier on labelled examples of tracking and delay questions. Use recognized terms and a confidence check. Return a clarification for unrelated questions. This path works without an external API key.

### 2. Call read-only functions under the caller’s identity

| Component | Implementation |
|---|---|
| get_order | Enforce customer ownership or admin access. Read current status, payment and timestamps. Never take a claimed status from the question. |
| get_tracking | Return the same live position and ETA snapshot used for SSE. With no recent ping, explicitly report that live tracking is unavailable. |
| classify_delay | Compare the current stage, elapsed time, rider assignment and location freshness against documented thresholds. Return a reason code and observed evidence. |

### 3. Keep explanations honest

If a paid order has been READY for four minutes and has no assigned rider, say “Your order is READY. It is still waiting for a rider.” This is evidence for a dispatch delay. It gives no evidence about traffic, weather or restaurant staffing.

If no threshold is crossed, say that no delay is confirmed. A missing GPS signal means tracking is stale. It does not prove a rider stopped moving. Admins can read classifications through GET /api/admin/delays.

**Checkpoint**  Ask about a different customer’s order, a real delivered order and an unrelated topic. Verify access denial, a grounded terminal status and a clarification. Review the returned tool names and reason code.

## Prove the backend under load

Run tests on a fresh database. A successful response is useful, but the stored history is what tells you whether the same order was ever assigned twice.

### 1. Run the integration suite

```
python -m unittest discover -v
```

| Component | Implementation |
|---|---|
| Order race | Submit the same request concurrently. Require one ID. Change the body with the same key and expect a conflict. |
| Dispatch race | Race two workers and concurrent accept calls. Confirm exactly one accepted assignment per order and at most capacity active slots per rider. |
| Deadline race | Move the fixture clock past the deadline without running cleanup. A late acceptance must fail. Then run a worker and inspect the next rider. |
| Access and payment | Test wrong roles, another customer, bad inputs, tampered body, stale timestamp, amount mismatch and event replay. |
| Live data | Check that a new ping updates location and ETA. Verify the support status matches the same order and no GPS is leaked after delivery. |

### 2. Simulate the two requested workloads

```
python -m scripts.simulate
python -m scripts.simulate --orders 300 --riders 100 --seconds 120
```

The default run uses 200 orders and 100 moving riders. The second spreads arrivals over two minutes. Both use real HTTP, send five-second pings, poll offers and complete deliveries. Use separate runs on a fresh test database to avoid unrelated riders.

### 3. Inspect the evidence

100 riders with capacity two can carry 200 orders at once. The remaining 100 must wait if none finish. Simulate deliveries to release slots. Compare created, assigned and delivered IDs and audit peak simultaneous assignments.

**What the numbers mean**  Report dispatch delay separately from rider response time. A local run measures this build on one machine. Repeat through the deployed URL to include proxy, network and storage latency.

## Deploy and prepare the walkthrough

Use a disposable evaluation server with a persistent local disk. Confirm the brief has unlocked before creating a new public repository. The creation timestamp matters.

### 1. Package the project safely

```
git init -b main
git add .
git status --short
git commit -m "Build Tomato order and dispatch backend"
# Only after unlock, with an authenticated GitHub CLI
gh repo create tomato-dispatch --public --source=. --remote=origin --push
```

Review staged files before the commit. Exclude .env, database files, tokens, request logs and virtual environments. Keep .env.example, README, tests, the simulator and schema in version control.

### 2. Start one instance with durable storage

```
python -m scripts.init_env
docker compose up --build -d
docker compose logs -f api
```

The Compose service uses a named data volume. Put a TLS reverse proxy on the same host, turn off buffering for SSE and allow long connections. Configure the public hostname, restrict management access and verify /health and /docs externally.

For evaluation only, set ENABLE_EVAL=1 and WEBHOOK_SECRET=whsec_aiopen_r2_test. This shared key is public. Never mix the evaluator with real orders. Disable the hook and rotate credentials after testing.

### 3. Understand the operational limit

Use a patched SQLite build with R-tree support. WAL requires same-host storage and has one writer. Monitor write contention, overdue jobs, offer expiry, failed payments and stream disconnects. Back up with SQLite’s online backup API.

To scale across hosts, move order state, slots and jobs to PostgreSQL. Lock due rows with FOR UPDATE SKIP LOCKED, then lock order and slot consistently. Use Redis GEO for preselection and a broker for tracking. Re-run the race tests after migration.

**Submission**  Supply the new public repository URL, public API base URL, /docs link, test commands and measured results. Include the webhook and status assumptions. Never submit your JWT signing key.

## Prepare for the evaluation

Use the checklist below to plan a short demo. The first three questions are the ones named in the brief.

### How do you prevent double assignment?

“I reserve a numbered rider slot in the worker. Two partial unique indexes protect order ownership and slot ownership. Acceptance rechecks the pending offer, deadline and unassigned order in one transaction. Delivery or cancellation frees the slot.”

### What happens if the rider accepts late?

“The server checks the stored expiry time after taking the write lock. Even if cleanup has not run yet, the old offer is rejected. The worker selects the next eligible rider with a new offer ID.”

### How do location writes scale?

“I overwrite one row and one indexed point per rider. The worker first narrows the map to nearby candidates, excludes stale pings and then ranks by distance. At higher write rates I would separate hot GPS updates from durable order transactions.”

### Match the rubric to evidence

| Component | Implementation |
|---|---|
| 45 points | Show concurrency and state tests (20 + 15), then the working docs, token roles and error examples (10). |
| 35 points | Demonstrate an offline rider (10), live movement and a changing ETA (15), then forged and replayed webhook rejection (10). |
| 20 points + bonus | Show grounded support answers (10), tests and deployment steps (10), then demonstrate rate limiting with an HTTP 429 response. |

### Technical references  /  click to open

- [FastAPI  /  API application and interactive documentation](https://fastapi.tiangolo.com/tutorial/first-steps/)
- [SQLite  /  write-ahead logging and patched versions](https://sqlite.org/wal.html)
- [SQLite  /  transaction boundaries](https://sqlite.org/lang_transaction.html)
- [SQLite  /  R-tree spatial indexing](https://sqlite.org/rtree.html)
- [PyJWT  /  validation options](https://pyjwt.readthedocs.io/en/stable/api.html)
- [Python  /  HMAC verification](https://docs.python.org/3/library/hmac.html)
- [MDN  /  server-sent events](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events)
