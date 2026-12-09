---
title: "Nine alerts, one cause: building AI triage tools after 15 years in production support"
author: your-name
date: 2026-12-19
tags: [sre, aiops, llm, mcp, incident-response]
canonical_url: https://your-site.example/blog/from-support-to-sre
---

> Draft. Replace the bracketed parts with your own experience before publishing.

At 10:00 on a Monday the pager went off. By 10:04 there were nine alerts: the catalog service was
down, orders had an open circuit breaker and 62% errors, the frontend was slow, the checkout SLO was
burning, and, unrelated, the incident bot itself was near its memory limit. [Replace with a real
moment from your support career: the one where the noise hid the cause.]

I spent fifteen years in production support. The hard part of an incident was rarely the fix. It was
the first five minutes: which alert matters, what changed, where the runbook is. Over the last twelve
weeks I built a production-style platform on AWS to learn SRE properly, and the last week went into
automating exactly those five minutes. This post is about what I built, what I measured, and where I
deliberately kept AI out.

## The platform

A small microservice shop (frontend, orders, catalog, Postgres) on EKS, built with Terraform and
deployed with GitHub Actions and Argo CD. On top of it, everything a real team runs: Prometheus,
Grafana, Loki and Tempo; SLOs with burn-rate alerts; chaos experiments; an incident bot with on-call
rotation; a support operating model; and a cost model that cut the monthly bill by 34%.
Everything is in [the repo](https://github.com/your-name/sre-job-search), one branch per week.

## Tool 1: a triage bot that does the first five minutes

Alertmanager sends the alert storm to a small webhook receiver. In under a second it:

1. **groups** alerts by time and service topology: nine alerts become three incidents;
2. **picks a likely root cause**: the deepest firing dependency (catalog), with callers as symptoms;
3. **collects evidence**: the same five PromQL checks every time (up, error ratio, p95, restarts,
   circuit breaker), evaluated at the incident start;
4. **asks what changed**: commits to `deploy/` in the two hours before (in GitOps, Git is the change log);
5. **opens the runbook** and quotes its Triage and Mitigate steps;
6. writes all of it as a note on the incident timeline.

```
## Triage: catalog (SEV2 suggested)
Likely root cause: catalog. catalog is the deepest firing service; frontend, orders depend on it.
Evidence: catalog up=0; catalog restarts_1h=6; orders error_ratio=62%; orders breaker=open
Changes in the 2 h before: 09:41 catalog: image 1.8.0 -> 1.9.0 (memory limit 128Mi -> 96Mi)
Suspect the latest change to catalog first: rolling it back is the fastest mitigation.
```

None of this needs an LLM. It's deterministic code with tests, which is exactly why I trust it at 3 a.m.
An LLM is optional at the very end: it turns the note into a four-line channel update, using only
facts in the note, and a human posts it.

## Tool 2: a runbook bot that cites its sources

The second question in every incident is "what do we do?" The answer is in our runbooks, KB articles,
postmortems and troubleshooting guides, which nobody can search quickly under pressure.

The bot splits those documents at headings, indexes them with BM25 (plain keyword search, no vector
database), and sends the top five sections to Claude with strict rules: answer only from the sources,
cite every step, copy commands exactly, and say what the sources don't cover. If the model cites a
source it was never sent, the answer is rejected.

The most useful lesson was about **chunking**, not models. I measured retrieval on 26 questions written
the way on-call actually types them:

| Index | hit@1 | hit@3 |
|---|---:|---:|
| sections with document title + heading | 92% | 96% |
| section text only | 62% | 85% |

A section called "Mitigate" means nothing unless the index knows it belongs to `ShopServiceDown`.
The one question that still misses taught me to fix the runbook, not the search: add the words people
use when they're scared.

## Tool 3: an MCP server so the AI assistant can look for itself

The Model Context Protocol lets an assistant like Claude Code call tools I define. My `sre-ops` server
exposes ten: list alerts, triage, service health, runbook search, guarded PromQL, cost per service, SLO
budget arithmetic, open incidents, and one write: add a note to an incident.

Now I can ask "what's firing, what's the likely cause, and what does the runbook say?" and watch it
call `triage_alerts`, then `get_runbook("ShopServiceDown")`, then answer with the exact steps.

The design is the interesting part:

- **Read-only by default.** Nine tools are annotated read-only. The one write can only append a note.
  Restarts and rollbacks stay with humans or the guarded remediation engine from week 8.
- **Guardrails in the tools, not the prompt.** PromQL over 24 h ranges or matching every series is
  refused, with the reason, so the model can fix its query. Runbook names can't contain paths.
- **Bounded output.** At most 50 series; a tool result that floods the context is a bug.

## What I'd tell my old team

1. **Make the deterministic part excellent first.** Grouping, evidence and runbooks are 80% of the value
   and 0% of the risk.
2. **Put AI where it drafts, never where it acts.** Summaries, answers with citations, channel updates:
   yes. Changing production: not without the same approvals a human needs.
3. **Measure it like any other system.** Retrieval hit rate, root-cause agreement with postmortems,
   time to acknowledge. If you can't measure it, you can't defend it in a review.

[Closing: what you're looking for next, and a link to the repo.]
