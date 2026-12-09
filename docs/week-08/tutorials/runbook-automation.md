# Runbook automation (auto-remediation) with guardrails

## 1. The automation ladder

```
1. Runbook in a wiki          a human reads and types commands
2. Runbook in Git, linted     links always work, sections always there (scripts/lint_runbooks.py)
3. Scripted steps             make targets, inc.py: copy-paste becomes one command
4. Human-approved automation  the system proposes, a human clicks approve (mode: approval)
5. Automatic remediation      safe, reversible actions run alone (mode: auto), audited
6. The fix in the system      the failure can't happen any more (the real goal)
```

Move one step at a time. Each step needs the previous one to be reliable. Step 6 beats step 5:
a restart-on-leak rule is a bandage; fixing the leak removes the alert.

## 2. What is safe to automate?

| Safe for `auto` | Needs `approval` | Never automate (human judgement) |
|---|---|---|
| idempotent, reversible, low blast radius | changes capacity or restarts user-facing pods | data deletion/repair, failover of primary DBs |
| clear a forgotten fault flag | rolling restart of a Deployment | security responses (lockouts, key revocation) |
| rerun a failed idempotent batch job | scale out beyond normal max | anything with unclear diagnosis |
| clean temp files older than N days | drain a node | changes to other teams' systems |
| renew a certificate | | |

Questions before automating: Is the diagnosis certain from the alert alone? What if the action
runs 10 times? What if it runs on the wrong target? How do we know it worked? Can it be stopped?

## 3. Guardrails in `apps/incidentbot/app/remediation.py`

| Guardrail | Why |
|---|---|
| Double opt-in: alert label `remediation: <rule>` **and** a matching rule | nothing runs by accident when someone adds an alert |
| Kill switch (`REMEDIATION_ENABLED=false`) and dry-run | stop all automation in one move during a weird incident |
| Rate limit (`max_per_hour`) and `cooldown_minutes` per rule+target | a flapping alert can't cause a restart loop: automation must not become the outage |
| `allowed_hosts` for HTTP actions | URLs are built from alert labels; a wrong label can't send requests anywhere |
| Least-privilege RBAC: `get`/`patch` on 3 named Deployments in one namespace | a bug or compromise can't touch anything else |
| `max_replicas` cap on scaling | no runaway cost |
| Approval mode with named approver | judgement where needed, audit of who decided |
| Audit everywhere: log, metric `remediation_attempts_total{rule,result}`, incident timeline, `GET /remediations` | every automated action is visible in the postmortem |
| Failures are reported, never raised | the webhook keeps working; humans see "failed" and act |

## 4. The flow

```
Prometheus alert with label remediation=clear-forgotten-fault
  → Alertmanager route `remediation=~".+"` (continue: true) → POST /webhook/remediation
  → rule matches? kill switch? mode? cooldown/rate limit? allowed host?
  → executed | dry-run | needs-approval | suggested | cooldown | rate-limited | blocked | failed
  → metric + chat message + note on the open incident for the same service
  (needs-approval) → inc.py remediations → inc.py approve <id> --by you → executed (approved_by: you)
```

`continue: true` matters: the alert still reaches its normal receiver, so humans still know.

## 5. Kubernetes actions without kubectl

`kubectl rollout restart` just patches the pod template with an annotation
`kubectl.kubernetes.io/restartedAt: <now>`; the Deployment controller then does a normal rolling
update (respecting `maxUnavailable: 0` and the PDB). The bot does the same PATCH with its service
account token. Scale = PATCH on the `/scale` subresource.

## 6. Tools in the market

StackStorm (event-driven automation, "IFTTT for ops"), Rundeck/PagerDuty Process Automation
(runbook jobs with access control), AWS Systems Manager Automation runbooks (with EventBridge
triggers), Ansible/AWX, Argo Events + Workflows, Kubernetes operators (the ultimate automation:
reconcile loops), Robusta (Kubernetes alert enrichment and remediation). Same guardrails apply.

## 7. Knowledge as code: the runbook linter

`scripts/lint_runbooks.py` (CI job `prometheus`) fails when:
- an alert has no `runbook_url`, or it points to a missing file or anchor
- a runbook lacks Severity, What it means, Triage or Mitigate
- a runbook is missing from `runbooks/README.md`
- a runbook is orphaned (no alert links to it) and not marked Retired

It found 5 real problems the first time it ran (an alert without a runbook, two missing runbooks,
two unlisted retired ones). Documentation drifts unless something checks it.
