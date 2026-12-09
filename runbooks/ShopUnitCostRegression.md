# ShopUnitCostRegression

| | |
|---|---|
| **Severity** | ticket (business hours) |
| **Owner** | shop + FinOps |
| **Dashboard** | sre-shop / Cost |

## What it means
Serving 1,000 orders costs more than twice its 7-day average for 2 hours. Users are fine; money
is leaking. Either cost went up, or orders went down while capacity stayed the same.

## Triage
1. Cost dashboard → "Cost per service": which service's line moved? `topk(3, delta(service:cost_total:usd_per_hour[6h]))`
2. Volume: `sum(rate(orders_total{result="placed"}[1h]))` against last week. A drop (marketing, outage, holiday) raises unit cost without any waste.
3. Requests vs usage: did someone raise requests or replicas? `service:cost_idle:usd_per_hour`, Git history of `values-lab.yaml`.
4. HPA stuck at max? `kubectl -n shop get hpa`. A heavier release (CPU per request up)? Compare `rate(container_cpu_usage_seconds_total)` per request before/after the deploy annotation.

## Mitigate
- Accidental scale-up: revert the GitOps change.
- Heavier release: profile; roll back if the regression is large and the feature isn't needed now.
- Volume drop: nothing to fix in infra; check HPA min replicas and night-time scale-down (week 10).

## After
Record cause and saving in the FinOps log (`finops/README.md`); tune the alert if it fired on a planned change.
