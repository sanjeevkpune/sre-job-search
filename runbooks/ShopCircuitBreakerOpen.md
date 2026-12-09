# ShopCircuitBreakerOpen

| | |
|---|---|
| **Severity** | ticket |
| **Dashboard** | Overview → Dependencies, `circuit_breaker_state` |
| **Since** | week 6 |

## What it means
A service's circuit breaker to a dependency has been **open** for 2 minutes: at least 50% of
logical calls (after retries) in the last 20 failed, so the service now fails those calls
immediately instead of waiting for timeouts. Users get fast 503s for the affected feature
(for `orders -> catalog`: checkout). Other features keep working.

The breaker is doing its job. This alert exists so the bypassed dependency gets fixed.

## Triage
1. Which pair? `max by (service, dependency) (circuit_breaker_state) == 2`
2. Is the dependency itself down or slow? Its `ShopServiceDown` / SLO burn alerts usually fire too: work that alert.
3. What failed before the breaker opened?
   `sum by (outcome) (rate(dependency_requests_total{service="orders",dependency="catalog"}[10m]))`
   `ReadTimeout` = slow, `ConnectError` = nothing listening, `http_5xx` = it answers with errors.
4. Is the breaker flapping? `increase(circuit_breaker_transitions_total[15m])` by `to`.
   `open -> half_open -> open` repeating = the dependency still fails the trial call.
5. Retry pressure: `rate(retries_total[5m])`. Retries add load to a sick dependency.

## Mitigate
- Fix or roll back the dependency (week-2 rollback: `argocd app rollback` / revert the GitOps commit).
- If the dependency is healthy but the breaker keeps opening, the thresholds may be too tight
  for current traffic: `CB_FAILURE_THRESHOLD`, `CB_MIN_CALLS`, `CB_RESET_TIMEOUT_S` in the chart values.
- Do **not** restart the calling service to "reset" the breaker: it re-opens on the next failures
  and you lose the evidence.

## Verify
`circuit_breaker_state` back to 0, `transitions_total{to="closed"}` incremented, checkout success
back on the SLO dashboard.

## Background
`apps/shopcommon/shopcommon/resilience.py`, `docs/week-06/tutorials/resilience-patterns.md`,
chaos report `chaos/reports/2026-12-09-1533-catalog-down.md`.
