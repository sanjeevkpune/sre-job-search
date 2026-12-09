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
| ShopProductOutOfStock | info | [ShopProductOutOfStock.md](ShopProductOutOfStock.md) |
| ShopFaultInjectionLeftOn | ticket, auto-remediated | [ShopFaultInjectionLeftOn.md](ShopFaultInjectionLeftOn.md) |
| ShopMemoryNearLimit | ticket, restart needs approval | [ShopMemoryNearLimit.md](ShopMemoryNearLimit.md) |
| _retired_ ShopHighErrorRate | (week 3-4) | [ShopHighErrorRate.md](ShopHighErrorRate.md) |
| _retired_ ShopHighLatency | (week 3-4) | [ShopHighLatency.md](ShopHighLatency.md) |
| ShopUnitCostRegression | ticket | [ShopUnitCostRegression.md](ShopUnitCostRegression.md) |
| ShopTrafficAnomaly | ticket | [ShopTrafficAnomaly.md](ShopTrafficAnomaly.md) |
| IncidentBotDown | page (fallback route) | [IncidentBotDown.md](IncidentBotDown.md) |
| IncidentUnacknowledged | page (fallback route) | [playbook: escalation](../incident/playbook/incident-response-playbook.md#escalation) |

Template: [_template.md](_template.md). Week 7 adds incident-process runbooks.
Week 8: `python3 scripts/lint_runbooks.py` (CI) checks every alert links to an existing runbook
with the required sections, and that no runbook is orphaned.
