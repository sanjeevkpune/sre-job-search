# Support metrics, SLAs and the SLA clock

## 1. SLA, SLO, SLI, OLA, UC

| Term | What | Example |
|---|---|---|
| **SLI** | a measurement | share of checkouts without 5xx |
| **SLO** | internal target for an SLI | 99.9% over 30 days |
| **SLA** | promise to a customer, with consequences | 99.5% monthly or service credits; P1 response in 15 min |
| **OLA** | promise between internal teams | L2 picks up an escalated P3 within 2 business hours |
| **UC** (underpinning contract) | promise from a supplier | AWS EC2 SLA, payment provider SLA |

Ticket SLAs (response and resolution time) are about the support process. SLOs are about the service.
A team can meet every ticket SLA while users suffer (slow responses to tickets about a broken
checkout that nobody fixes): track both.

## 2. Priority = impact × urgency

Impact: how many users / how much business. Urgency: how fast it gets worse, is there a workaround.
The matrix in the operating model maps them to P1–P4. Rules that avoid fights:
- The **support team** sets priority, using the matrix; the customer's "urgent" is an input, not the answer.
- Priority can change; record why.
- P1/P2 are incidents too (paging, IC, status page).

## 3. The SLA clock

Real clocks have three complications, all handled in `support/sla.py`:

1. **Calendar**: P1/P2 run 24x7; P3/P4 only during business hours (Mon–Fri 09:00–18:00 IST).
2. **Holidays**: skipped entirely.
3. **On hold**: waiting for the customer stops the clock.

Worked example: P3 opened Friday 17:30. Response target 4 business hours: 30 min on Friday,
3 h 30 min on Monday → due **Monday 12:30**. Resolution target 3 business days (27 h): 0.5 + 9 + 9
+ 8.5 → due **Wednesday 17:30**.

```bash
make sla OPENED="2026-12-11 17:30" PRIORITY=P3
```

Breach prediction: show tickets at 50% of their SLA to the team lead and at 80% escalate. A
breach you see coming is a staffing or routing problem you can still fix; a breach in a monthly
report is history.

Gaming to watch for: clock stopped "on hold" without real customer waiting; tickets closed and
reopened as new; "first response" that is an auto-reply. Count auto-replies separately and audit
on-hold reasons.

## 4. KPIs that matter

| KPI | Formula | Good for | Trap |
|---|---|---|---|
| Volume (per month, per channel, per category) | count | demand trends, staffing | more tickets can mean more users |
| First-contact resolution (FCR) | resolved at L1 without escalation / all | L1 effectiveness, user experience | L1 closing tickets prematurely (watch reopen rate) |
| Escalation rate | escalated / all | knowledge gaps, access gaps | pressure not to escalate when needed |
| Reopen rate | reopened / resolved | quality of resolution | |
| SLA attainment (response, resolution) | met / total, per priority | the promise | averages hide P1 misses: report per priority |
| MTTR / median TTR, p90 | time to resolve | speed | mean skewed by long tails: use median + p90 |
| Backlog and age | open tickets, oldest | capacity | |
| Handling effort | sum of handle minutes | toil, staffing | needs honest time logging |
| CSAT | survey | perception | low response rates |
| Tickets per 1,000 orders | normalised volume | product quality trend | |

Pair every speed metric with a quality metric (FCR with reopen rate; TTR with CSAT) so improving
one can't hide damage to the other.

## 5. Pareto analysis

80/20: a few categories create most of the work. In the sample data, 8 of 12 categories make
80% of tickets, and the top 3 (password reset, order status, checkout failed) make 46%. Sort by
**effort**, not only count: checkout-failed is 15% of tickets but 290 of 940 hours.

Questions to ask for each top category: can users solve it themselves (L0)? can automation fix it?
can L1 fix it with a KB article and access (shift-left)? is it a product bug (problem management)?

## 6. Reporting rhythm

Daily stand-up (what's at risk today), weekly ops review (KPIs, SLOs, automation, actions),
monthly service review with product (trends, investment), quarterly model review. Dashboards for
the first two, `analyze_tickets.py` style reports for the last two.
