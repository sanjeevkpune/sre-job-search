# ShopTrafficAnomaly

| | |
|---|---|
| **Severity** | ticket (business hours) |
| **Owner** | shop |
| **Dashboard** | sre-shop / Overview (request rate), Explore: `service:http_requests:rate5m:anomaly_score` |

## What it means
A service's request rate has been more than 4 standard deviations away from the same time on the
last three days for 10 minutes. It is a "this is unusual" signal, not a "users are hurting" signal:
SLO burn-rate alerts page for that. Rules: `deploy/helm/sre-shop/files/prometheus/shop-anomaly.yml`.

## Triage
1. Direction: `service:http_requests:rate5m:residual{service="..."}`. Negative = less traffic than usual, positive = more.
2. **Less traffic**: is something upstream broken (DNS, CDN, load balancer, the frontend for a backend service)?
   Check the error ratio and the SLO dashboard of the caller. A drop with no errors can still be an
   outage *before* your service (users can't reach you, so you see no errors).
3. **More traffic**: one client? Top routes and user agents in Loki (`{service="frontend"} | json | line_format "{{.path}}"`),
   a bot, a retry storm from a dependency (week 6), a marketing campaign nobody announced.
4. Recent change? Deploy annotations on the dashboard, Argo CD history.
5. Seasonality broken by the calendar: holidays, a sale day, the first day after a long weekend.
   The baseline only knows the last three days.

## Mitigate
- Outage upstream: follow that service's runbook, open an incident if users are affected.
- Bot or abusive client: rate limit at the edge (ALB/WAF rule), not in the app.
- Retry storm: check circuit breaker state (`ShopCircuitBreakerOpen`), reduce retries.
- Expected event: acknowledge, note it in the ticket. If it repeats (every month-end), add it to the alert's
  `unless` clause or a silence with an end time.

## After
If the alert was noise, record why in the ticket and tune: threshold, `for:`, minimum traffic, or a
longer seasonal history (same time last week once you have weeks of data).
