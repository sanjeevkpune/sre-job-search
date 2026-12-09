# Incident response: roles, severity, lifecycle

## 1. What counts as an incident

An **incident** is an unplanned event that hurts (or is about to hurt) users or the business and
needs a coordinated response now. Not every alert is an incident and not every incident starts as an
alert: about a third of real incidents are reported by customers, support or colleagues.

ITIL vocabulary you will meet in support-heavy companies:

| Term | Meaning | Here |
|---|---|---|
| Incident | service interruption or degradation; goal: restore service fast | INC-xxxx in the bot |
| Problem | the underlying cause of one or more incidents; goal: remove it | postmortem action items |
| Change | a planned modification (deploy, config, infra) | GitOps commits, Terraform |
| Major incident | highest severity, special process | SEV1 |
| Known error | problem with a documented workaround | runbook "Mitigate" section |

With 15 years in production support you know this world; SRE adds: SLO-based detection, blameless
postmortems, error budgets, and engineering the toil away.

## 2. Severity levels

Severity measures **impact**, not cause or effort. Define it by what users experience so anyone can
apply it in seconds. The matrix in the playbook uses four levels; many companies use SEV0–SEV4 or
P1–P5. What matters:

- Clear examples per level (people pattern-match, they don't read definitions at 3 am)
- Each level implies a response: who, how fast, status page, postmortem
- **When unsure, go higher.** Downgrading is free; a slow SEV1 response is not
- Severity can change during the incident; record each change in the timeline

Priority vs severity: severity = impact; priority = order of work. A SEV3 affecting your biggest
customer during their launch may get top priority.

## 3. The Incident Command System (ICS)

Borrowed from firefighting (1970s California wildfires): one incident commander, clear roles, span
of control of 3–7 people, explicit handovers. Used by Google (IMAG), PagerDuty, most large companies.

| Role | Focus |
|---|---|
| Incident commander | coordination, decisions, priorities, escalation, the big picture |
| Operations / tech lead | hands-on investigation and changes |
| Communications lead | status page, stakeholders, support, executives |
| Scribe | timeline |
| Subject matter experts | called in by the IC |

Why the IC shouldn't debug: debugging is absorbing. An IC deep in logs stops noticing that the
status page is 40 minutes old, that two people are making conflicting changes, or that it's time to
escalate. In a small incident one person can do both; in a SEV1, split.

Good IC habits: state the current understanding out loud every 15–30 minutes ("We believe X because
Y; we're doing Z; next decision at 14:40"), assign every task to a named person with a time ("Emre,
roll back catalog, report in 10 minutes"), and keep a parking lot for ideas that aren't for now.

## 4. Lifecycle

| Phase | Goal | Output |
|---|---|---|
| Detect | know something is wrong | alert, report |
| Triage | how bad, who's affected, is it an incident | severity |
| Declare | start the process, name the IC, open the channel | INC-id, channel, first update |
| Mitigate | stop user pain, even if the cause is unknown | rollback, failover, flag off |
| Resolve | fix the cause or accept the risk; monitor | resolved status, final update |
| Learn | understand, improve | postmortem, action items |

**Mitigate first.** "We rolled back the 13:55 release and errors stopped" is a fine mitigation even if
you don't yet know which line of code was wrong. The question "what changed?" solves a large share of
incidents: deploys, config pushes, certificate expiry, traffic changes, dependency releases.

## 5. Metrics

| Metric | From → to | Tells you about |
|---|---|---|
| MTTD (detect) | impact start → detection | monitoring quality |
| MTTA (acknowledge) | page → human acknowledges | paging, on-call health |
| MTTM (mitigate) | impact start → user pain stops | response quality (what users feel) |
| MTTR (resolve/restore/repair) | impact start → resolved | everything; ambiguous name, define it |
| MTBF | between failures | reliability (rarely useful for software) |

Caveats: incident durations are highly skewed (a few long ones dominate means); small samples; easy
to game (declare later, resolve earlier). Use medians and trends, review them monthly, and never
rank people by them. The incident bot computes TTA from declaration and TTM/TTR from the first
alert's `startsAt`, which is closer to when users started suffering.

## 6. Communication

Three audiences, three messages:

- **Responders** (incident channel): technical detail, hypotheses, actions with owners.
- **Internal stakeholders** (support, product, management): impact, what's being done, next update time.
- **Customers** (status page): what they experience, that we're on it, next update time. No internals, no blame, no promises you can't keep.

Update on a schedule even when nothing changed ("still investigating, next update 15:30"):
silence makes stakeholders interrupt responders.

## 7. Ending well

Close only when users are fine for a while, mitigations are tracked, comms are final, and a
postmortem owner is named. Many teams also do a quick "hot wash" (10 minutes, same day) to capture
what people remember before the details fade.

## 8. Tools in the market

| Category | Examples |
|---|---|
| Paging and on-call | PagerDuty, Opsgenie (Atlassian; being folded into Jira Service Management/Compass), Grafana OnCall/IRM, Splunk On-Call, AWS Incident Manager |
| Incident coordination | incident.io, FireHydrant, Rootly, Jira Service Management, ServiceNow |
| Status pages | Atlassian Statuspage, Instatus, Better Stack, incident.io status pages |

The incident bot in this repo is a teaching version of what these tools do: you will configure, not
build, these in a job; but knowing the moving parts makes you good at configuring them.
