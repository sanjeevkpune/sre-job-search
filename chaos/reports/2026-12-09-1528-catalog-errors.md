# Chaos experiment report: catalog-errors

| | |
|---|---|
| **Verdict** | **PASSED** |
| **Run** | 2026-12-09 15:28:12 → 15:29:22 (70 s) |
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
15:28:27 PUT http://localhost:8001/admin/faults {"error_rate": 0.3, "route": "/products/{product_id}/reserve"}
15:29:07 DELETE http://localhost:8001/admin/faults {}
```

## Results

| Phase | Probe | Requests | Success | p50 | p95 | Stale | Status codes |
|---|---|---:|---:|---:|---:|---:|---|
| baseline | browse | 60 | 100.0% | 18 ms | 22 ms | 0 | 200×60 |
| baseline | checkout | 60 | 100.0% | 17 ms | 22 ms | 0 | 201×60 |
| inject | browse | 160 | 100.0% | 20 ms | 151 ms | 0 | 200×160 |
| inject | checkout | 160 | 95.6% | 20 ms | 151 ms | 0 | 201×153, 503×7 |
| recovery | browse | 60 | 100.0% | 17 ms | 24 ms | 0 | 200×60 |
| recovery | checkout | 60 | 100.0% | 17 ms | 24 ms | 0 | 201×60 |

## Hypothesis checks

- [x] **inject**: browse success >= 99.0% (actual 100.0%)
- [x] **inject**: checkout success >= 95.0% (actual 95.6%)
- [x] **recovery**: checkout success >= 99.0% (actual 100.0%)

## Observations

- Run 2, after the breaker fix: checkout success 95.6% during the fault (theory 1 - 0.3^3 = 97.3%), browse 100%.
- `retries_total` rose to 135 while `orders_total{result="dependency_failed"}` stayed at 10: retries absorbed ~93% of the errors.
- The breaker never opened. Recovery was immediate (100%).
- Idempotency keys: every attempt of one order line carried the same `Idempotency-Key`, so no stock was double-reserved (reserved == placed).

## Follow-up actions

| Action | Owner | Status |
|---|---|---|
| Alert on retry rate, not only on errors: retries hide a sick dependency | SRE | Open |
| Retries triple load on a struggling catalog: add a retry budget (max 10% extra calls) | orders | Open |
