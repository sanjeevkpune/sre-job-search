# Week 8: Production support operating model

> **Goal for Saturday:** a Production Support Operating Model document backed by data: tiers,
> work flows, SLAs, KPIs, RACI, automation and a 90-day improvement plan. This is the week where
> your 15 years of production support become your strongest SRE interview asset.

| | |
|---|---|
| **Branch** | `week-08` (built on `week-07`) |
| **New** | `support/` (operating model, SLA clock, ticket generator + analytics, KB articles, generated report), runbook automation in the incident bot (`remediation.py`, `remediation.yaml`, approval flow, audit, RBAC), `scripts/lint_runbooks.py`, alerts `ShopFaultInjectionLeftOn` (auto-remediated) and `ShopMemoryNearLimit` (restart needs approval), 3 runbooks, CI jobs `prometheus` (promtool + runbook lint) and `support` |
| **Changed** | `fault_injection_active` gauge in every service; Alertmanager `remediation` route (`continue: true`); `inc.py remediations / approve` |
| **Deliverable** | [support/operating-model.md](../../support/operating-model.md) |
| **Runs free locally** | everything |

## The idea in one picture

```
 demand ──► L0 self-service + automation ──► L1 service desk ──► L2 app support / SRE ──► L3 engineering
             (remediation rules,              (KB, triage,        (runbooks, prod access,   (code fix,
              auto-retry, status page)         user comms)         incident command)         problem owner)
                   ▲                                │ every ticket is data
                   │                                ▼
         automation backlog ◄── Pareto + toil ◄── ticket analytics ──► SLA attainment, FCR, escalation, reopen
         shift-left (KB to L1) ◄────────────────────┘
```

---

## Monday: ITSM meets SRE

**Study:** [tutorials/itsm-and-sre.md](tutorials/itsm-and-sre.md).

1. Read the operating model sections 1–4. Map each ITIL practice to what this repo already has (incident bot, GitOps changes, runbooks, postmortems).
2. Write down how your last company ran L1/L2/L3. Where did tickets bounce between tiers? Why?

## Tuesday: SLAs, priority, the SLA clock

**Study:** [tutorials/support-metrics-and-slas.md](tutorials/support-metrics-and-slas.md).

1. `make sla OPENED="2026-12-11 17:30" PRIORITY=P3`. Then a P1 at the same time. Then a P3 on 24 Dec 17:00 (holiday next day).
2. Read `support/sla.py` and `support/tests/test_sla.py`: how is "on hold" handled?
3. SLA vs SLO vs OLA: write one sentence each with an example from the shop.

## Wednesday: ticket analytics

1. `make tickets ticket-report`, open `support/reports/ticket-analysis.md`.
2. Answer from the report: which 3 categories make half the volume? Which category costs most hours?
   Which priority misses its SLA most? How many tickets could L1 have solved?
3. Change the generator (e.g. make `stock-mismatch` twice as common) and see how the automation
   and shift-left sections change. Then run it on an export from a real tool if you have one.

## Thursday: runbook automation and knowledge

**Study:** [tutorials/runbook-automation.md](tutorials/runbook-automation.md), [tutorials/toil-and-shift-left.md](tutorials/toil-and-shift-left.md).

1. Read `apps/incidentbot/app/remediation.py` and `remediation.yaml`. List the guardrails.
2. `cd apps/incidentbot && pytest -q tests/test_remediation.py`.
3. Live: `make obs-up`, inject a fault (`make fault SVC_PORT=8001 BODY='{"error_rate":0.1}'`) and
   leave it. After 30 minutes `ShopFaultInjectionLeftOn` fires and the bot clears it:
   `python3 scripts/inc.py remediations`. (Impatient? Temporarily change `for: 30m` to `for: 1m` locally.)
4. `make runbook-lint`. Break a runbook link on purpose and watch it fail.

## Friday: interview practice

[interview-questions.md](interview-questions.md), [troubleshooting.md](troubleshooting.md).
Prepare your "support to SRE" story: one example of toil you automated, with hours saved.

## Saturday: deliverable

Adapt `support/operating-model.md` to a real or target company: their services, their hours,
their tools. Keep the data-driven parts: every target in section 6 needs a "now" number and a lever.

## Done when

- [ ] `make runbook-lint`, `make test`, `pytest support/tests` pass; CI green
- [ ] You can explain the tier model, escalation criteria and hand-off content
- [ ] You can compute an SLA due date with business hours and on-hold in your head
- [ ] You know your top-5 toil candidates and how you'd automate each safely
- [ ] Operating model adapted and reviewed

## Files changed this week

```
support/                                    operating model, sla.py, tickets/, reports/, kb/, tests/
apps/incidentbot/app/remediation.py, remediation.yaml, main.py (webhook, approve, audit)
apps/shopcommon/shopcommon/faults.py        fault_injection_active gauge
deploy/helm/sre-shop/templates/incidentbot.yaml   ServiceAccount, Role, RoleBinding (remediation)
deploy/helm/sre-shop/files/prometheus/shop-alerts.yml   ShopFaultInjectionLeftOn, ShopMemoryNearLimit
observability/alertmanager/alertmanager.yml remediation route
runbooks/ (3 new), scripts/lint_runbooks.py, scripts/inc.py
```

## Command reference

Every command used this week (Make targets, scripts, guides, tutorials, READMEs and CI), with what it does: [commands.md](commands.md).
