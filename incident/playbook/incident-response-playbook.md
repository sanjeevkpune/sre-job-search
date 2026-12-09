# Incident Response Playbook: sre-shop

**Week 7 deliverable.** How the shop team detects, declares, runs, communicates and learns from
incidents. Short enough to read at 3 am: the first page is all you need during an incident.

| | |
|---|---|
| **Owner** | SRE team |
| **Applies to** | frontend, catalog, orders, PostgreSQL, the EKS platform under them |
| **Tooling** | Alertmanager → incident-bot (`scripts/inc.py`), Grafana, runbooks/, Slack `#inc-<id>` |
| **Review** | every quarter, and after any SEV1 |

---

## Page 1: the first five minutes

1. **Acknowledge** the page: `inc.py ack <id>` (stops escalation to the secondary at 5 min).
2. **Look at the user impact** first: Grafana → *sre-shop / SLOs* and *Overview*. Who is affected, how badly, since when?
3. **Confirm or set the severity** with the matrix below. When unsure, pick the **higher** one. Downgrading is cheap; being late is not.
4. **Say who is in charge**: you are the incident commander (IC) until you hand over explicitly (`inc.py commander <id> <name>`).
5. **Open the channel** `#inc-<id>` and post the first internal update (template in [comms](#communication)).
6. **Mitigate before you debug.** Roll back, fail over, scale, turn the feature off. Root cause can wait; users can't.

> Anyone can declare an incident: `inc.py declare "what users see" --sev SEV2`.
> No one gets blamed for declaring one that turns out to be small.

---

## Severity matrix

| | SEV1 | SEV2 | SEV3 | SEV4 |
|---|---|---|---|---|
| **User impact** | Shop down or checkout failing for most users; data loss/security | A user-facing feature degraded (errors, slowness) for many users | Limited impact, workaround exists, or internal only | No user impact (near miss, single failed job) |
| **Examples** | frontend down; checkout SLO 14.4x burn; DB lost | catalog 30% errors; latency SLO page; one AZ lost | slow admin page; ticket-level alert during business hours | chaos finding, failed backup retried OK |
| **Who** | IC + ops lead + comms lead + scribe; engineering manager informed | IC (on-call) + help as needed | on-call, business hours | owner team, ticket |
| **Response** | immediately, 24/7 | immediately, 24/7 | same business day | backlog |
| **Status page** | yes, within 15 min | yes if > 30 min or customers notice | no | no |
| **Internal updates** | every 30 min | every 30 min | at milestones | none |
| **Postmortem** | required, review meeting within 5 working days | required | optional (short form) | no |

incident-bot sets the initial level from the alert (`apps/incidentbot/app/policy.py`):
page → SEV2, page on the checkout SLO or frontend down → SEV1, ticket → SEV3, info → SEV4.
The IC changes it when reality differs.

---

## Roles

| Role | Does | Does **not** |
|---|---|---|
| **Incident commander (IC)** | owns the incident: priorities, decisions, delegation, severity, when to escalate, when it's over | fix things hands-on (in a SEV1); IC who debugs stops commanding |
| **Ops / tech lead** | leads the investigation and the change: rollback, failover, fix | talk to customers or executives |
| **Comms lead** | status page, internal updates, executives, support team | debug |
| **Scribe** | keeps the timeline: `inc.py note <id> "..."` for each finding, decision, action | decide |
| **Subject matter experts** | join when the IC asks; answer, then leave | take over without the IC knowing |

In a SEV2 at night one person may hold IC + ops; the IC role is still named. In a SEV1, split
the roles within 15 minutes. The primary on-call is IC by default (from `oncall.yaml`).

**Handover:** the outgoing IC says, in the channel: current state, severity, what has been
tried, current hypothesis, open actions and owners, next update time; then
`inc.py commander <id> <new>`. Handover at least every 4 hours in a long incident: tired people
make bad calls.

---

## Lifecycle

```
detect ──► triage ──► declare ──► mitigate ──► resolve ──► learn
 alert      impact?    inc.py      stop the     fix the     postmortem,
 support    severity   (or bot)    user pain    cause,      actions,
 customer                          (rollback)   monitor     follow-up
             TTA ◄──────┘                │                   │
             (ack)                       TTM ◄───────────────┤
                                                             TTR
```

| Status | Meaning | Who sets it |
|---|---|---|
| triggered | declared, nobody has acknowledged yet | bot / declarer |
| acknowledged | a human owns it | IC (`inc.py ack`) |
| mitigated | user impact stopped (maybe a workaround); still watching | IC, or the bot when all alerts cleared |
| resolved | cause fixed or risk accepted, monitoring done, no further action during the incident | IC |

Measures (Grafana → *sre-shop / Incidents*): **TTA** time to acknowledge (paging health),
**TTM** time to mitigate (what users feel), **TTR** time to resolve. Watch trends monthly, don't
grade individual incidents by them.

---

## Mitigation menu (try in this order)

1. **Recent change?** Roll it back. Argo CD: revert the GitOps commit or `argocd app rollback sre-shop`.
   Infra: `terraform apply` the previous commit. Feature flag: turn it off.
2. **One bad instance?** Remove it: delete the pod, cordon the node, take it out of the target group.
3. **Overload?** Scale out (`kubectl scale`, HPA max), shed load, rate limit.
4. **Dependency down?** Fail over (RDS Multi-AZ), degrade gracefully (stale cache), let the breaker hold.
5. **Data at risk?** Stop writes first, then think. Snapshot before any repair.

Every action goes into the timeline **before** you do it, with what you expect to happen.

---

## Escalation

| When | Who | How |
|---|---|---|
| page not acknowledged in 5 min | secondary on-call | incident-bot `escalate_to`, paging tool |
| not acknowledged in 15 min | engineering manager | `IncidentUnacknowledged` alert (fallback route) |
| SEV1 declared | engineering manager + comms lead | IC pages them |
| need another team | that team's on-call | IC asks; give them the incident link, not a summary from memory |
| security or data loss suspected | security on-call | immediately; restrict the channel |
| incident tooling down | `IncidentBotDown` via the fallback route | declare by hand in Slack; keep a timeline in a doc |

---

## Communication

**Internal update** (channel + stakeholders, every 30 min for SEV1/2, even if nothing changed):

```
[INC-0007][SEV2][Mitigating] Checkout errors
Impact: ~30% of checkouts fail since 14:02 IST. Browsing works.
Current: catalog rollback in progress (started 14:21), expect recovery by 14:30.
Next update: 14:50 IST or sooner. IC: divya  Ops: emre  Comms: ben
```

**Status page** (customers): plain words, no internals, no blame, always a next update time.
`inc.py status-update <id> [--state Identified]` gives the text for the current status.

| State | Template |
|---|---|
| Investigating | We are investigating reports of failed checkouts. Next update within 30 minutes. |
| Identified | We have identified the cause of failed checkouts and are working on a fix. |
| Monitoring | A fix has been applied. We are monitoring the results. |
| Resolved | This incident has been resolved. Checkout is working normally again. |

More templates (executive summary, support macro, customer email): `incident/templates/communication-templates.md`.

---

## Closing the incident

- [ ] Users are fine (SLO dashboard back to normal for 30+ min), alerts cleared
- [ ] Temporary mitigations listed as follow-ups (e.g. "rollback pinned image, re-deploy the fix")
- [ ] Final internal update and status page "Resolved"
- [ ] `inc.py resolve <id> --note "..."`
- [ ] Postmortem owner named, draft created: `inc.py postmortem <id> > incident/postmortems/<date>-INC-<id>.md`
- [ ] Support team told what to say to customers who contacted us

---

## Postmortems

Required for SEV1 and SEV2, within 5 working days. **Blameless**: we ask how the system let a
reasonable person make that choice, never who is at fault. Template:
`incident/templates/postmortem-template.md`. Example: `incident/postmortems/2026-12-09-INC-0001-checkout-failures.md`.

Review meeting (45 min): timeline walk-through, contributing factors, action items. Each action has
an owner, a priority and a ticket; P1 actions are done within 30 days and tracked weekly.

---

## On-call

Weekly rotation, handover Monday 09:00 IST, primary + secondary. Details:
`incident/oncall/oncall-handbook.md`. Schedule file: `apps/incidentbot/app/oncall.yaml`.
