# incident/

Incident management for the sre-shop (week 7).

| Path | What |
|---|---|
| [playbook/incident-response-playbook.md](playbook/incident-response-playbook.md) | **The playbook**: first five minutes, severity matrix, roles, lifecycle, escalation, comms, closing, postmortems |
| [templates/postmortem-template.md](templates/postmortem-template.md) | Blameless postmortem template |
| [templates/communication-templates.md](templates/communication-templates.md) | Internal update, status page, exec summary, support macro, customer email, IC handover |
| [postmortems/](postmortems/) | Postmortems. Example: [2026-12-09-INC-0001-checkout-failures.md](postmortems/2026-12-09-INC-0001-checkout-failures.md) |
| [oncall/oncall-handbook.md](oncall/oncall-handbook.md) | Rotation, before/during shift, handover note, health, alert review |
| `../apps/incidentbot/` | incident-bot: Alertmanager webhook → incidents, on-call, timeline, status text, postmortem draft |
| `../scripts/inc.py` | CLI for the bot |
| `../scripts/incident-drill.sh` | End-to-end drill: fault → alert → incident → mitigate → postmortem draft |

```
make obs-up                 # shop + observability + incident-bot (http://localhost:8090/docs)
make incident-drill         # ~10 minutes, follow the prompts
python3 scripts/inc.py list
```
