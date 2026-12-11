# Week 8 command reference: production support operating model

Every command used this week, from the guide, the tutorials, the troubleshooting scenarios, the
`Makefile`, `scripts/lint_runbooks.py`, `scripts/inc.py`, `support/README.md` and the CI workflow.
Earlier weeks: [1](../week-01/commands.md) · [2](../week-02/commands.md) · [3](../week-03/commands.md) ·
[4](../week-04/commands.md) · [5](../week-05/commands.md) · [6](../week-06/commands.md) · [7](../week-07/commands.md).

---

## 1. Make targets (Makefile)

| Target | What it does | Runs |
|---|---|---|
| `make runbook-lint` | Checks that every alert links to a runbook that exists and has the required sections. | `python3 scripts/lint_runbooks.py` |
| `make sla OPENED="2026-12-11 17:30" PRIORITY=P3` | Business-hours SLA clock: when the response and resolution are due for a ticket opened then, skipping nights, weekends and holidays. | `python3 support/sla.py "<OPENED>" <PRIORITY>` |
| `make tickets` | Generates a synthetic 6-month ticket dataset to analyse. | `python3 support/tickets/generate_tickets.py` → `support/data/tickets.csv` |
| `make ticket-report` | Support KPIs, SLA attainment, Pareto of categories and automation candidates. | `python3 support/tickets/analyze_tickets.py support/data/tickets.csv --out support/reports/ticket-analysis.md` |

Run both data targets together: `make tickets ticket-report`.

---

## 2. Runbook automation (auto-remediation)

| Command | What it does |
|---|---|
| `make obs-up` then `make fault SVC_PORT=8001 BODY='{"error_rate":0.1}'` | Leaves a fault switched on, so the `ShopFaultInjectionLeftOn` alert fires and the bot's automation clears it. |
| `python3 scripts/inc.py remediations` | What the automation did, blocked or proposes (each with result: done, blocked, failed, cooldown, needs approval). |
| `python3 scripts/inc.py approve <id> --by you` | Runs a remediation that needs a human's approval (for example a rolling restart). |
| `cd apps/incidentbot && pytest -q tests/test_remediation.py` | Tests the guard rails: allowlist, rate limit, cooldown, approval. |
| `amtool config routes test remediation=clear-forgotten-fault severity=ticket` | Checks an alert with a `remediation` label is copied to the automation receiver and still routed normally (`continue: true`). |
| `kubectl auth can-i patch deployment/orders -n shop --as system:serviceaccount:shop:incidentbot` | Asks Kubernetes whether the bot's service account may patch (restart) orders. Answers yes or no, without doing it. Use it to check RBAC is as narrow as intended. |
| `kubectl rollout restart deploy/<d> -n shop` | What an approved restart remediation does on Kubernetes. |

---

## 3. Tests and checks

| Command | What it does |
|---|---|
| `pytest support/tests` | Tests the SLA clock and the ticket generator and analysis. |
| `make test` | All service tests, including the incident bot's remediation engine. |
| `python3 scripts/lint_runbooks.py` | The runbook linter on its own. It reads alert rules from `deploy/helm/sre-shop/files/prometheus/*.yml`. |

---

## 4. CI (`validate.yml`)

| Command | Job | What it does |
|---|---|---|
| `pt() { docker run --rm -v "$PWD:/w:ro" -w /w --entrypoint promtool prom/prometheus:v3.16.0 "$@"; }` then `pt check rules deploy/helm/sre-shop/files/prometheus/*.yml` | `rules` | Runs promtool from the official image to validate all alert rules. |
| `pip install pyyaml` then `python3 scripts/lint_runbooks.py` | `rules` | Fails the build if an alert has no valid runbook. |
| `pip install pytest` then `pytest -q support/tests` | `support` | Support tooling tests. |
| `python3 support/tickets/generate_tickets.py` and `python3 support/tickets/analyze_tickets.py support/data/tickets.csv > /dev/null` | `support` | Checks the data pipeline still runs end to end. |

The week-7 Alertmanager checks (`am check-config`, `am config routes test ...`) and earlier jobs still run.
