# Tutorial: SLIs, SLOs and error budgets

## 1. Definitions

| Term | Definition | Example |
|---|---|---|
| **SLI** (indicator) | a measurement of service level, best expressed as *good events / valid events* | 99.62 % of `/api` requests were not 5xx in the last 30 days |
| **SLO** (objective) | a target for an SLI over a time window | ≥ 99.5 % over a rolling 30 days |
| **SLA** (agreement) | a contract with consequences (credits, penalties) if missed | 99.0 % monthly or 10 % service credit |
| **Error budget** | 1 − SLO: the amount of unreliability you are allowed | 0.5 % of requests |

SLA < SLO < what you actually achieve. The SLO is internal and stricter than any SLA, so you get warned before you owe money.

## 2. Choosing SLIs: the menu

| Type | Good event | Typical for |
|---|---|---|
| Availability | request served without server error | APIs, web |
| Latency | request faster than threshold | user-facing APIs |
| Quality | response not degraded (e.g. full results, not fallback) | search, recommendations |
| Freshness | data updated within X minutes | pipelines, caches, dashboards |
| Correctness | output correct (checked by probes/reconciliation) | billing, ledgers |
| Throughput / coverage | records processed / expected | batch jobs |
| Durability | data retrievable | storage |

Where to measure, from best user fidelity to easiest:
1. **Client** (real user monitoring in the browser/app): closest to the user, noisy.
2. **Synthetic probes**: consistent, but only test what you script.
3. **Load balancer**: catches app crashes, misses client-side issues.
4. **Server** (our choice in the lab): rich labels, misses anything before the app.

## 3. Choosing objectives

- Start from what users need and what the system can achieve today (look at the last 4 weeks of data). Don't start from "five nines".
- Each extra nine is roughly 10x harder and costlier.
- Dependencies cap you: a service can't be more available than its hard dependencies multiplied together (0.999 × 0.999 ≈ 0.998).
- Different journeys deserve different objectives (checkout 99.9 % vs browse 99.5 %).
- Latency SLOs are usually "X % of requests under T ms" (a threshold), not "p99 < T" (a percentile): thresholds aggregate correctly and are exact with matching histogram buckets.

Allowed full-outage time:

| SLO | per 30 days | per week | per day |
|---|---|---|---|
| 99 % | 7 h 12 m | 1 h 41 m | 14 m 24 s |
| 99.5 % | 3 h 36 m | 50 m | 7 m 12 s |
| 99.9 % | 43 m | 10 m | 1 m 26 s |
| 99.95 % | 21 m 36 s | 5 m | 43 s |
| 99.99 % | 4 m 19 s | 1 m | 8.6 s |

## 4. Windows

- **Rolling** (last 30 days): smooth, what users feel; our choice.
- **Calendar** (this month): matches reporting and SLAs; resets on the 1st, so behaviour near month-end can be odd.

## 5. Request-based vs time-based SLOs

- **Request-based** (ours): % of good requests. Natural for high-traffic services. Low traffic → each failure is a big percentage.
- **Time-based**: % of good minutes (a minute is good if its error ratio < X). Better for low-traffic or batch services, and closer to how SLAs are written.

## 6. Error budgets in practice

The budget turns reliability into a shared, numeric resource:
- Budget left → ship features, run experiments, do risky migrations.
- Budget gone → focus on reliability until it recovers.

This ends the "dev wants speed, ops wants stability" argument: both agree on the number in advance. See `slo/docs/error-budget-policy.md`.

## 7. Writing an SLO document

Sections (our two examples follow this): service and owner; users and critical journeys; SLIs with exact definitions and what is excluded; objectives and windows with rationale; alerting; error budget policy link; dependencies; known gaps; review date and change log. The document is a **contract between teams**, so the reasoning matters as much as the numbers.

## 8. Common mistakes

- Too many SLOs (start with 1–3 per service, on the journeys users care about).
- SLIs that don't reflect user pain (CPU, pod restarts).
- 100 % targets (no budget → no releases, no learning).
- SLOs nobody acts on: no policy, no review meeting.
- Ignoring low-traffic periods (no data ≠ good).
- Excluding too much ("that was the database, doesn't count") until the SLO says nothing.
