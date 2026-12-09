> **Retired in week 5.** Replaced by SLO burn-rate alerts: see [SLOBurnRate.md](SLOBurnRate.md). Kept because the triage steps are still useful.

# ShopHighErrorRate

| | |
|---|---|
| **Severity** | page |
| **Dashboard** | sre-shop / Overview → "Errors: 5xx ratio"; Service detail for `$service` |

## What it means
More than 5% of requests to a service return 5xx for 5 minutes. Users see failures.

## Triage
1. Which service and which route? Service detail → "Requests / s by route and status".
2. 503 vs 500: our services return **503 for dependency failures** and **500 for their own bugs**.
   - 503 on orders → look at catalog/postgres (ShopDependencyFailing is probably firing too).
   - 500 → this service's code or config.
3. Started at a deploy? Deployment annotations on the dashboard, `kubectl -n shop rollout history`.

## Mitigate
- Deploy-related → roll back first, debug later (`git revert` the tag bump).
- Dependency down → fix the dependency; check orders returns clean 503s (not timeouts).
- Single bad pod (errors from one `instance`) → `kubectl -n shop delete pod <pod>`.
- Overload (rate spike + latency) → scale out: `kubectl -n shop scale deploy/<svc> --replicas=N` (and commit it).

## Diagnose
Error logs: `kubectl -n shop logs -l app=<svc> --since=15m | jq -c 'select(.level=="error")'`. Week 4 adds traces.
