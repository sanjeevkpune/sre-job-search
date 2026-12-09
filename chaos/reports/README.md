# Chaos engineering report: sre-shop, week 6

**Saturday deliverable.** Five experiment runs against the shop on 2026-12-09, what they found,
what we changed, and what is still open. Every number below comes from the generated run
reports in this folder (`run_experiment.py` writes one per run).

## Summary

| # | Experiment | Fault | Result | Report |
|---|---|---|---|---|
| 1 | catalog-errors | 30% of stock reservations return 500 | **FAILED**: breaker tripped, checkout 56% | [run 1](2026-12-09-1525-catalog-errors.md) |
| 2 | catalog-errors | same, after fix | **PASSED**: checkout 95.6%, browse 100% | [run 2](2026-12-09-1528-catalog-errors.md) |
| 3 | catalog-slow | 50% of reservations take 2.5 s | **FAILED**: browse p95 3 s, checkout 70% | [run 1](2026-12-09-1529-catalog-slow.md) |
| 4 | catalog-slow | same, after two fixes | **PASSED**: browse p95 11 ms, checkout 90%, p95 2.6 s | [run 2](2026-12-09-1531-catalog-slow.md) |
| 5 | catalog-down | catalog process killed for 30 s | **PASSED**: browse 100% (stale cache), checkout fails in < 200 ms | [run](2026-12-09-1533-catalog-down.md) |

Two failed runs out of five is a good result: each failure found a real defect **before** a
customer did. Three defects were fixed the same day.

## Findings

### F1. The circuit breaker counted retry attempts, not calls (severity: high)
With a 30% error rate on catalog reservations, retries should have hidden almost all errors
(1 − 0.3³ ≈ 97% success). Instead the breaker opened, and checkout success fell to 56%,
then stayed broken for 10 s after the fault was gone. The breaker recorded every attempt, so one
failed call with two retries put up to 3 failures into a 20-call window.

**Fix:** the breaker now wraps the whole retry loop and records one result per logical call
(`apps/orders/app/catalog_client.py`, `_request`). Run 2: 95.6% success, breaker never opened.

### F2. A slow checkout froze browsing (severity: high)
Only the reserve route was slow, yet `/api/products` p95 went from 14 ms to 3 s. Root cause:
the frontend's `async def place_order` called a blocking HTTP client directly, which blocks
the event loop of the whole process. Every other request waited behind it. Reproduced by
hand: 8.5 s for the product list while three checkouts were in flight.

**Fix:** blocking calls in async handlers run in the thread pool (`run_in_threadpool`).
Run 2: browse p95 11 ms during the same fault.

### F3. orders kept retrying after the user had given up (severity: medium)
orders used a 2 s timeout × 3 attempts + backoff (up to ~6 s). The frontend times out at 3 s.
So 30% of checkouts failed at the frontend while orders was still working on them.

**Fix:** a deadline budget: 0.8 s per attempt, no new attempt after 1.9 s, all attempts
done by ~2.7 s, below the frontend's 3 s. Rule: **timeouts shrink as you go down the call chain.**

### F4. Our hypothesis was mathematically impossible (process)
"Checkout ≥ 90% with half of all attempts slow" cannot pass with 3 attempts: the maximum is
1 − 0.5³ = 87.5%. Write down the expected number **before** the run.

### F5. Catalog keeps stock in memory (severity: medium, open)
Restarting the catalog process resets stock. With 2 replicas, each pod has its own stock and
its own idempotency cache, so a retry that lands on the other pod is **not** deduplicated.
Fine for a lab; a real bug in production. Move stock and idempotency keys to Postgres (or
Redis/DynamoDB with TTL).

## What held up well
- Graceful degradation: with catalog down, 121 product-list responses came from the last-good
  cache, marked `x-served-stale: true`. Users could browse; only checkout failed.
- Fail fast: with the breaker open, 120 checkout calls were rejected in milliseconds instead of
  each waiting for a timeout. This protects both the user and the struggling dependency.
- Idempotency: in every run, `catalog_reservations_total{outcome="reserved"}` equalled
  `orders_total{result="placed"}`: no stock was reserved twice by a retry.
- Compensation: when an order fails half-way, already-reserved stock is released (unit-tested).

## Open actions

| Action | Owner | Priority |
|---|---|---|
| Stock + idempotency keys out of pod memory (F5) | catalog | P1 |
| Retry budget: cap retries at 10% of normal calls so they cannot triple load on a sick dependency | orders | P2 |
| Alert on retry rate: retries hide a sick dependency from error-based alerts | SRE | P2 |
| Queue orders (SQS) when catalog is down, reserve later | orders | P3 (design) |
| Run k8s-pod-kill and k8s-network-delay on EKS; FIS node termination with the shop deployed | SRE | next lab session |
| Make chaos a habit: one experiment per sprint, as a game day with the on-call team | team | ongoing |

## How these runs were made
Local processes on the build machine (same ports and settings as `docker compose`), probes at
3–4 req/s per endpoint, baseline → inject → recovery. `catalog-down` used `pkill` instead of
`docker compose stop`. Reproduce with `make up` (or `make obs-up`) and `make chaos EXP=<name>`.
