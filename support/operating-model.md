# Production Support Operating Model: sre-shop

**Week 8 deliverable.** How production support is organised for the shop: who does what, how
work flows, what we promise, how we measure it, and how we keep reducing the work. It joins
classic ITSM (ITIL 4 practices) with SRE (SLOs, error budgets, toil limits, automation).

| | |
|---|---|
| **Version** | 1.0 (2026-12) |
| **Owner** | Head of Production Support / SRE lead |
| **Review** | quarterly, and when a KPI is off target for two months |
| **Evidence** | [ticket analysis](reports/ticket-analysis.md) (6 months, 2,400 tickets), SLO dashboards, incident records |

---

## 1. Principles

1. **Users first, measured by SLOs.** Support success = users can browse and buy. Ticket SLAs serve that, they don't replace it.
2. **Every ticket is data.** Repeating tickets are bugs in the product or the process. We fix the cause, not only the ticket.
3. **Shift left.** Each issue should be solved at the lowest level that can solve it: self-service and automation before L1, L1 before L2, L2 before engineering.
4. **Toil is capped.** No more than 50% of an engineer's time on manual, repetitive work. The rest goes to removing it.
5. **Blameless and written down.** Incidents end in postmortems; knowledge ends in runbooks that are linted like code.
6. **Automation with guardrails.** Safe, reversible actions run automatically; risky ones need a human approval; everything is audited.

---

## 2. Scope and service catalogue

| Service | What users do | Owner (L3) | Support hours | SLOs | Runbooks |
|---|---|---|---|---|---|
| frontend (web + API gateway) | browse, check out | shop-engineering | 24x7 | shop-availability 99.5%, shop-latency 99% < 300 ms | ShopServiceDown, SLOBurnRate |
| catalog | product list, stock | shop-engineering | 24x7 | (via shop SLOs) | ShopDependencyFailing, ShopCircuitBreakerOpen |
| orders + PostgreSQL | place orders, refunds | shop-engineering | 24x7 | checkout-availability 99.9% | ShopNoOrdersDespiteTraffic, ShopMemoryNearLimit |
| platform (EKS, CI/CD, observability) | n/a (internal) | SRE | 24x7 for outages, business hours otherwise | Prometheus/Alertmanager up | IncidentBotDown |
| batch jobs (reports, exports) | monthly exports | app-support | business hours | job success ≥ 99% | report-export runbook |

Out of scope: corporate IT, laptops, email (corporate service desk).

---

## 3. Support tiers

```
            ┌───────────────────────────────────────────────────────────────┐
  L0        │ Self-service + automation: status page, FAQ, password reset,  │  goal: 30% of demand
            │ order tracking, auto-remediation, auto-retry of batch jobs    │  never reaches a human
            └───────────────┬───────────────────────────────────────────────┘
  L1  service-desk          │ triage, known fixes from KB, comms with users     goal: FCR ≥ 60%
            ┌───────────────▼───────────────────────────────────────────────┐
  L2  app-support / SRE     │ runbooks with production access, diagnosis with │  goal: ≤ 15% go to L3
            │ dashboards, logs, traces; data fixes; incident commander pool │
            └───────────────┬───────────────────────────────────────────────┘
  L3  shop-engineering      │ code fixes, releases, design changes; problem owners
            └───────────────────────────────────────────────────────────────┘
```

| Tier | Owns | Hand to next tier when | Must include in the hand-off |
|---|---|---|---|
| L0 | automated answers and fixes | automation fails or isn't sure | what was tried (audit log, `inc.py remediations`) |
| L1 | first response, triage, priority, KB fixes, user comms until closed | no KB fix, needs prod access, or SLA at 50% for P3 | symptom, user, time, priority reason, KB articles tried, screenshots/IDs |
| L2 | diagnosis, runbook actions, data fixes, incident command for SEV2+ | needs a code/config change, or unknown failure mode | evidence (trace id, logs query, dashboard), hypothesis, workaround status |
| L3 | fix and release, root cause, problem records | n/a | fix version, KB update for L1/L2 |

**Escalation is a hand-off, not a hand-over.** L1 keeps the user relationship until the ticket is
closed; the user never has to repeat the story.

**Functional vs hierarchical escalation:** functional = to a team with more skill (L1 → L2);
hierarchical = to management when SLA, customer or business risk needs a decision.

---

## 4. Work types and how they flow

| Work type (ITIL 4 practice) | Entry | Handled by | Record | Week |
|---|---|---|---|---|
| **Incident** (service degraded) | alert, user report, support | on-call IC + responders | incident-bot INC-xxxx, `#inc-*` channel | 7 |
| **Service request** (standard, pre-approved: access, refund, rerun export) | portal form | L1/L0 workflow | ticket | 8 |
| **Problem** (cause of one or more incidents/tickets) | postmortem, Pareto, trend | problem owner (L3/SRE) | problem record + actions | 7–8 |
| **Change** (anything that modifies production) | pull request | author + reviewer, automated checks | Git history, Argo CD | 2 |
| **Knowledge** | every resolved non-trivial ticket | resolver | runbook / KB (linted) | 3, 8 |
| **Event** (monitoring signal, not yet an incident) | Prometheus | Alertmanager routing, auto-remediation | alert history, `/remediations` | 3, 8 |

### Change management, the GitOps way
No CAB meeting for routine changes. A change is "approved" when its pull request passes CI
(tests, lint, kubeconform, promtool, runbook lint, SLO generator check) and a reviewer approves it.
Argo CD deploys exactly what is in Git and the commit is the change record. Rules:
- **Standard changes** (image tag bump, scale, alert threshold): PR + 1 review.
- **Normal changes** (new service, DB migration, infra): PR + 2 reviews incl. owner, rollback plan in the PR.
- **Emergency changes** during an incident: allowed by the IC, PR afterwards within 24 h.
- **Error budget policy** (week 5) gates risk: budget < 25% → only reliability changes and fixes.
- Change freeze periods (sale events) are announced in the calendar; emergency changes only.

### Problem management
Triggered by: every SEV1/SEV2 postmortem; any category in the top-5 Pareto two months running;
any ticket category with reopen rate > 8%. A problem has an owner, a known-error entry with the
workaround for L1/L2, and actions ranked by **tickets avoided per month × handling time**.

---

## 5. Priority and SLAs

Priority = impact × urgency:

| | **Urgency high** (blocks work now, no workaround) | **Medium** (degraded, workaround) | **Low** (question, cosmetic) |
|---|---|---|---|
| **Impact high** (many users / revenue / checkout) | P1 | P2 | P3 |
| **Medium** (one feature, a group of users) | P2 | P3 | P4 |
| **Low** (one user) | P3 | P4 | P4 |

P1 and P2 are also incidents (SEV1/SEV2 in the incident playbook).

| Priority | Clock | First response | Resolution | Updates to the user |
|---|---|---|---|---|
| P1 | 24x7 | 15 min | 4 h | every 30 min |
| P2 | 24x7 | 30 min | 8 h | every 2 h |
| P3 | business hours (Mon–Fri 09–18 IST, holidays excluded) | 4 business hours | 3 business days | daily |
| P4 | business hours | 1 business day | 10 business days | on change |

- The clock is implemented in [`sla.py`](sla.py) (`make sla OPENED="2026-12-11 17:30" PRIORITY=P3`).
- **On hold** (waiting for the customer) stops the clock; only L1 sets it, with a reason, and the
  ticket auto-closes after 5 business days without a reply (with two reminders).
- Breach prediction: at 50% of the SLA a ticket is highlighted to its team lead; at 80% it is
  escalated hierarchically.
- OLAs (internal targets between tiers): L2 picks up an escalated P3 within 2 business hours;
  L3 responds to an L2 escalation within 1 business day (P1/P2: immediately via on-call).

---

## 6. Current performance and targets

From the [6-month ticket analysis](reports/ticket-analysis.md):

| KPI | Now | Target in 6 months | Lever |
|---|---:|---:|---|
| Tickets / month | 400 | 300 (−25%) | L0 automation, problem fixes for checkout-failed, stock-mismatch |
| First-contact resolution | 45.9% | ≥ 60% | shift-left: 779 L2/L3 tickets had a KB article |
| Escalation rate | 45.6% | ≤ 35% | runbooks + L1 access for top categories |
| Reopen rate | 4.9% | ≤ 4% | resolution checklist, KB quality |
| P2 response SLA met | 73.5% | ≥ 95% | paging for P2 tickets, not email |
| P3 response SLA met | 69.2% | ≥ 90% | queue ownership per shift, breach prediction at 50% |
| Handling effort | 157 h/month | ≤ 110 h/month | automation backlog below (34 h/month) |

Plus the user-facing measures that matter more: SLO attainment and error budget per service
(Grafana *SLOs*), incident count and time to mitigate (Grafana *Incidents*).

---

## 7. Automation and knowledge

### Automation backlog (ranked by hours saved per month)

| # | Item | Removes | Saves | Status |
|---|---|---|---|---|
| 1 | Auto-retry failed report exports (backoff, alert after 3rd failure) | report-export-failed tickets | ~10 h/month | planned |
| 2 | Self-service password reset | password-reset tickets | ~7 h/month + faster for users | planned |
| 3 | cert-manager / ACM renewal + alert only on failed renewal | certificate-expiring | ~6 h/month | planned |
| 4 | Log rotation + auto-clean remediation rule | disk-full-batch-host | ~5 h/month | planned |
| 5 | Access via SSO groups + approval workflow | access-request | ~5 h/month | planned |
| 6 | Clear forgotten fault injection | drill clean-up | toil + incident risk | **done** (`clear-forgotten-fault`) |
| 7 | Rolling restart on memory near limit (approval) | 3 am OOM pages | page reduction | **done** (`restart-on-memory-leak`) |

### Auto-remediation guardrails (non-negotiable)
Opt-in on both sides (alert label + rule), kill switch, dry-run mode, rate limit and cooldown per
target, host allowlist, least-privilege RBAC (only `patch` on three Deployments in one namespace),
approval for anything not trivially safe, and every decision audited in the incident timeline and
`/remediations`. Automation that can't be stopped is a new failure mode, not a fix.

### Knowledge management
- One runbook per alert, from `runbooks/_template.md`. CI (`scripts/lint_runbooks.py`) fails when an
  alert has no runbook, a link is broken, required sections are missing, or a runbook is orphaned.
- KB articles for L1 live next to the runbooks (`support/kb/`), written for someone without production access.
- "Solve and capture": a ticket resolved without a KB article gets one before closing, if it can recur.
- Every runbook has a **Last reviewed** date; reviewed at least every 6 months or after it failed during an incident.

---

## 8. Coverage and staffing

| Coverage | Who |
|---|---|
| Business hours (IST) | L1 service desk (3 per shift), L2 app-support (2), L3 on request |
| 24x7 incidents | SRE on-call rota (primary + secondary, weekly, ≥ 5 people) |
| Out-of-hours P3/P4 | queue; handled next business day (business-hours SLA) |

Sizing rule of thumb: L1 ≈ tickets/month × average handling time ÷ (productive hours per person
≈ 110 h/month at 70% utilisation). Today: 157 h/month handling ÷ 110 ≈ 1.5 FTE of pure handling,
plus triage, comms and shift coverage → 3 per shift. Re-size quarterly from the analysis.

---

## 9. RACI

| Activity | Service desk (L1) | App support (L2) | SRE | Shop engineering (L3) | Product owner |
|---|---|---|---|---|---|
| Ticket triage and priority | **R/A** | C | | | |
| User communication | **R/A** | C | | | I |
| Runbook execution | R (L1 runbooks) | **R/A** | C | | |
| Incident command (SEV1/2) | I | R | **A** | C | I |
| Status page | | | **R/A** (comms lead) | | C |
| Code fix and release | | C | C | **R/A** | I |
| Postmortem | C | R | **A** | R | I |
| Problem management | C | R | C | **R** | **A** |
| SLOs and error budget policy | I | C | **R** | C | **A** |
| Alert and runbook quality | C | R | **A** | R | |
| Automation backlog | C | R | **A** | R | C |
| Operating model review | C | C | R | C | **A** (with Head of Support) |

R = responsible, A = accountable, C = consulted, I = informed.

---

## 10. Rhythm

| When | Meeting | Inputs | Output |
|---|---|---|---|
| Daily 10:00, 15 min | Ops stand-up | open P1/P2, breaches at risk, overnight pages | owners for today |
| Weekly, 30 min | Alert and on-call review | pages last week (Incidents dashboard) | delete / tune / fix alerts |
| Weekly, 45 min | Ops review | KPIs, SLO budgets, automation backlog, open postmortem actions | priorities |
| Monthly, 60 min | Service review with product | ticket analysis, SLOs, incidents, problems | investment decisions |
| Quarterly | Operating model review | this document + KPI trends | changes to this model |

---

## 11. Onboarding and skills

| Skill | L1 | L2 | SRE |
|---|---|---|---|
| Ticket tool, priority matrix, comms templates | ✔ | ✔ | ✔ |
| Grafana dashboards, SLOs, reading an alert | ✔ | ✔ | ✔ |
| Logs (Loki) and traces (Tempo), trace id from a user report | basic | ✔ | ✔ |
| kubectl read-only, runbook actions | | ✔ | ✔ |
| Incident commander | | ✔ (after shadowing 2) | ✔ |
| Terraform, Helm, Argo CD, writing alerts and automation | | | ✔ |

New L2 engineers: week 1 shadowing, week 2 runbook drills (`make incident-drill`, `make chaos`),
week 3 reverse-shadowing on-call, then join the rota.

---

## 12. 90-day plan

| Days | Focus | Done when |
|---|---|---|
| 0–30 | Baseline and quick wins | KPIs on a dashboard; P2 tickets page instead of email; top-3 runbooks for L1 |
| 31–60 | Shift-left and automation | L1 access + runbooks for refund and export; automation items 1–2 live; FCR ≥ 52% |
| 61–90 | Problem management | checkout-failed and stock-mismatch problems fixed at the source; tickets/month ≤ 340; review this model |
