# Week 11: AIOps and LLM basics

> **Goal for Saturday:** a prompt library for support work that you would actually let a team use:
> twelve prompts for the jobs that eat a support engineer's day (incident summaries, status updates,
> postmortem drafts, log triage, ticket routing, replies, KB articles, handovers, change reviews,
> runbooks, queries), each with guardrails, an output schema where code reads it, an evaluation
> checklist and a worked example. Plus the "classic" AIOps underneath: anomaly detection that
> doesn't page you every night, and alert correlation that turns a storm into one incident.

| | |
|---|---|
| **Branch** | `week-11` (built on `week-10`) |
| **New** | `aiops/` (anomaly detectors + benchmark, alert correlation, redaction, Claude API wrapper, prompt library, eval harness, tests); `shop-anomaly.yml` (seasonal anomaly score in PromQL, `ShopTrafficAnomaly`) with promtool tests and a runbook |
| **Changed** | chart `PrometheusRule` `sre-shop-anomaly`; CI job `aiops`; Make targets `ai-test ai-anomaly ai-correlate prompts prompt ai-eval` |
| **Deliverable** | [aiops/prompts/README.md](../../aiops/prompts/README.md) (the library) |
| **Runs free locally** | everything except `--live` LLM calls (cents per run) |

## The idea in one picture

```
 metrics ──► anomaly score (seasonal, PromQL) ──► ShopTrafficAnomaly (ticket)
                                                        │
 alerts  ──► Alertmanager ──► correlate (time + topology) ──► 1 incident, likely root cause
                                                        │
 incident timeline, logs, tickets ──► redact ──► prompt library ──► Claude ──► draft
                                                                      │
                                         human reviews, edits, sends ◄┘   (never automatic)
```

---

## Monday: what AIOps is (and isn't)

**Study:** [tutorials/aiops-foundations.md](tutorials/aiops-foundations.md).

1. `make ai-anomaly`, read [aiops/reports/anomaly-detection.md](../../aiops/reports/anomaly-detection.md).
   Why does the rolling z-score miss a full outage? Why does static alerting fire every night?
2. Read `aiops/anomaly.py` `seasonal()`. Then the same idea in PromQL: `shop-anomaly.yml`.
3. `make rules-test`: read `observability/prometheus/tests/anomaly.test.yml`.

## Tuesday: event correlation

1. `make ai-correlate`. Nine alerts, three incidents. Change `topology.yaml` (remove `orders -> catalog`)
   and run it again: what happens to the root cause?
2. With the lab running and Tempo's metrics generator on (week 4):
   `python3 aiops/correlate.py aiops/samples/alert-storm.json --topology-from http://localhost:9090`.
3. Compare with the incident bot's grouping (week 7, `apps/incidentbot/app/policy.py`). What would you merge?

## Wednesday: LLMs for SREs

**Study:** [tutorials/llms-for-sre.md](tutorials/llms-for-sre.md), [tutorials/claude-api.md](tutorials/claude-api.md).

1. `printf 'jane@example.com paid with 4111 1111 1111 1111 from 10.1.2.3' | python3 aiops/redact.py`.
   Try to get a secret past it. Add a pattern and a test.
2. `make prompt NAME=incident-summary`: read the dry-run request. Find the system prompt, the
   cache marker, the schema, the effort setting.
3. If you have credentials (`ant auth login`, or an API key), run it live: `make prompt NAME=incident-summary LIVE=1`.

## Thursday: prompt engineering for support work

**Study:** [tutorials/prompt-engineering-for-support.md](tutorials/prompt-engineering-for-support.md).

1. Read three prompts in `aiops/prompts/`: one internal (incident-summary), one customer-facing
   (status-page-update), one that drives automation (ticket-classification). List what differs.
2. `make ai-eval`. The keyword baseline scores 88% on 48 tickets. With credentials: `make ai-eval LIVE=1`.
   Does the prompt beat the baseline on every category?
3. Write one new prompt for a job you did weekly in production support. `make ai-test` checks it.

## Friday: interview practice

[interview-questions.md](interview-questions.md), [troubleshooting.md](troubleshooting.md).
Prepare: "How would you use LLMs in operations, and where would you not?"

## Saturday: deliverable

Finish the library for *your* context: adapt the categories, queues and tone to a company you know,
add your prompt from Thursday, regenerate the index (`python3 aiops/promptlib.py catalogue > aiops/prompts/README.md`),
and record one live run per prompt you'd adopt, with what you changed after reading the output.

## Done when

- [ ] `make ai-test rules-test runbook-lint` pass; CI green
- [ ] You can explain why seasonal detection beats static and rolling z-score on daily-cycle traffic
- [ ] You can explain how correlation picks a root cause, and when it's wrong
- [ ] Every prompt you'd use has guardrails, a reviewer and a way to measure it
- [ ] You know what never goes to an LLM, and how redaction enforces it

## Files changed this week

```
aiops/ anomaly.py correlate.py topology.yaml redact.py llm.py promptlib.py eval_classify.py
       prompts/ (12 + README) evals/tickets.jsonl samples/ reports/ tests/ requirements.txt README.md
deploy/helm/sre-shop/files/prometheus/shop-anomaly.yml, templates/monitoring.yaml
observability/prometheus/tests/anomaly.test.yml
runbooks/ShopTrafficAnomaly.md, runbooks/README.md
.github/workflows/validate.yml (aiops job), Makefile
```

## Command reference

Every command used this week (Make targets, scripts, guides, tutorials, READMEs and CI), with what it does: [commands.md](commands.md).
