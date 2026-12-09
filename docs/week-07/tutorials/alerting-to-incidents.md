# From alert to incident: Alertmanager webhooks and the incident bot

## 1. Alertmanager recap (week 3) and what it sends

Alertmanager receives alerts from Prometheus and does four things:

| Feature | Meaning | Config |
|---|---|---|
| **Grouping** | alerts with the same `group_by` labels go out as one notification | `group_by`, `group_wait`, `group_interval` |
| **Deduplication** | the same alert from 2 Prometheus replicas = one alert | automatic (by label set) |
| **Inhibition** | suppress alerts when a related, more important one fires | `inhibit_rules` |
| **Silencing** | mute matching alerts for a time window (maintenance) | UI / `amtool silence add` |
| **Routing** | a tree of matchers picks the receiver | `route.routes` |

A webhook receiver gets JSON like `apps/incidentbot/tests/sample-alert.json`:

```json
{ "version": "4", "groupKey": "{}/{severity=\"page\"}:{alertname=\"SLOErrorBudgetBurn\", service=\"orders\"}",
  "status": "firing", "receiver": "oncall-page",
  "groupLabels": {...}, "commonLabels": {...}, "commonAnnotations": {...}, "externalURL": "...",
  "alerts": [ { "status": "firing", "fingerprint": "a1b2c3", "labels": {...}, "annotations": {...},
                "startsAt": "2026-12-09T15:40:00Z", "endsAt": "0001-01-01T00:00:00Z" } ] }
```

Important properties:
- Alertmanager **re-sends** the whole group every `group_interval` when it changes and every
  `repeat_interval` while firing. A receiver must be idempotent.
- With `send_resolved: true` you get a `resolved` notification when all alerts in the group clear.
- `groupKey` is stable for a group: the natural deduplication key.
- `startsAt` is when the alert condition began (minus `for:`), the best automatic estimate of impact start.

## 2. What incident-bot does with it

```
POST /webhook/alertmanager
  firing:
    open incident with same groupKey?           -> duplicate (count it, maybe raise severity)
    else open incident for the same service?    -> correlated: alert joins it ("Related alert joined")
    else                                         -> new incident: SEV from labels, IC = on-call primary,
                                                    started_at = earliest startsAt, chat message
  resolved:
    incident open and not yet mitigated          -> status mitigated, "alerts cleared" in timeline
```

Why not auto-resolve? Alerts clearing means the symptom stopped, not that the incident is over:
the fix may be temporary, data may need repair, and someone must decide. Humans resolve.

Correlation by service is deliberately simple. Real tools correlate by time window, topology
(service graph), change events and ML. Over-correlation is a risk too: two unrelated problems in one
incident confuse responders. The IC can always declare a second incident.

## 3. Severity policy as code

`apps/incidentbot/app/policy.py` maps labels to SEV levels. Benefits of policy in code: reviewed
in PRs, unit-tested, the same for everyone. Labels that drive it come from the alert rules
(`severity`, `slo`, `service`) and an explicit override label `sev`.

## 4. On-call schedule and escalation

`oncall.yaml`: a weekly rotation (`start`, `shift_days`, `members`), `overrides` for swaps, and an
escalation policy (`after_minutes` → `notify`). `GET /oncall` answers "who is on call", and an
unacknowledged incident shows `escalate_to`.

Two layers of escalation:
1. In the paging tool (PagerDuty/Opsgenie escalation policies): page the secondary after 5 min.
2. As a Prometheus alert: `IncidentUnacknowledged` fires if a SEV1/2 stays `triggered` for 15 min
   (from the bot's `incidents_open{status="triggered"}` gauge). It goes via the **fallback** route.

## 5. Don't page through the pager

If the incident tooling is down, alerts about it must take another path. In `alertmanager.yml` the
first route matches `notify="fallback"` and sends to a separate receiver (email/SMS/second paging
provider in real life). Also consider a **dead man's switch**: an always-firing alert (kube-prometheus-stack's
`Watchdog`) sent to an external service that pages you when it *stops* arriving: it catches a dead
Prometheus or Alertmanager.

Test routing in CI, like code: `amtool config routes test --verify.receivers=fallback notify=fallback severity=page`
(CI job `alertmanager`, `make am-test`).

## 6. Real paging tools

PagerDuty / Opsgenie / Grafana OnCall receive the same Alertmanager webhook (or a native integration):

```yaml
receivers:
  - name: pagerduty
    pagerduty_configs:
      - routing_key_file: /etc/alertmanager/secrets/pd-routing-key   # Events API v2
        severity: '{{ if eq .CommonLabels.severity "page" }}critical{{ else }}warning{{ end }}'
        description: '{{ .CommonAnnotations.summary }}'
        links: [{ href: '{{ .CommonAnnotations.runbook_url }}', text: runbook }]
```

They add phone/SMS/push delivery, acknowledgement, escalation policies, schedules with overrides,
incident timelines, Slack integration, analytics. AWS has Incident Manager (Systems Manager) with
response plans, escalation and runbook automation.

## 7. Metrics the bot exposes

| Metric | Use |
|---|---|
| `incidents_total{severity,source}` | incident rate, alert vs manual declarations |
| `incidents_open{severity,status}` | open incidents, unacknowledged escalation alert |
| `incident_alerts_total{outcome}` | new / duplicate / correlated / resolved: noise absorbed |
| `incident_time_to_acknowledge_seconds{severity}` | paging health (histogram) |
| `incident_time_to_mitigate_seconds{severity}` | response quality (histogram) |

Dashboard: *sre-shop / Incidents*.
