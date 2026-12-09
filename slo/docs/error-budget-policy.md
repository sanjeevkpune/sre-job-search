# Error budget policy (sre-shop)

Agreed between the product owner, the development team and SRE. The policy turns the SLO into
decisions, so nobody has to argue about "is reliability bad enough to stop features?" during a crisis.

## Principles

- The error budget is **1 − SLO**. Spending it is fine; that is what it is for (releases, experiments, maintenance).
- When the budget is healthy, ship faster. When it is gone, reliability work comes first.
- The policy applies to the team that owns the service, not to the person who caused an incident. Blameless.

## Thresholds (30-day rolling window)

| Budget remaining | State | What happens |
|---|---|---|
| > 50 % | Healthy | Normal release cadence. Chaos experiments allowed in production hours. |
| 25–50 % | Caution | Releases continue; every release needs a tested rollback. Review the top budget consumers in the weekly ops review. |
| 0–25 % | At risk | Only low-risk changes and reliability fixes. No chaos experiments. A reliability item is pulled into the current sprint. |
| < 0 (SLO missed) | Exhausted | **Feature freeze** for the service except security fixes and reliability work, until the budget is back above 0 or the postmortem actions for the main consumers are done. |

## Single-incident rule

Any single incident that uses more than **20 %** of a 30-day budget requires a postmortem with
action items, regardless of the remaining budget.

## Exceptions

- Budget consumed by a dependency outside our control (e.g. an AWS regional event) can be excluded by agreement of SRE and product, and is documented in the monthly report.
- Security fixes always ship.
- The product owner can override a freeze in writing, with the reason recorded. Frequent overrides mean the SLO is wrong: revisit it.

## Reporting

- Weekly: SLO dashboard reviewed in the ops meeting (budget remaining, burn alerts fired, top consumers).
- Monthly: one-page SLO report per service (`slo/budget.py` helps with the arithmetic).
- Quarterly: review whether each SLO still matches what users need. Too easy to meet and nobody complains? Consider tightening. Always missed but users are happy? Loosen it.
