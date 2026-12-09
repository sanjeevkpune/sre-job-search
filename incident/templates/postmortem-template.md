# Postmortem: INC-XXXX <title users would recognise>

> Blameless. We look for causes in systems, tools and processes. People acted reasonably with
> the information they had. If a person "made a mistake", ask what made it easy to make.

| | |
|---|---|
| **Severity** | SEV? |
| **Date** | YYYY-MM-DD |
| **Duration** | impact start → mitigated (→ resolved) |
| **Incident commander** | |
| **Authors** | |
| **Status** | draft / in review / final |
| **Review meeting** | date, attendees |

## Summary
Three sentences: what users experienced, for how long, what fixed it.

## Impact
- Users / requests / orders affected (numbers, with the query you used)
- Revenue or SLA impact
- Error budget consumed: X% of the 30-day budget of `<slo>` (SLO dashboard)
- Support tickets received, customer escalations

## Timeline (all times UTC)
Start before the trigger (the change or event), end after resolution. Mark **detection**,
**escalation**, **mitigation** and **resolution**.

| Time | Event |
|---|---|
| | |

## Detection
- How did we find out (alert / customer / support / luck)? How long after impact began?
- Did the right alert fire with the right severity and a useful runbook?

## Response
- Time to acknowledge, time to mitigate. What slowed us down? (access, missing dashboards, unclear ownership)

## Contributing factors
Use 5 whys or a causal tree. There is rarely one root cause; list the trigger, the conditions
that let it cause harm, and the things that made recovery slower.

| Factor | Type (trigger / latent condition / detection gap / response gap) |
|---|---|
| | |

## What went well
## What went badly
## Where we got lucky

## Action items
Each prevents recurrence, improves detection, or speeds up mitigation. Specific, owned, ticketed.

| Action | Type | Owner | Priority | Ticket | Due |
|---|---|---|---|---|---|
| | prevent / detect / mitigate / process | | P1/P2/P3 | | |

## Lessons for other teams
Optional: what should everyone know?
