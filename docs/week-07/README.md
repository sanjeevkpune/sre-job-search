# Week 7: Incident management

> **Goal for Saturday:** an incident response playbook you could hand to a new on-call engineer,
> plus the tooling to run it: alerts become incidents automatically, with a commander, a
> timeline, status-page text and a postmortem draft.

| | |
|---|---|
| **Branch** | `week-07` (built on `week-06`) |
| **New** | `apps/incidentbot/` (Alertmanager webhook → incidents, severity policy, on-call rotation + escalation, timeline, status update text, postmortem draft, metrics), `scripts/inc.py` (CLI), `scripts/incident-drill.sh`, `incident/` (playbook, templates, example postmortem, on-call handbook), alerts `IncidentBotDown` + `IncidentUnacknowledged` (fallback route), Incidents dashboard, chart `templates/incidentbot.yaml`, CI job `alertmanager` (amtool routing tests) |
| **Changed** | Alertmanager: pages → incident-bot, `notify=fallback` route around it; kube-prometheus-stack routes pages to the bot; CI builds/tests a 4th image; ECR repo `sre-shop/incidentbot` |
| **Deliverable** | [incident/playbook/incident-response-playbook.md](../../incident/playbook/incident-response-playbook.md) |
| **Runs free locally** | everything (`make obs-up`, `make incident-drill`) |

## The idea in one picture

```
 Prometheus ──alert──► Alertmanager ──group, dedup, route──► incident-bot ──► chat (#inc-7)
   (SLO burn,            │ notify=fallback                     │ SEV from labels
    service down)        └──────► fallback (email/SMS)          │ IC = on-call primary
                                                                │ timeline (alerts, notes, status)
 humans: inc.py ack / note / commander / mitigate / resolve ◄───┘ escalate_to after 5 / 15 min
                                                                  status-update text, postmortem draft
 detect ─► triage ─► declare ─► mitigate ─► resolve ─► learn (postmortem, actions)
           TTA ───────────┘         TTM          TTR
```

---

## Monday: how incident response works

**Study:** [tutorials/incident-response.md](tutorials/incident-response.md) (roles, severity, lifecycle, ICS).

1. Read the playbook's first page twice. Could you follow it half-asleep?
2. Pick three past incidents from your own career. Assign each a SEV with the matrix. Where do you disagree with the matrix? (Good interview material.)
3. Write in your notes: the difference between mitigation and resolution, with an example from your support experience.

## Tuesday: from alert to incident

**Study:** [tutorials/alerting-to-incidents.md](tutorials/alerting-to-incidents.md).

1. Read `apps/incidentbot/app/main.py` `alertmanager()`: deduplication by `groupKey`, correlation by service, severity raise.
2. `cd apps/incidentbot && pytest -q`. Read `test_related_alert_joins_open_incident_and_raises_severity`.
3. `make am-test` (or read the CI job `alertmanager`): why does `IncidentBotDown` go to `fallback`?
4. `make obs-up`, open http://localhost:8090/docs. Post a fake page:
   `curl -XPOST localhost:8090/webhook/alertmanager -H 'content-type: application/json' -d @apps/incidentbot/tests/sample-alert.json`
   Then `python3 scripts/inc.py list` and `show 1`.

## Wednesday: run a drill

1. `make obs-up` and `make load RPS=5 DURATION=3600` in another terminal.
2. `make incident-drill`. Wait for the page (5–10 min). Then be the IC: ack, notes, status update,
   find the cause in Grafana (catalog errors on `/products`), mitigate, resolve.
3. Look at the *sre-shop / Incidents* dashboard: TTA and TTM for your drill.
4. Try escalation: declare an incident and don't ack it. `inc.py show <id>` after 5 and 15 minutes.

## Thursday: postmortems and on-call

**Study:** [tutorials/postmortems.md](tutorials/postmortems.md), [tutorials/on-call.md](tutorials/on-call.md).

1. `./scripts/incident-drill.sh finish` writes a draft. Complete it using the template: impact
   with numbers, contributing factors (not "root cause: human error"), action items with types.
2. Compare with the example: [incident/postmortems/2026-12-09-INC-0001-checkout-failures.md](../../incident/postmortems/2026-12-09-INC-0001-checkout-failures.md).
3. Edit `apps/incidentbot/app/oncall.yaml`: add yourself, add an override, `make oncall`.

## Friday: interview practice

[interview-questions.md](interview-questions.md) out loud. Then [troubleshooting.md](troubleshooting.md).
Prepare one **real** incident story from your career in STAR form (situation, task, action, result),
with your role, the numbers, and what changed afterwards. It will be asked.

## Saturday: deliverable

Adapt the playbook to a company you want to work for (their products, their likely SEV1s), or to
your current team. Keep page 1 to one screen. Add your drill's postmortem.

## Done when

- [ ] `make test`, `make rules-test`, `make am-test` pass; CI green
- [ ] You ran the drill end to end and have a completed postmortem
- [ ] You can explain IC vs ops lead vs comms lead and why the IC shouldn't debug in a SEV1
- [ ] You can explain dedup vs grouping vs correlation vs inhibition
- [ ] One incident story from your own experience, rehearsed

## Files changed this week

```
apps/incidentbot/                    the bot (FastAPI + SQLAlchemy), policy.py, oncall.yaml, tests
scripts/inc.py, scripts/incident-drill.sh
incident/                            playbook, templates, postmortems, on-call handbook
observability/alertmanager/alertmanager.yml       pages -> bot, fallback route
observability/k8s/kube-prometheus-stack-values.yaml   pages -> bot in the cluster
deploy/helm/sre-shop/templates/incidentbot.yaml, values (incidentBot.enabled)
deploy/helm/sre-shop/files/prometheus/shop-alerts.yml IncidentBotDown, IncidentUnacknowledged
observability/grafana/build_dashboards.py         Incidents dashboard
runbooks/IncidentBotDown.md
```

## Command reference

Every command used this week (Make targets, scripts, guides, tutorials, READMEs and CI), with what it does: [commands.md](commands.md).
