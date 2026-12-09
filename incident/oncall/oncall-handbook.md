# On-call handbook: sre-shop

## Rotation
- Weekly, handover **Monday 09:00 IST**, primary + secondary (`apps/incidentbot/app/oncall.yaml`).
- Primary: first responder and default incident commander. Secondary: backup if primary doesn't
  acknowledge in 5 min, and a second pair of hands in a SEV1.
- At least 5 people in the rota (one week in five). Fewer = burnout. Two time zones = follow-the-sun.
- Swaps: edit `overrides` in `oncall.yaml` (via a PR, so everyone sees it) and tell the team.

## Before your shift
- [ ] Laptop, charger, phone with the paging app; test page received (paging tool test button)
- [ ] VPN, AWS SSO, `kubectl` and Grafana access work **now**, not at 3 am
- [ ] Read last week's handover note and open incidents (`inc.py list --open`)
- [ ] Know the recent and planned changes (deploys, migrations, campaigns)

## During your shift
- Acknowledge pages within **5 minutes** (SEV1/2), even if you only say "looking".
- Work the runbook linked in the alert. If the runbook is wrong or missing, fix it after (or open a ticket).
- If you're stuck after 15 minutes, **escalate**. Asking early is a skill, not a weakness.
- Ticket-level alerts: business hours. Info: dashboards only.
- Keep a log of every page, even false ones: it feeds the alert review.

## Handover note (Monday)

```
On-call week <dates>: <name> -> <name>
Pages: <n> (SEV1 <n>, SEV2 <n>), false/noisy: <n> -> <alert names>
Open incidents / follow-ups: <...>
Things to watch this week: <deploys, campaigns, known risks>
Runbooks changed: <...>
```

## Health and fairness
- If you were paged at night, start late the next day. Two night pages in a row: hand the rest of
  the night to the secondary.
- Target: **< 2 pages per on-call shift** on average (Google SRE: max ~2 incidents per 12 h shift).
  More is an alert-quality problem to fix, not a person to toughen up.
- On-call is compensated (time off or pay) as per company policy.
- Holidays and illness: swap without guilt; the rota exists for this.

## Alert quality review (weekly, 30 min)
For each page last week: was it actionable? urgent? did it have a working runbook? Then:
delete, downgrade to ticket, fix the threshold, or fix the system. Track pages per week on the
*Incidents* dashboard.
