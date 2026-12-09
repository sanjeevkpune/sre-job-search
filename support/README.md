# support/

Production support operating model (week 8).

| Path | What |
|---|---|
| [operating-model.md](operating-model.md) | **The operating model**: tiers, work types, priority and SLAs, KPIs, automation, RACI, rhythm, 90-day plan |
| [sla.py](sla.py) | SLA clock: business hours IST, holidays, on-hold pauses (`make sla`) |
| [tickets/generate_tickets.py](tickets/generate_tickets.py) | Synthetic 6-month ticket history (deterministic) (`make tickets`) |
| [tickets/analyze_tickets.py](tickets/analyze_tickets.py) | KPIs, SLA attainment, Pareto, automation and shift-left candidates (`make ticket-report`) |
| [reports/ticket-analysis.md](reports/ticket-analysis.md) | The generated analysis the operating model's numbers come from |
| [kb/](kb/) | L1 knowledge base articles |
| `../apps/incidentbot/app/remediation.py` | Runbook automation with guardrails (`remediation.yaml`) |
| `../scripts/lint_runbooks.py` | Runbook linter (CI) |

Use your own data: export tickets from your tool (ServiceNow, Jira Service Management, Zendesk,
Freshservice) into the same columns and run `analyze_tickets.py` on it.
