# SLOErrorBudgetBurn

| | |
|---|---|
| **Severity** | `page` (burn 14.4x over 1h, or 6x over 6h) · `ticket` (3x over 1d, or 1x over 3d) |
| **Dashboard** | sre-shop / SLOs and error budgets (select the `slo` from the alert label) |
| **SLO definitions** | `slo/specs/shop.yaml`, documents in `slo/docs/` |

## What it means
Users are experiencing failures or slowness fast enough that, if nothing changes, the SLO for
`{{ $labels.slo }}` will be missed. The `burn_rate` label says how fast: at 14.4x the whole 30-day
budget is gone in about 50 hours; 2 % of it is already gone.

## Triage (first 5 minutes)
1. Open the SLO dashboard. Is the 5m error ratio still high (ongoing) or already falling (recovering)?
2. Which SLI? Availability (`*-availability`) → errors. Latency (`shop-latency`) → slow requests.
3. Jump to sre-shop / Overview and Service detail for the `service` label: which route, which status codes, which dependency.
4. Recent change? Deploy annotations, Argo CD history.

## Mitigate
- Started at a deploy → roll back first (`git revert` of the image-tag commit).
- Dependency failing (`ShopDependencyFailing` also firing) → follow that runbook.
- Latency SLO → check saturation (CPU throttling, in-flight requests), scale out.
- If it is a **page** and not mitigated within 15 minutes → declare an incident (week 7).

## After
- Note the budget consumed (dashboard "Error budget remaining") in the incident record.
- If remaining budget falls below the thresholds in the [error budget policy](../slo/docs/error-budget-policy.md), apply the policy.
