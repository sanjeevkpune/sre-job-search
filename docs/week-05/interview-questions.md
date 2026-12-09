# Week 5 interview questions with model answers

**1. SLI vs SLO vs SLA?**
An SLI is a measured ratio of good to valid events. An SLO is the target for that SLI over a window, used internally to make decisions. An SLA is an external contract with penalties, set looser than the SLO so you get warned before you owe anything.

**2. How do you choose an SLI for a web API?**
Start from user journeys. For each, pick what users feel: availability (non-5xx responses) and latency (share of requests under a threshold), measured as close to the user as practical (load balancer or server, plus synthetics). Define exactly what is good and valid, and what is excluded (health checks, 4xx).

**3. How do you pick the target, e.g. 99.9 % vs 99.99 %?**
From user expectations, business impact and historical performance, capped by dependencies (availabilities multiply). Every extra nine costs roughly ten times more. Start achievable, then tighten if users need it and you can afford it. A 100 % target is wrong: it leaves no room for change.

**4. What is an error budget and how is it used?**
1 − SLO: the unreliability you may spend. With budget left, the team ships fast and experiments. When it runs low, an agreed policy slows releases and prioritises reliability work. It turns the dev-vs-ops argument into a shared number agreed in advance.

**5. How much downtime does 99.9 % allow per month?**
About 43 minutes per 30 days (0.1 % × 43,200 minutes). 99.95 % ≈ 21.6 min, 99.99 % ≈ 4.3 min, 99.5 % ≈ 3.6 h.

**6. What is a burn rate?**
The ratio of the observed error rate to the error budget rate. 1x spends exactly the budget over the window. 14.4x over a 30-day window spends 2 % of the budget per hour and empties it in about 50 hours.

**7. Explain multi-window, multi-burn-rate alerting.**
Pairs of windows per severity: a long window (1h, 6h, 1d, 3d) proves enough budget was burned to matter, and a short window (1/12 of it) confirms it is still happening, so the alert resets fast after recovery. High burn over short windows pages; slow burn over long windows creates tickets. It detects both sudden outages and slow leaks while avoiding pages for blips.

**8. Why not just alert when error rate > 5 %?**
A fixed threshold misses slow leaks that still exhaust the budget and pages on short spikes that hardly use it. It also ignores the SLO, so the alert means nothing in business terms. Burn rates are tied directly to whether you will miss the objective.

**9. Should 4xx errors count against availability?**
Usually no: they indicate client mistakes, and the service is working. Exceptions: a 429 from your own rate limiting under normal load, or 401s caused by your auth service failing; those reflect your failure and should count.

**10. A dependency (database, third-party API) causes errors. Do they count against your SLO?**
From the user's perspective, yes: the journey failed. That's why your SLO can't exceed your hard dependencies' availability. You can track dependency-caused budget separately and, by policy, exclude genuinely external events (e.g. a cloud regional outage) with documented agreement.

**11. How do you set a latency SLO?**
"X % of requests faster than T" over a window, e.g. 99 % under 300 ms, measured with a histogram that has a bucket exactly at T. Thresholds aggregate correctly across instances; averaged percentiles don't.

**12. How do you handle low-traffic services?**
Synthetic traffic to create a baseline, minimum-request guards on alerts, time-based SLIs (good minutes), or longer windows. Otherwise one failure becomes a huge percentage.

**13. What's in an error budget policy?**
Thresholds of remaining budget and what happens at each (normal, caution, risky changes only, feature freeze), a rule for postmortems on big single incidents, exceptions (security fixes, external events) and who can override, plus the reporting cadence.

**14. How do SLOs change the way a support/operations team works?**
Priorities become data-driven: incidents are ranked by budget consumed, toil and reliability work get justified by budget trends, alerting becomes quieter and more meaningful, and conversations with product owners are about agreed numbers rather than opinions. **Your story:** a time when an argument about stability vs releases would have been settled by an error budget.

**15. How would you introduce SLOs in an organisation that has none?**
Pick one important service and one or two journeys; measure the current SLI for a few weeks; agree a realistic target with product; add burn-rate alerts alongside existing ones; run a monthly review; write the policy once people trust the numbers; then repeat for other services with a template and tooling (Sloth/Pyrra/Application Signals).

**16. How do you know your SLO is wrong?**
Users complain while the SLO is green (SLI doesn't capture their pain, or the target is too loose), or the SLO is always red while users are happy (target too strict). Review quarterly and adjust.
