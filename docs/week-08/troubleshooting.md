# Week 8 troubleshooting scenarios

### 1. Auto-remediation didn't run
- `inc.py remediations`: no entry → the webhook never arrived. Check the alert has the `remediation` label (`:9090/alerts`), and Alertmanager routing: `amtool config routes test remediation=clear-forgotten-fault severity=ticket` must include `remediation`.
- Entry with `disabled` → kill switch on (`REMEDIATION_ENABLED=false`, or `enabled: false` in the YAML).
- `dry-run` → `REMEDIATION_DRY_RUN=true` or `dry_run: true`.
- No match → the label value must equal the rule `name` and every `match` label must match exactly.

### 2. Remediation result `blocked`
- HTTP: target host not in `allowed_hosts` (in Kubernetes `instance` is a pod IP: `10.*` is allowed in the sample; adjust for your CIDR).
- Kubernetes scale: `replicas` above `max_replicas`.

### 3. Remediation result `failed`
- HTTP 403 from the service: the bot's `ADMIN_TOKEN` doesn't match the service's (compose sets both to `drill-token`).
- Kubernetes 403: RBAC. `incidentBot.remediation.kubernetes: true`? `kubectl auth can-i patch deployment/orders -n shop --as system:serviceaccount:shop:incidentbot`.
- Kubernetes 404: the `{container}` label didn't match a Deployment name.
- `not running in Kubernetes`: k8s actions in compose; use approval/suggest locally.

### 4. Remediation keeps saying `cooldown` / `rate-limited`
- Working as designed: the action isn't fixing the cause. Something re-enables the fault, or the leak returns within the hour. Stop and diagnose; never raise the limits to make the loop "work".

### 5. Runbook lint fails in CI
- `has no runbook_url`: add the annotation to the alert.
- `does not exist` / `anchor not found`: file renamed or heading changed; fix the link (anchors are lowercased, spaces become `-`, punctuation dropped).
- `not listed in runbooks/README.md` or `no alert links to it`: add it to the index, or mark the first line `> **Retired ...**`.

### 6. SLA due dates look wrong
- Time zone: `sla.py` assumes IST for naive times; exported data in UTC must carry `+00:00`.
- Holidays not in the calendar; business hours differ per region (use one `Calendar` per support region).
- Ticket created outside hours: the clock starts at the next opening time, by design.

### 7. Ticket report numbers don't match the ticket tool's dashboard
- Different clock (wall-clock vs business hours), on-hold handling, or reopened tickets counted as new.
- Auto-replies counted as first responses in the tool.
- Different "now" for open tickets: the report uses the latest `opened_at` in the file.

### 8. FCR went up but CSAT went down
- L1 closing tickets too early (reopen rate also up?) or deflecting without solving. Pair FCR with reopen rate and CSAT; review a sample of tickets.

### 9. Escalations bounce back and forth between L1 and L2
- Missing hand-off content or unclear criteria. Enforce the hand-off template (evidence, hypothesis, what was tried); write explicit escalation criteria per category in the KB.

### 10. Shift-left increased L1 handling time a lot
- L1 lacks tooling (manual multi-step procedures) or training. Build the safe tool (one-click rerun) before moving the work; measure handle time per category.

### 11. Operating model looks good on paper, nothing changes
- No owner or rhythm: put KPIs in the weekly ops review with named owners for each lever; tie automation backlog items to sprint planning; report progress against the 90-day plan.
