# Chaos experiment report: catalog-errors

| | |
|---|---|
| **Verdict** | **ABORTED** |
| **Run** | 2026-12-09 15:25:28 → 15:26:06 (38 s) |
| **Environment** | local docker compose (make up / make obs-up) |
| **Blast radius** | catalog reserve route only, local stack, 40 s |

## Hypothesis

When 30% of catalog stock reservations fail with 500, orders' retry (3 attempts,
full-jitter backoff, idempotency key) hides almost all of it: checkout success stays
>= 95% (0.3^3 = 2.7% expected failures) and stock is never reserved twice.
Browsing is unaffected.

## Method

Baseline 15 s → inject 40 s → recovery 15 s, probing each endpoint at 4 req/s.

```
15:25:43 PUT http://localhost:8001/admin/faults {"error_rate": 0.3, "route": "/products/{product_id}/reserve"}
15:25:51 ABORT: checkout success < 0.5
15:25:51 DELETE http://localhost:8001/admin/faults {}
```

## Results

| Phase | Probe | Requests | Success | p50 | p95 | Stale | Status codes |
|---|---|---:|---:|---:|---:|---:|---|
| baseline | browse | 60 | 100.0% | 16 ms | 23 ms | 0 | 200×60 |
| baseline | checkout | 60 | 100.0% | 14 ms | 21 ms | 0 | 201×24, 409×36 |
| inject | browse | 32 | 100.0% | 15 ms | 163 ms | 0 | 200×32 |
| inject | checkout | 32 | 56.2% | 14 ms | 161 ms | 0 | 409×18, 503×14 |
| recovery | browse | 60 | 100.0% | 13 ms | 18 ms | 0 | 200×60 |
| recovery | checkout | 60 | 53.3% | 13 ms | 17 ms | 0 | 409×32, 503×28 |

## Hypothesis checks

- [x] **inject**: browse success >= 99.0% (actual 100.0%)
- [ ] **inject**: checkout success >= 95.0% (actual 56.2%)
- [ ] **recovery**: checkout success >= 99.0% (actual 53.3%)

> The abort condition fired: the fault was rolled back early to protect users.

## Observations

- Checkout success fell to ~55% although only 30% of catalog calls failed: the circuit breaker **opened** (`circuit_breaker_transitions_total{to="open"}` = 1).
- Cause: the breaker counted every retry *attempt*. A failed call followed by retries puts 2-3 failures in the window, so a 30% attempt error rate looked like 50%+.
- The breaker then stayed open for its 10 s reset timeout after the fault was removed, so the recovery phase also failed (53%).
- Browsing was not affected (100%): the fault was isolated to the reserve route as designed.

## Follow-up actions

| Action | Owner | Status |
|---|---|---|
| Breaker must wrap the whole retry loop and record one result per logical call | orders | Done (catalog_client.py `_request`) |
| Unit test: transient 5xx is retried and the order succeeds | orders | Done |
| Re-run the experiment | SRE | Done: run 2 passed |
