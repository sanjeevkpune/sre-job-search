# Building a triage bot: the first five minutes, automated

When a page fires, a good on-call engineer does the same things every time: look at what else is
firing, decide which service is the cause and which are symptoms, check a handful of metrics, ask
"what changed?", and open the runbook. That is perfect work for a bot: repetitive, time-critical,
and read-only. `capstone/triage.py` does it in under a second and writes the result into the
incident timeline before the human has opened their laptop.

## 1. Inputs and outputs

```
Alertmanager webhook (JSON)                 triage note (Markdown, ≤2000 chars for the incident bot)
  alerts[]: labels, annotations,    ──►       - incident groups, likely root cause + why
            startsAt, status                  - evidence table (5 checks per service, bad values bold)
                                              - changes in the 2 h before the first alert
Prometheus (or saved evidence)                - runbook: Triage + Mitigate steps
git log deploy/ k8s/ (or change file)         - suggested severity
```

The Alertmanager webhook format (version 4) is the contract: `alerts[]` with `status`, `labels`,
`annotations`, `startsAt`, `fingerprint`. Build against the sample in `capstone/samples/` and you can
test without a cluster.

## 2. The pipeline step by step

### Group and pick a root cause
`aiops/correlate.py` (week 11) groups alerts that start within 5 minutes **and** are connected in the
dependency graph (`aiops/topology.yaml`). In each group, the root-cause candidate is the firing service
none of whose dependencies is firing. The sample storm of 9 alerts becomes 3 incidents, the first with
catalog as root and orders/frontend as symptoms.

### Evidence: the same checks, every time
`CHECKS` holds five PromQL queries per service, using the week-3 recording rules:

| Check | Query (per service) | Bad when |
|---|---|---|
| up | `min(up{job="svc"})` | < 1 |
| error_ratio | `service:http_errors:ratio_rate5m` | > 5% |
| p95_s | `service:http_request_duration_seconds:p95_5m` | > 500 ms |
| restarts_1h | `increase(kube_pod_container_status_restarts_total[1h])` | ≥ 1 |
| breaker | `max(circuit_breaker_state)` | 2 (open) |

Queries run **at the incident start time** (`time=` parameter), so a note written ten minutes late still
shows what was true when it started. Failures return `n/a` instead of crashing: a triage bot that dies
when Prometheus is slow is useless exactly when you need it.

### What changed?
Most incidents follow a change. In GitOps, `git log -- deploy k8s` *is* the production change log,
so `--changes-from-git` reads commits in the 2 hours before the first alert. A change file can add
feature flags, config pushes and infrastructure changes. A change to the root-cause service gets the
line "Suspect the latest change to catalog first: rolling it back is the fastest mitigation."

### Runbook
`runbooks/<alertname>.md` for the root alert; its Triage and Mitigate steps are quoted. Unknown alerts
fall back to the RAG search (`ragbot.index().search`), so a `KubePodCrashLooping` from kube-prometheus
still gets the closest guide.

### Severity suggestion
Mirrors the week-7 incident policy: any paging alert → SEV2; SLO burn plus frontend error ratio over
50% → SEV1; otherwise SEV3. It's a **suggestion** the incident commander confirms.

## 3. Wiring it in

**As a receiver.** `make triage-serve BOT=http://localhost:8090` starts a webhook receiver on :8095.
Add it to Alertmanager next to the incident bot, with `continue: true` so normal routing still happens:

```yaml
route:
  routes:
    - matchers: [severity="page"]
      receiver: triage-bot
      continue: true            # still goes to oncall-page below
    # ... existing routes ...
receivers:
  - name: triage-bot
    webhook_configs:
      - url: http://host.docker.internal:8095/    # or the in-cluster Service
        send_resolved: false
```

**As a note.** With `--post`, the note goes to the open incident for the root service:
`POST /incidents/{id}/notes {"by":"triage-bot","kind":"note","text":...}`. The incident bot's 2000-char
limit is why `render(compact=True)` exists.

**With an LLM summary.** `--summary` sends the note (redacted) to Claude with a prompt that turns it into
a four-line channel update. Dry run unless `--live`. Note the order: the deterministic note is the source
of truth; the LLM only rephrases it, and may only use facts in it.

## 4. Design rules

1. **Read-only.** The bot never restarts, rolls back or scales. Auto-remediation (week 8) has its own
   guardrails: allowlist, rate limit, cooldown, approval.
2. **Fast and robust.** Timeouts on every call; partial evidence beats no note.
3. **Deterministic first.** Grouping, evidence and runbook lookup are code with tests. When the bot is
   wrong, you can see exactly why.
4. **Show uncertainty.** "Likely", "suggested", "suspect". The note ends with "A human decides."
5. **Measure it.** Track how often the suggested root cause matched the postmortem's, and how much
   time-to-acknowledge and time-to-mitigate moved after rollout.

## 5. What production triage bots add

- Log evidence: top new error signatures from Loki in the incident window (week 4's LogQL).
- Trace evidence: the slowest span's service from Tempo.
- Deploy evidence from Argo CD's API (sync history), not just Git.
- Similar past incidents: search postmortems with the RAG index.
- Per-team check sets (a database team's five checks differ from a web team's).

## Try it

```bash
make triage                                  # sample storm, see reports/triage-sample.md
make triage LIVE=1                           # lab running: Prometheus + git
python3 capstone/triage.py capstone/samples/alertmanager-webhook.json \
  --evidence capstone/samples/evidence.json --changes capstone/samples/changes.json --summary
```

Exercise: add a sixth check (CPU throttling ratio from week 3) and a test for its threshold.
