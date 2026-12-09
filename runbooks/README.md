# Runbooks

One runbook per alert. Every alert's `runbook_url` points here. A runbook is for
the on-call person at 3 a.m.: short, ordered, copy-pasteable, and it starts with
how to **stop the bleeding**, not how to find the root cause.

| Alert | Severity | Runbook |
|---|---|---|
| ShopServiceDown | page | [ShopServiceDown.md](ShopServiceDown.md) |
| ShopHighErrorRate | page | [ShopHighErrorRate.md](ShopHighErrorRate.md) |
| ShopHighLatency | ticket | [ShopHighLatency.md](ShopHighLatency.md) |
| ShopDependencyFailing | ticket | [ShopDependencyFailing.md](ShopDependencyFailing.md) |
| ShopNoOrdersDespiteTraffic | page | [ShopNoOrdersDespiteTraffic.md](ShopNoOrdersDespiteTraffic.md) |

Template: [_template.md](_template.md). Week 7 adds incident-process runbooks.
