# Tutorial: Alerting and Alertmanager

## 1. Principles (from the SRE books, and from years of being paged)

- **Page on symptoms users feel**, not on causes. "Checkout errors > 5 %" pages; "CPU 90 %" does not (if users are fine, it's a ticket or nothing).
- **Every page must be actionable and urgent.** If the right response is "look tomorrow", it is a ticket.
- **Every alert has a runbook.**
- **Fewer, better alerts.** Alert fatigue makes people ignore the one that matters.
- **Require minimum traffic** so 1 error out of 2 requests at 3 a.m. doesn't page (`and service:http_requests:rate5m > 0.1`).
- **`for:`** filters blips; too long delays detection. Week 5 replaces fixed thresholds with SLO burn rates, which fix this trade-off.

## 2. Anatomy of an alert rule

```yaml
- alert: ShopHighErrorRate                      # name: CamelCase, says what is wrong
  expr: service:http_errors:ratio_rate5m > 0.05 and service:http_requests:rate5m > 0.1
  for: 5m                                       # must be true for 5 m continuously (pending → firing)
  labels:                                       # used for routing, inhibition, silencing
    severity: page
    team: shop
  annotations:                                  # human text, templated
    summary: "{{ $labels.service }}: {{ $value | humanizePercentage }} of requests fail"
    description: "..."
    runbook_url: "https://.../runbooks/ShopHighErrorRate.md"
```

Alert states: **inactive → pending** (expr true, waiting for `for`) **→ firing** → resolved.

## 3. Alertmanager pipeline

```
alerts from Prometheus ─► inhibit ─► silence ─► group ─► route ─► throttle/repeat ─► receivers
```

| Feature | Our config | Why |
|---|---|---|
| `group_by: [alertname, service]` | one notification per alert type per service | 50 pods failing = 1 message, not 50 |
| `group_wait: 30s` | wait to collect related alerts | |
| `group_interval: 5m` | updates about a group at most every 5 m | |
| `repeat_interval` | 1 h for pages, 4 h default | reminders while still firing |
| routes by `severity` | page / ticket / info → different receivers | |
| inhibition | `ShopServiceDown` mutes the same service's other alerts | one root alert, not five symptoms |
| silences | created in the UI/API with an expiry and a comment | planned maintenance, known issue |

Receivers: email, Slack, PagerDuty, Opsgenie, Microsoft Teams, webhooks, SNS. Ours is a webhook to `alert-sink` (prints JSON); week 7 swaps in an incident bot.

`amtool` (Alertmanager CLI):
```bash
amtool --alertmanager.url=http://localhost:9093 alert query
amtool --alertmanager.url=http://localhost:9093 silence add alertname=ShopHighLatency --duration=2h --comment="load test"
amtool config routes test --config.file=observability/alertmanager/alertmanager.yml severity=page service=orders
```

## 4. Unit-testing alerts

`observability/prometheus/tests/shop-alerts.test.yml` feeds synthetic series and asserts which alerts fire and when:
- `'0+270x30'` = start at 0, add 270 each step, 30 steps (with 30 s interval → 9 req/s).
- `exp_alerts: []` asserts the alert does **not** fire (as important as the positive case).

Run: `make rules-test` locally, and CI runs it on every push (`validate.yml`).

## 5. Severity model used in this repo

| Severity | Meaning | Delivery | Response |
|---|---|---|---|
| `page` | users affected now, needs a human now | phone/push (PagerDuty) | acknowledge in 5 min, 24/7 |
| `ticket` | degrading or will become a problem | ticket/Slack channel | next working hours |
| `info` | useful context, not an outage | dashboard / business team | none for on-call |

Week 7 maps these to incident severities (SEV1–SEV4).

## 6. Alert quality review (do this monthly in a real team)

For each alert over the last 30 days: how many times did it fire? How many were actionable? Median time to acknowledge? Were any incidents missed by alerts (found by customers)? Delete or downgrade noisy alerts; add alerts for gaps.

## 7. Dead man's switch

If Prometheus or Alertmanager dies, no alerts fire, and silence looks like health. kube-prometheus-stack ships a `Watchdog` alert that always fires; route it to an external heartbeat service (e.g. a "dead man's snitch" / PagerDuty heartbeat) that pages when the heartbeat **stops**.
