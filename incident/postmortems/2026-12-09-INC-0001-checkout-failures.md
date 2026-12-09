# Postmortem: INC-0001 Checkout slow and failing, browsing slow

> **Example postmortem from a lab game day.** The failure was injected on purpose (chaos
> experiment `catalog-slow`, week 6), but the defects it exposed were real and the numbers below
> come from that run (`chaos/reports/2026-12-09-1529-catalog-slow.md`). Written as it would be
> for a production incident, to practise the format.

| | |
|---|---|
| **Severity** | SEV2 (would have been SEV1 at peak traffic: checkout SLO) |
| **Date** | 2026-12-09 |
| **Duration** | 40 s of injected fault in the lab; in production the same defects would last until rollback |
| **Incident commander** | on-call primary |
| **Authors** | SRE team |
| **Status** | final |

## Summary
A slow dependency (catalog stock reservations: half of them took 2.5 s) caused 30% of checkouts
to fail and made **browsing** slow as well (p95 from 14 ms to 3 s), although browsing does not use
the slow path. Two defects in our own code turned a partial slowdown into a shop-wide one. Both
were fixed the same day and the experiment passed on re-run.

## Impact
- Checkout success during the fault: **69.6%** (16 of 23 probe checkouts OK; 7 × 503).
- Browse p95: **3,015 ms** (baseline 14 ms). Success stayed 100%, but slowly.
- In production at 5 checkouts/s for 30 minutes this would be ~2,700 failed checkouts and about
  60% of the monthly `checkout-availability` error budget (99.9%).

## Timeline (UTC, lab run)

| Time | Event |
|---|---|
| 15:29:12 | Baseline: browse 100% / p95 31 ms, checkout 100% / p95 30 ms |
| 15:29:27 | **Trigger:** 50% of catalog `/reserve` calls delayed 2.5 s |
| 15:29:30 | Checkout p50 rises to ~2 s; first frontend 503s (frontend timeout 3 s) |
| 15:29:30 | **Browse p50 also ~2 s** (unexpected) |
| 15:30:07 | Fault removed (end of injection window) |
| 15:30:08 | Browse and checkout back to baseline within one probe interval |
| 15:30:30 | Investigation: catalog itself answers `/products` in 2 ms during the fault → slowness is in the frontend |
| 15:31:00 | Root cause 1 found: blocking call in `async def place_order` |
| 15:31:30 | Root cause 2 found: orders' retries outlive the frontend's timeout |
| 15:31:45 | Fixes deployed; re-run passed (`2026-12-09-1531-catalog-slow.md`) |

## Detection
In the lab the chaos runner measured it. In production: the `checkout-availability` burn-rate
alert would page within ~5 minutes at this error rate (week 5). **Gap:** nothing would have told us
that *browsing* latency was affected by checkout; the `shop-latency` SLO would have shown it, but
only as a ticket-level burn.

## Contributing factors

| Factor | Type |
|---|---|
| Catalog reservations became slow (injected; in reality: DB lock, GC, noisy neighbour) | trigger |
| `place_order` in the frontend is `async def` but called a **blocking** HTTP client, freezing the event loop for every request in that process | latent condition |
| orders → catalog: 2 s timeout × 3 attempts + backoff = up to ~6 s, but the frontend gives up after 3 s, so orders kept working for requests that had already failed | latent condition |
| No review rule or lint for blocking calls inside async handlers | process |
| Timeouts were chosen per service, never checked as a chain | process |

5 whys for the browse slowdown: browsing was slow → the frontend process stopped serving requests
while checkouts waited → the event loop was blocked → a sync HTTP call ran inside `async def` →
FastAPI only moves `def` handlers to a thread pool, and the handler had to be `async` to read the body
→ nobody knew that trade-off.

## What went well
- The fault was isolated to one route by design; recovery was immediate when it was removed.
- Idempotency keys meant timed-out reservations could be retried safely.
- Metrics (`dependency_requests_total{outcome="ReadTimeout"}`) and traces showed the slow spans at once.

## What went badly
- One slow dependency affected an unrelated feature (missing bulkhead).
- Our hypothesis (checkout ≥ 90%) was impossible: 3 attempts at 50% slow can't exceed 87.5%.

## Where we got lucky
- We found this in a lab, not on a sale day.

## Action items

| Action | Type | Owner | Priority | Status |
|---|---|---|---|---|
| Run blocking calls in the thread pool (`run_in_threadpool`) in async handlers | prevent | frontend | P1 | done |
| Deadline budget: 0.8 s per attempt, all attempts by 2.7 s < frontend 3 s | prevent | orders | P1 | done |
| Lint/review rule: no sync I/O in `async def` | prevent | platform | P2 | open |
| Document the timeout chain in the architecture page and check it in review | process | SRE | P2 | open |
| Alert when browse latency rises while only checkout dependencies are slow (bulkhead check) | detect | SRE | P3 | open |
| Do the maths for every chaos hypothesis before running it | process | SRE | P3 | done (experiment README) |
