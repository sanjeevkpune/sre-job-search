# Turning the lab into a portfolio and a blog post

Hiring managers for SRE roles spend about two minutes on a repo link. In those two minutes they want
to see: can this person run production, measure it, improve it, and explain it? Twelve weeks of
branches already prove that. This tutorial is about making it **visible**.

## 1. What the repo already proves

| Skill employers screen for | Evidence in this repo | Where |
|---|---|---|
| Cloud + IaC | EKS on Terraform, bootstrap state, OIDC for CI, tag policy | `infra/`, week 1-2 |
| CI/CD + GitOps | GitHub Actions, multi-arch images, Argo CD | `.github/`, `deploy/argocd`, week 2 |
| Observability | RED/USE dashboards, alerts with runbooks, logs + traces correlated | `observability/`, `runbooks/`, week 3-4 |
| Reliability engineering | SLOs, error-budget policy, multi-window burn-rate alerts | `slo/`, week 5 |
| Resilience | timeouts, retries, circuit breakers, chaos experiments with real reports | `chaos/`, week 6 |
| Incident management | incident bot, on-call schedule, playbook, blameless postmortem | `apps/incidentbot`, `incident/`, week 7 |
| Support operations | operating model, SLA clock, ticket analysis, guarded auto-remediation | `support/`, week 8 |
| FinOps | cost per service, CUR/Athena, tagging checks, 34% cost cut | `finops/`, week 9-10 |
| AIOps / AI tooling | anomaly detection, correlation, prompt library, RAG bot, triage bot, MCP server | `aiops/`, `capstone/`, week 11-12 |

Your 15 years in production support is the story that ties it together: you know what breaks at 3 a.m.,
and now you can show the engineering that stops it.

## 2. Make the repo readable in two minutes

**Root README**, top to bottom:

1. One sentence: what this is ("a production-style platform I built and operated over 12 weeks").
2. An architecture picture (ASCII is fine).
3. **Results with numbers**: "SLO 99.5% with burn-rate alerts", "9 alerts → 3 incidents",
   "34% cost cut", "RAG hit@3 96%", "triage note in < 1 s".
4. "Run it in 5 minutes" (compose or kind), then the AWS path.
5. The week table with links.

**Pin the repo** on your GitHub profile. Set the description and topics (`sre`, `kubernetes`, `eks`,
`terraform`, `prometheus`, `slo`, `finops`, `aiops`, `mcp`).

**Merge to `main`.** Reviewers look at the default branch. Keep the week branches as the learning path,
but make `main` the finished capstone (merge `week-12` into `main`, or set `week-12` as the default branch).

**CI badges** for `validate` and `ci` show the repo is alive and tested.

**Show artefacts**, not only code: the before/after cost report, chaos reports, the postmortem, the RAG
eval, a triage note. Screenshots of the Grafana dashboards (no secrets, no account IDs).

## 3. Clean up before you share

- [ ] No secrets, keys, account IDs or internal hostnames anywhere in history (`git log -p | grep -i -E 'AKIA|secret|password'`, or gitleaks).
- [ ] Sample data uses placeholders (`your-name`, `lab-owner`, `example.com`), never a real employer's data.
- [ ] Every `make` target in the README works on a fresh clone.
- [ ] `make down` is prominent: nobody should get a surprise bill from your repo.
- [ ] LICENSE file (MIT or Apache-2.0) if you want others to reuse it.

## 4. The blog post

A draft is in [capstone/blog/from-support-to-sre.md](../../../capstone/blog/from-support-to-sre.md).
Make it yours: the incidents you lived through are the hook nobody else has.

**Structure that works for engineering posts:**

1. **Hook** (2-3 sentences): a real moment. "At 3 a.m. I had nine alerts and no idea which one mattered."
2. **The problem** in general terms: alert storms, slow triage, runbooks nobody finds.
3. **What I built**: one paragraph and one diagram per tool. Link the code.
4. **What I measured**: numbers, including what didn't work (BM25 without headings: 62% hit@1).
5. **What I'd do differently / next.**
6. **Takeaways** for the reader in 3 bullets.

**Rules:** 1200-1800 words. Code snippets under 15 lines. One picture per section. Write for an engineer
who has 5 minutes. No company names or internal details from past employers without permission.

**Where to publish:** your own site or GitHub Pages (you own it), cross-posted to dev.to / Hashnode /
Medium with a canonical link, and a LinkedIn post with the one-line result and the link.

## 5. Talking about it in interviews

Prepare a 2-minute walk-through for each of these, with a number in each:

- "Tell me about a system you built." → the shop + platform, and one hard bug (week 4 trace correlation).
- "How do you decide what to alert on?" → SLO burn rates; the anomaly benchmark (static rule: 76 alerts in 11 days; seasonal: 4 of 5 incidents, no false alarms).
- "Tell me about cost savings." → the 34% report, what you'd confirm in Cost Explorer.
- "How do you use AI in operations?" → triage bot: deterministic core, LLM at the edge, read-only, measured.
- "What would you do in your first 90 days?" → week 8 operating model + week 5 SLOs + week 7 incident process.

## 6. Saturday checklist

- [ ] `main` has the full capstone, CI green, badges on the README
- [ ] Root README: architecture, results with numbers, 5-minute start, week table
- [ ] Repo pinned, description + topics set
- [ ] Blog post published, linked from the README and LinkedIn
- [ ] 3 screenshots in `docs/images/` (dashboard, triage note, MCP session)
- [ ] You can demo `make triage`, `make rag Q=...` and the MCP server offline in 5 minutes
