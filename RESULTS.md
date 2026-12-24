# Local verification

All 11 integration tests passed on Python 3.12.16 and SQLite 3.55.0. [Test output](evidence/tests.txt) includes authentication, payment races, capacity limits, parallel acceptance, late offers, restart behavior, grounded support and rate limiting.

## HTTP workloads

Each run used a fresh local SQLite file, Uvicorn on loopback, generated JWTs and signed mock payments. The first two scenarios used one embedded worker. The final burst used two independent worker processes against one database. Rider capacity was two in every run.

| Scenario | 300 orders | 200 orders | Two workers |
|---|---:|---:|---:|
| Riders | 100 | 100 | 10 |
| Arrival schedule | 120 s | 20 s | All at once |
| Simulated trip time | 4 s | 4 s | 2 s |
| Location pings | 2,700 | 600 | 16 |
| Assigned and delivered | 300 | 200 | 30 |
| Duplicate assignments | 0 | 0 | 0 |
| Capacity violations | 0 | 0 | 0 |
| Peak active orders per rider | 2 | 2 | 2 |
| READY to first offer, p95 | 0.148 s | 1.237 s | 2.236 s |
| READY to first offer, maximum | 1.329 s | 1.543 s | 2.245 s |
| READY to acceptance, p95 | 1.106 s | 4.558 s | 2.875 s |
| Full elapsed time including deliveries and polling shutdown | 133.97 s | 27.96 s | 6.92 s |

For the 300-order run, 119.626 seconds elapsed between the first and last PLACED events. The last assignment was recorded 128.435 seconds after the first order and the last delivery at 132.889 seconds. The two-minute window applies to arrivals. The process continued until every simulated trip finished.

The database audit counts ASSIGNED events per order and replays assignments and deliveries in commit sequence to detect capacity overflows. It checks that all simulated IDs were assigned and delivered. These scenarios use a controlled fleet with no unrelated orders or cancellations.

[300-order output](evidence/run-300.json) · [200-order output](evidence/run-200.json) · [Two-worker output](evidence/run-two-workers.json)

## Independent checks

- Live SSE demo. The stream reflected READY, PICKED_UP, movement from a 213-second ETA to a 34-second ETA and DELIVERED with no live GPS. Both support questions returned the observed PICKED_UP state.
- Real timeout. With two online riders, the EXPIRED event occurred 30.043 seconds after the first OFFERED event. The old offer returned HTTP 409 and the second rider accepted. The automated test also verifies late acceptance when cleanup has been deliberately delayed.
- Two-worker burst. The first twenty slots filled. Later jobs could use slots as earlier trips finished. Run with RUN_WORKER=0, two instances of python -m app.worker and the following workload.

```sh
python -m scripts.simulate --riders 10 --orders 30 --seconds 0 --trip-seconds 2 --audit-db
```

## Boundaries of the evidence

These are local simulations. They do not validate a public deployment, real network latency, large simultaneous SSE audiences, a full day at city scale or the evaluator's private client. The simulator moves riders along synthetic paths and compresses trips. The ETA is a distance estimate. Docker, the reverse proxy and the GitHub Actions workflow were provided as configuration and have not been executed here.
