# Resilience patterns: timeouts, retries, idempotency, circuit breakers, degradation

Code: `apps/shopcommon/shopcommon/resilience.py`, `apps/orders/app/catalog_client.py`,
`apps/catalog/app/main.py`, `apps/frontend/app/main.py`.

## 1. How distributed systems fail

A monolith mostly fails cleanly: it is up or down. Microservices fail **partially**:

| Failure | What the caller sees | Typical cause |
|---|---|---|
| Crash / not listening | `ConnectError` immediately | pod killed, OOM, deploy, wrong port |
| Errors | fast `5xx` | bug, bad config, dependency of the dependency |
| **Slowness** | nothing, until a timeout | GC, saturation, lock contention, DB stall, noisy neighbour |
| Black hole | nothing, forever (no timeout set) | paused DB, dropped packets, firewall dropping SYN |
| Wrong answers | `200` with bad data | bug, stale cache, split brain |

**Slow is worse than down.** A dead dependency fails in milliseconds. A slow one holds your
threads, connections and memory while you wait, and the queue behind it grows until *you* fall over
too. That is a **cascading failure**. Most patterns below exist to turn "slow" into "fast fail".

## 2. Timeouts

Rule 1: **every network call has a timeout.** Defaults are often infinite (`requests` has none,
many DB drivers wait forever).

Rule 2: **timeouts shrink down the call chain.** If the frontend waits 3 s, orders must be done
(all retries included) in less than 3 s, or it is working for a user who already got an error.
In this repo:

```
frontend  UPSTREAM_TIMEOUT_S    3.0 s
orders    CATALOG_CALL_BUDGET_S 2.7 s  (whole call, all attempts)
orders    CATALOG_TIMEOUT_S     0.8 s  (one attempt)
```

Chaos finding F3 was exactly this rule being broken (2 s × 3 attempts > 3 s).

How to pick a value: start from the dependency's p99 latency (from week-3 metrics) plus margin.
Catalog p99 is ~20 ms, so 0.8 s is generous. Too short = false failures under normal load; too long =
you only find out when everything is queued.

Kinds of timeout: **connect** (TCP handshake, should be short, ~1 s), **read** (time between
bytes), **total/deadline** (whole request). `httpx.Client(timeout=0.8)` sets all of them.

**Deadline propagation** (gRPC does it natively): the caller sends "you have 2.1 s left" in a
header, each hop subtracts what it used. Better than fixed numbers per service; not built here (open action).

## 3. Retries

Retries turn transient failures (one bad pod, a dropped packet, a deploy) into successes.
They also multiply load, so they need rules:

1. **Only retry transient errors**: timeouts, connection errors, 502/503/504, 429. Never 400,
   404, 409, 422: the second attempt gets the same answer.
2. **Only retry safe operations**: GET, or a write that carries an **idempotency key**.
3. **Cap attempts** (3 is typical) and a **deadline budget** (`retry(start_by=...)`).
4. **Back off exponentially with jitter.**
5. **Retry at one layer only.** If frontend, orders and the HTTP library all retry 3 times, one
   failing call becomes 3 × 3 × 3 = 27 calls. Here only orders retries.
6. **Stop when the breaker is open.**

### Exponential backoff with full jitter

```python
sleep = random.uniform(0, min(cap, base * 2 ** attempt))   # attempt = 0, 1, 2 ...
```

Without jitter, 1,000 clients that failed at the same moment all retry at +100 ms, +200 ms,
+400 ms: synchronized waves that knock the recovering service down again (**thundering herd**).
Full jitter spreads them across the whole interval. Source: AWS Architecture Blog,
"Exponential Backoff And Jitter".

### Retry budgets (the next step)

Even with all rules, retries can triple load on a service that is failing *because* of load. A
**retry budget** (Envoy, Finagle, gRPC) says: retries may add at most 10% to normal traffic.
Once spent, fail without retrying. Listed as an open action in the chaos report.

## 4. Idempotency

An operation is **idempotent** if doing it twice has the same effect as once. `GET`, `PUT`,
`DELETE` are by definition. `POST /reserve` is not: two calls reserve two units.

Why it matters for retries: when a call **times out**, you do not know whether the server did
the work. Retrying a non-idempotent call can double-charge a card or double-reserve stock.

The fix: the client creates a unique **Idempotency-Key** per logical operation and sends the
same key on every retry. The server remembers key → result and replays the result instead of
doing the work again (Stripe's API popularised this).

In this repo:
- orders creates the order id **before** reserving, and the key is `"<order_id>:<line index>"`.
- catalog keeps an LRU of key → response and answers a replay with header `idempotent-replay: true`
  and counts `catalog_reservations_total{outcome="replayed"}`.

Production notes: store keys in a shared store (Redis/DynamoDB with a TTL of 24 h), not in pod
memory: with 2 replicas, the retry can land on the other pod (chaos finding F5). Store the key in
the **same transaction** as the effect, or a crash between the two breaks the guarantee.

## 5. Circuit breaker

Named after the electrical part: when too many calls fail, stop calling for a while.

```
          failures ≥ 50% of last 20 calls (min 10)
 CLOSED ─────────────────────────────────────────► OPEN ──── every call fails at once
   ▲                                                │        (CircuitOpenError → 503 in ms)
   │ trial call succeeds                            │ reset_timeout (10 s) passed
   │                                                ▼
   └──────────────────────────────────────────── HALF_OPEN ── ONE trial call let through
                trial call fails → back to OPEN ◄──┘
```

Why: (1) users get a fast error instead of a slow one; (2) the sick dependency gets breathing room
to recover; (3) your own threads are not all stuck waiting.

Settings (chart values / env): `CB_FAILURE_THRESHOLD=0.5`, `CB_MIN_CALLS=10` (don't open on
1 failure out of 1), window 20, `CB_RESET_TIMEOUT_S=10`.

**Where the breaker sits matters** (chaos finding F1). Wrapped around each retry *attempt*, a
30% error rate looks like 50%+ because failures cluster in retries, and the breaker opens when
retries could have saved almost every call. Here the breaker wraps the whole retry loop and
records one result per logical call. (Resilience4j users: the order of decorators —
`Retry(CircuitBreaker(call))` vs `CircuitBreaker(Retry(call))` — is the same decision.)

What counts as failure: connection errors, timeouts, 5xx. **Not** 4xx: a 404 means catalog is
healthy and answering.

Metrics: `circuit_breaker_state` (0/1/2), `circuit_breaker_transitions_total{to}`,
`dependency_requests_total{outcome="circuit_open"}`. Alert: `ShopCircuitBreakerOpen` (ticket).

Per-process state: each orders pod has its own breaker. That is normal (and what Hystrix,
Resilience4j, Polly do). A service mesh (Istio/Envoy "outlier detection") can do it per endpoint instead.

## 6. Bulkheads

From ship design: separate compartments so one leak does not sink the ship. In software: separate
pools (threads, connections, pods) per dependency or per feature, so one slow dependency can only
exhaust *its* pool.

Chaos finding F2 is a bulkhead failure: a slow checkout blocked the frontend's single event loop,
so browsing (a different feature) froze too. The fix used the thread pool for the blocking call.
Stronger bulkheads: a separate connection pool per upstream (`httpx.Limits(max_connections=...)`),
separate deployments for browse and checkout traffic, Kubernetes resource limits, per-tenant rate limits.

**Async Python trap:** inside `async def`, any blocking call (sync HTTP client, `time.sleep`,
sync DB driver, heavy CPU) stops *every* request on that worker. Use `def` handlers (FastAPI runs
them in a thread pool), `await run_in_threadpool(...)`, or async clients.

## 7. Graceful degradation and fallbacks

When a dependency is down, what is the *least bad* answer?

| Feature | Fallback here | Other options |
|---|---|---|
| Product list | last good response, header `x-served-stale: true` | CDN with `stale-if-error`, static default list |
| Single product | none (503) | per-item cache |
| Checkout | fast 503 "please retry" | queue the order (SQS) and confirm later |
| Recommendations (typical) | hide the widget | popular items |

Rules: make degraded responses **visible** (header, metric `frontend_degraded_responses_total`,
UI hint), keep fallbacks **simple** (a fallback that calls another service can fail too), and
**test them**: an untested fallback is usually broken on the day you need it.

## 8. Compensation (sagas)

A checkout reserves stock for several lines. If line 2 fails after line 1 was reserved, line 1's
stock is stuck. There is no distributed transaction across services, so we **compensate**: undo
the completed steps with a reverse action (`POST /products/{id}/release`, with the same
idempotency key so a retried release cannot add stock twice).

This is a **saga**: a sequence of local transactions, each with a compensating action.
Orchestrated sagas (one coordinator, like `place_order`) vs choreographed (services react to events).
Compensation can fail too: we log loudly ("manual reconciliation needed"). In production, put the
compensation on a durable queue and add a reconciliation job.

## 9. Load shedding and rate limiting (overview)

When demand exceeds capacity, reject some requests early (429/503) so the rest succeed, instead of
everyone timing out. Examples: concurrency limits in the server, Envoy/ALB rate limits, priority
queues (keep checkout, shed recommendations). Kubernetes HPA adds capacity, but it takes minutes:
shedding protects you until it arrives.

## 10. Cheat sheet

| Pattern | Protects against | Setting in this repo |
|---|---|---|
| Timeout | slow / black-hole dependency | 0.8 s per attempt |
| Deadline budget | working after the caller gave up | 2.7 s total, start_by 1.9 s |
| Retry + jitter | transient errors | 3 attempts, base 0.1 s, full jitter |
| Idempotency key | duplicate effects from retries | `Idempotency-Key: <order>:<line>` |
| Circuit breaker | cascading failure, retry storms | 50% of 20, min 10, 10 s reset |
| Bulkhead | one slow path starving others | thread pool for blocking calls |
| Fallback | dependency down | stale product list |
| Compensation | partial failure across services | `/release` |
| PDB / replicas / spread | pod, node, AZ loss | see kubernetes-availability.md |
