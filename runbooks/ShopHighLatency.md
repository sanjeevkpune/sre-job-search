> **Retired in week 5.** Replaced by SLO burn-rate alerts: see [SLOBurnRate.md](SLOBurnRate.md). Kept because the triage steps are still useful.

# ShopHighLatency

| | |
|---|---|
| **Severity** | ticket (work hours) |
| **Dashboard** | Service detail → p95 by route, heatmap, CPU throttling |

## What it means
p95 latency above 500 ms for 10 minutes. Users notice slowness; nothing is failing yet.

## Triage
1. One route or all routes? One route → that code path or its dependency. All routes → saturation.
2. Saturation (USE): CPU near request/limit? **CPU throttling ratio** > 25%? Memory near limit? In-flight requests rising?
3. Dependency latency panel: is catalog or postgres slow?

## Mitigate
- Throttled → raise CPU limit or remove it (keep requests), or scale out.
- Dependency slow → see that dependency; consider shorter timeouts so failures are fast (week 6).
- Traffic spike → scale out.

## Diagnose
Week 4: open a slow trace and see which span takes the time.
