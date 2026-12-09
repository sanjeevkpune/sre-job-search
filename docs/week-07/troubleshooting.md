# Week 7 troubleshooting scenarios

### 1. Alert fires in Prometheus but no incident appears
- Alertmanager received it? `:9093` UI, or `amtool alert query --alertmanager.url=http://localhost:9093`.
- Routed to the right receiver? `make am-test`; `amtool config routes test severity=page alertname=X`.
- `group_wait` (10 s for pages) not over yet; or the alert is inhibited (`ShopServiceDown` inhibits same-service alerts) or silenced.
- Webhook delivery failing: `docker compose ... logs alertmanager | grep -i webhook` (connection refused = bot down, 422 = payload mismatch).
- Bot logs: `docker compose ... logs incidentbot`.

### 2. One problem created three incidents
- Different `groupKey`s and no `service` label in common: correlation needs the same `service`.
  Add a `service` label to the alert rules, or group by fewer labels in Alertmanager.
- An incident was resolved and the alert re-fired: by design a new incident (re-occurrence). Link them in the postmortem.

### 3. Incident shows mitigated but users still see errors
- The alerts cleared (e.g. traffic dropped at night, or the alert's window passed), not the problem.
  The bot moves to mitigated on "all alerts resolved": the IC must verify impact and can keep working.
  Consider a longer `for:`/resolve_timeout for flappy alerts.

### 4. Pages keep coming for an incident already being handled
- `repeat_interval` (1 h for pages) re-notifies: expected; the bot counts them as duplicates.
- To stop paging humans during a known incident: silence the specific alert in Alertmanager with a comment and expiry linked to the incident, never a broad silence.

### 5. Nobody acknowledged, nothing escalated
- Escalation in the paging tool not configured, or the schedule has a gap (check `/oncall` for the time).
- `IncidentUnacknowledged` needs the bot's metrics scraped (`up{job="incidentbot"}`) and `for: 15m` to pass.
- It routes to `fallback`: is that receiver actually reaching a human?

### 6. Wrong person is incident commander
- `oncall.yaml` start date/time zone: `start` must include the offset (`+05:30`). Shift boundaries are computed from it.
- An override overlaps; the last matching override wins. `make oncall` to check. Then `inc.py commander <id> <name>`.

### 7. `inc.py` says "cannot reach the incident bot"
- Compose: bot on port 8090 (`make obs-up`). Kubernetes: `kubectl -n shop port-forward svc/incidentbot 8090:80` and `INCIDENT_BOT_URL=http://localhost:8090`.
- If the bot is down during a real incident: declare by hand in chat, keep the timeline in a doc, fix the bot later (`runbooks/IncidentBotDown.md`).

### 8. Bot not ready on Kubernetes (`/readyz` 503)
- Database: Secret `orders-db` missing or Postgres not ready; `kubectl -n shop logs deploy/incidentbot`.
- `incidentBot.enabled` true but `postgres.enabled` false without another `DATABASE_URL` Secret.

### 9. Slack messages don't arrive
- `SLACK_WEBHOOK_URL` not set (lab default: messages are only logged; look for `notification` log lines).
- Webhook revoked/rotated: 403/404 in logs `chat notification failed`. Notification failures never block incident creation by design.

### 10. Time to mitigate looks wrong (too long)
- TTM is measured from the first alert's `startsAt`, which is the start of the condition **before** `for:` elapsed: by design closer to user impact.
- Manual declarations use the declaration time as impact start: edit the postmortem if impact began earlier.

### 11. Postmortem timeline is missing what people did
- Actions taken in chat or terminals weren't noted. Make "note before you act" a habit (`inc.py note`), assign a scribe in SEV1s. Rebuild from chat history, deploy logs (Argo CD), CloudTrail, `kubectl` audit logs.

### 12. Status page and internal updates disagree
- Two people wrote updates. Only the comms lead (or IC) updates the status page; use `inc.py status-update` as the base text so the wording follows the current status.

### 13. On-call engineer burning out
- Count pages per shift and night pages on the Incidents dashboard and the weekly review. Fix noisy alerts first, add people to the rota, move to follow-the-sun, give time off after bad nights. Escalate as a reliability risk to management with the numbers.

### 14. `amtool check-config` passes but alerts go to the wrong receiver
- Route order matters: the first matching route wins unless `continue: true`. The fallback route must be **above** the generic `severity=page` route. Test with `--verify.receivers` in CI.
