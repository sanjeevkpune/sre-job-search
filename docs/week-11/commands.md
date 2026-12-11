# Week 11 command reference: AIOps and LLM basics

Every command used this week, from the guide, the tutorials, the troubleshooting scenarios, the
`Makefile`, the `aiops/` scripts, `aiops/README.md` and the CI workflow.
Earlier weeks: [1](../week-01/commands.md) · [2](../week-02/commands.md) · [3](../week-03/commands.md) ·
[4](../week-04/commands.md) · [5](../week-05/commands.md) · [6](../week-06/commands.md) ·
[7](../week-07/commands.md) · [8](../week-08/commands.md) · [9](../week-09/commands.md) · [10](../week-10/commands.md).

- Nothing calls an LLM unless you add `LIVE=1` or `--live`. Without it you see the exact request that would be sent.
- Live calls cost a few cents. Sign in first with `ant auth login`, or set `ANTHROPIC_API_KEY`.

---

## 1. Make targets (Makefile)

| Target | What it does | Runs |
|---|---|---|
| `make ai-test` | Tests anomaly detection, correlation, redaction, the prompt library and the eval, then checks every prompt file is well formed. No API calls. | `python3 -m pytest -q aiops/tests`, `python3 aiops/promptlib.py check` |
| `make ai-anomaly` | Runs the anomaly detector benchmark on synthetic traffic with known incidents and writes the report. | `python3 aiops/anomaly.py --report aiops/reports/anomaly-detection.md` |
| `make ai-correlate` | Groups an alert storm into incidents and names the likely root cause. `ALERTS=` picks another file. | `python3 aiops/correlate.py aiops/samples/alert-storm.json` |
| `make prompts` | Lists the support prompt library. | `python3 aiops/promptlib.py list` |
| `make prompt NAME=<name>` | Shows one prompt, then dry-runs it with its example input. `LIVE=1` calls Claude. | `python3 aiops/promptlib.py show <name>`, then `python3 aiops/promptlib.py run <name> [--live]` |
| `make ai-eval` | Ticket classification eval on 48 labelled tickets: the keyword baseline. `LIVE=1` also runs the LLM prompt (48 small requests). | `python3 aiops/eval_classify.py --report aiops/reports/ticket-eval.md [--llm --live]` |

Examples: `make ai-anomaly ai-correlate`, `make prompt NAME=incident-summary`, `make prompt NAME=incident-summary LIVE=1`, `make ai-test rules-test runbook-lint`.

---

## 2. Setup for live calls

| Command | What it does |
|---|---|
| `pip install -r aiops/requirements.txt` | Installs the Anthropic Python SDK (2.x) and PyYAML. |
| `ant auth login` | Signs in to a Claude Console account in the browser; the SDK then finds the credentials itself. No key to copy. |
| `export ANTHROPIC_API_KEY=...` | The alternative: an API key from the Console. Never commit it. |

---

## 3. Anomaly detection (`aiops/anomaly.py`)

| Command | What it does |
|---|---|
| `python3 aiops/anomaly.py --report -` | Runs the benchmark and prints the report instead of writing a file. |
| `python3 aiops/anomaly.py --prometheus http://localhost:9090 --hours 96` | Runs the detector on real traffic from the last 96 hours. Seasonal detection needs at least 3 days. |
| `--query 'sum(service:http_requests:rate5m{service="frontend"})'` | Which series to check (default: frontend request rate). Must return one series. |
| `--detector seasonal` (or `zscore`, `mad`, `ewma`) and `--threshold 5` | Which method and how many "spreads" from normal counts as an anomaly. |
| `make rules-test` | Includes `anomaly.test.yml`, which tests the same seasonal idea written as Prometheus rules (`ShopTrafficAnomaly`). |
| `make load` | Traffic for the live run. |

## 4. Alert correlation (`aiops/correlate.py`)

| Command | What it does |
|---|---|
| `python3 aiops/correlate.py aiops/samples/alert-storm.json` | 9 alerts become 3 incidents, each with a likely root cause and the reason. |
| `python3 aiops/correlate.py aiops/samples/alert-storm.json --topology-from http://localhost:9090` | Builds the dependency graph from Tempo's service-graph metrics in Prometheus, instead of `aiops/topology.yaml`. |
| `--window-min 5` | How close in time (minutes) alerts must start to be grouped. |
| `--topology <file>` | Uses another dependency file. |

## 5. Redaction (`aiops/redact.py`)

| Command | What it does |
|---|---|
| `printf 'jane@example.com paid with 4111 1111 1111 1111 from 10.1.2.3' \| python3 aiops/redact.py` | Shows what is masked before anything goes to an LLM: email, card number (checked with the Luhn algorithm), IP address. Try to get a secret past it. |

## 6. Prompt library (`aiops/promptlib.py`)

| Command | What it does |
|---|---|
| `python3 aiops/promptlib.py list` | All prompts with their purpose. |
| `python3 aiops/promptlib.py show incident-summary` | One prompt: system prompt, template, schema, guardrails, evaluation checklist. |
| `python3 aiops/promptlib.py render incident-summary` | The prompt filled in with its worked example. |
| `python3 aiops/promptlib.py run incident-summary` | Dry run: prints the exact API request, after redaction. |
| `python3 aiops/promptlib.py run incident-summary --live` | Sends it to Claude and validates the answer. |
| `python3 aiops/promptlib.py run <name> --input <file.json>` | Runs with your own input instead of the example. |
| `python3 aiops/promptlib.py check` | Fails if any prompt file is missing a required part. |
| `python3 aiops/promptlib.py catalogue > aiops/prompts/README.md` | Regenerates the library's index after you add a prompt. |

## 7. Ticket classification eval (`aiops/eval_classify.py`)

| Command | What it does |
|---|---|
| `python3 aiops/eval_classify.py` | Keyword baseline accuracy per category. |
| `python3 aiops/eval_classify.py --llm --dry-run` | Shows the requests the LLM run would send. |
| `python3 aiops/eval_classify.py --llm --live --report aiops/reports/ticket-eval.md` | Runs the LLM prompt too, and writes the comparison. |

---

## 8. CI (`validate.yml`, new `aiops` job)

| Command | What it does |
|---|---|
| `pip install pyyaml pytest ruff` | Test tools only. The Anthropic SDK isn't installed, so CI can't make API calls. |
| `ruff check aiops` | Lints the code. |
| `pytest -q aiops/tests` | All AIOps tests. |
| `python3 aiops/promptlib.py check` | Every prompt is well formed. |
