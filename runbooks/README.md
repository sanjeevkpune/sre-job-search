# Runbooks

One runbook per alert. Every alert's `runbook_url` points here. A runbook is for
the on-call person at 3 a.m.: short, ordered, copy-pasteable, and it starts with
how to **stop the bleeding**, not how to find the root cause.

| Alert | Severity | Runbook |
|---|---|---|
| ShopServiceDown | page | [ShopServiceDown.md](ShopServiceDown.md) |
| SLOErrorBudgetBurn | page / ticket | [SLOBurnRate.md](SLOBurnRate.md) (replaces ShopHighErrorRate and ShopHighLatency in week 5) |
| ShopDependencyFailing | ticket | [ShopDependencyFailing.md](ShopDependencyFailing.md) |
| ShopCircuitBreakerOpen | ticket | [ShopCircuitBreakerOpen.md](ShopCircuitBreakerOpen.md) |
| ShopNoOrdersDespiteTraffic | page | [ShopNoOrdersDespiteTraffic.md](ShopNoOrdersDespiteTraffic.md) |
| IncidentBotDown | page (fallback route) | [IncidentBotDown.md](IncidentBotDown.md) |
| IncidentUnacknowledged | page (fallback route) | [playbook: escalation](../incident/playbook/incident-response-playbook.md#escalation) |

Template: [_template.md](_template.md). Week 7 adds incident-process runbooks.
