# ShopFaultInjectionLeftOn

| | |
|---|---|
| **Severity** | ticket (auto-remediated) |
| **Owner** | shop / SRE |
| **Dashboard** | Explore: `fault_injection_active` |
| **Automation** | incident-bot rule `clear-forgotten-fault` (mode: auto) |

## What it means
Fault injection (week 4 drills, week 6 chaos) has been active on one service for 30 minutes.
Someone forgot to clean up. Users may be seeing injected errors or latency.

## Triage
1. Did the automation already fix it? `curl -s localhost:8090/remediations | jq '.[0]'` (or `inc.py` in the cluster):
   `result: executed` = cleared. `cooldown`/`rate-limited` = it keeps coming back: someone is re-enabling it.
2. Who turned it on? Service logs: `fault injection changed` (Loki: `{service="catalog"} |= "fault injection"`).

## Mitigate
- `make fault-clear` (compose) or `curl -X DELETE <pod>:8080/admin/faults -H "x-admin-token: $ADMIN_TOKEN"`.
- If a chaos experiment is still running on purpose: silence this alert for the experiment window, with a comment.

## After
Tell whoever ran the drill. If it happens often, make clean-up part of the tool (the chaos runner
already rolls back in a `finally:` block).
