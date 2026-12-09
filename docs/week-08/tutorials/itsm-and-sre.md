# ITSM and SRE: one operating model, not two

## 1. Two traditions

| | ITSM / ITIL | SRE |
|---|---|---|
| Origin | UK government (1980s), ITIL 4 (2019) | Google (2003), books from 2016 |
| Core idea | value through managed services and practices | operations as a software problem |
| Measures | SLAs, ticket KPIs (FCR, MTTR, backlog) | SLOs, error budgets, toil %, incident metrics |
| Change | change enablement, CAB for risky changes | automated checks, progressive delivery, error budget gates |
| Strength | clear processes, customer focus, auditability | automation, engineering fixes, reliability as a feature |
| Risk | process for its own sake, slow change | ignoring the human side of support, customer comms |

Most companies run both: a service desk with ITSM tooling (ServiceNow, Jira Service Management,
Freshservice, Zendesk) and engineering teams with SRE practices. The job of a modern support/SRE
lead is to make them one flow. That is what `support/operating-model.md` does.

## 2. ITIL 4 practices you need to know

ITIL 4 lists 34 practices. The ones that matter for production support:

| Practice | Purpose | In this repo |
|---|---|---|
| Incident management | restore normal service fast | incident bot, playbook (week 7) |
| Problem management | reduce likelihood and impact of incidents by finding causes | postmortems, Pareto, problem triggers in the model |
| Service request management | handle pre-defined user requests | KB, standard requests (access, refunds, reruns) |
| Change enablement | maximise successful changes | GitOps PRs + CI checks + error budget policy |
| Monitoring and event management | observe services, record and respond to events | Prometheus, Alertmanager, auto-remediation |
| Knowledge management | right information, right place, right time | runbooks (linted), KB articles |
| Service level management | set targets and review performance | SLOs (week 5), ticket SLAs (week 8), service reviews |
| Service desk | single point of contact with users | L1 |
| Continual improvement | improve services and practices | rhythm, 90-day plan, automation backlog |

ITIL 4 vocabulary also worth using: **value streams** (end-to-end flow from demand to value),
**guiding principles** (focus on value, start where you are, progress iteratively with feedback,
collaborate and promote visibility, think and work holistically, keep it simple and practical,
optimise and automate). The last one is pure SRE.

## 3. Incident vs problem vs known error

- **Incident**: "checkout fails for 30% of users right now." Goal: restore.
- **Problem**: "checkout fails whenever catalog is slow" (the cause of several incidents). Goal: remove the cause.
- **Known error**: a problem with a documented cause and workaround ("restart catalog; fix in v2.4"). L1/L2 use it until the fix ships.

SRE postmortem action items are problem management. The operating model adds triggers from ticket
data (Pareto, reopen rate), so problems are found before they become incidents.

## 4. Change: CAB vs GitOps

Classic change advisory boards review changes in a weekly meeting. The DORA research (Accelerate,
State of DevOps reports) found that external approval boards don't reduce change failure rate but do
slow delivery. The SRE answer is to make changes small, automatically checked and easy to roll back:

- Every change is a PR (record + review)
- CI checks are the policy: tests, lint, kubeconform, promtool, runbook lint, SLO generator check
- Progressive delivery (canary, week 2) and fast rollback (Argo CD)
- Error budget policy decides how much risk is acceptable now
- Emergency changes allowed during incidents, recorded afterwards

DORA's four key metrics to report: deployment frequency, lead time for changes, change failure
rate, time to restore service (newer reports add reliability).

## 5. Where SRE sits in the tiers

Common models:

1. **SRE as L2.5/L3 for the platform**, app teams L3 for their code, a service desk L1. (Used here.)
2. **Embedded SRE**: SREs inside product teams; support escalates to the product team's on-call.
3. **SRE as consultancy**: SRE builds tools and standards (SLOs, observability, automation); teams run their own services.
4. **Google model**: SRE takes the pager for mature services that meet standards; hands it back if toil or incidents exceed limits.

Whatever the model: written boundaries (who owns what), escalation paths, and the toil cap.

## 6. What changes when support adopts SRE practices

| Before | After |
|---|---|
| "Ticket closed" = success | "User can do what they wanted" = success (SLOs) |
| Repeat tickets are normal workload | Repeat tickets are problems to remove |
| Runbooks in a wiki, often stale | Runbooks in Git, linted, linked from alerts, reviewed |
| Manual fixes at 3 am | Safe automation with guardrails, humans for judgement |
| Escalation = throw over the wall | Escalation = structured hand-off with evidence (trace id, query, hypothesis) |
| Monthly SLA report | Weekly ops review of KPIs, SLOs, automation backlog |
