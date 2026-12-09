# SRE job search: a 12-week hands-on SRE lab

A single realistic platform, built week by week, that covers what modern SRE and
production-support leadership roles ask for: AWS and EKS, infrastructure as code,
CI/CD and GitOps, observability, SLOs, chaos engineering, incident management,
support process design, FinOps and AI in operations.

**Each week lives on its own branch, and each branch builds on the previous one.**
Check out the week you are on; everything from earlier weeks is already there.

```bash
git clone https://github.com/sanjeevkpune/sre-job-search.git
cd sre-job-search
git checkout week-01        # then week-02, week-03 …
make help
```

## Roadmap

| Week | Branch | Topic | Saturday deliverable | Guide |
|---|---|---|---|---|
| 1 | `week-01` | AWS foundation, Terraform, VPC, EKS | cluster built and destroyed by code | [docs/week-01](docs/week-01/README.md) |
| 2 | `week-02` | Microservice shop, Docker, CI (GitHub Actions), GitOps (Argo CD) | a Git change deploys automatically | [docs/week-02](docs/week-02/README.md) |
| 3 | `week-03` | Metrics: Prometheus, Grafana, RED/USE, alerting | shop health dashboard + first alerts | [docs/week-03](docs/week-03/README.md) |
| 4 | `week-04` | Logs and traces: OpenTelemetry, Loki, Tempo, correlation | "how I found the failure in X minutes" | [docs/week-04](docs/week-04/README.md) |
| 5 | `week-05` | SLIs, SLOs, error budgets, burn-rate alerts | SLO doc for 2 services + burn-rate alerts | [docs/week-05](docs/week-05/README.md) |
| 6 | `week-06` | Resilience patterns and chaos engineering | chaos experiment report | [docs/week-06](docs/week-06/README.md) |
| 7 | `week-07` | Incident management, on-call, postmortems | incident response playbook | [docs/week-07](docs/week-07/README.md) |
| 8 | `week-08` | Production support operating model (ITIL, runbooks, automation) | support operating model | [docs/week-08](docs/week-08/README.md) |
| 9 | `week-09` | Cost visibility: tagging, CUR, OpenCost, budgets | cost per microservice dashboard | [docs/week-09](docs/week-09/README.md) |
| 10 | `week-10` | Cost optimisation: Karpenter, Spot, Graviton, right-sizing | before/after cost report (30 %+ cut) | [docs/week-10](docs/week-10/README.md) |
| 11 | `week-11` | AIOps and LLM basics: anomaly detection, alert correlation, summaries | prompt library for support work | [docs/week-11](docs/week-11/README.md) |
| 12 | `week-12` | AI tools and capstone: runbook RAG bot, triage bot, MCP ops server | portfolio repo + blog post | [docs/week-12](docs/week-12/README.md) |

Every week's folder has the same parts:

- `README.md`: the day-by-day guide (Mon–Fri study + lab, Saturday deliverable)
- `tutorials/`: a detailed tutorial on each component or tool used that week
- `interview-questions.md`: questions with model answers
- `troubleshooting.md`: realistic failure scenarios with diagnosis and fix steps

## What the finished lab shows (week 12)

| Area | Result | Where |
|---|---|---|
| Reliability | SLOs with multi-window burn-rate alerts; every alert has a linted runbook | `slo/`, `runbooks/` |
| Resilience | timeouts, retries, circuit breakers; chaos experiments with reports | `chaos/` |
| Incidents | incident bot with on-call rotation, playbook, blameless postmortem | `apps/incidentbot`, `incident/` |
| Cost | cost per service in Prometheus; modelled bill 34% lower (80% with office hours) | `finops/` |
| AIOps | seasonal anomaly detection (4/5 incidents, no false alarms); 9 alerts correlated into 3 incidents | `aiops/` |
| AI tools | runbook RAG bot (hit@3 96%), triage bot (note in < 1 s), `sre-ops` MCP server for Claude Code | `capstone/` |

Try the capstone without a cluster or API key:

```bash
pip install -r capstone/requirements.txt
make triage                      # alert storm -> triage note
make rag Q="orders circuit breaker open"
make mcp-smoke                   # MCP server answering a real client
```

## Cost warning

The AWS parts cost roughly **USD 0.35/hour** while the cluster runs. Build in the
morning, `make down` in the evening, and run `make cost` before bed. Most labs
from week 2 onwards also run free on your laptop with Docker Compose or kind.

## Background

Built from a 12-week study plan for moving from 15 years of production support
into SRE. The printable study notes for each week are kept separately; this repo
is the hands-on half.
