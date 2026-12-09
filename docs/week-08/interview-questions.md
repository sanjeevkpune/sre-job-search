# Week 8 interview questions with model answers

**1. You come from production support. Why SRE, and what do you bring?**
I've spent 15 years seeing how production really fails and how users feel it: triage, communication under pressure, runbooks, the cost of repeat issues. SRE gives me the engineering tools to remove that work instead of handling it: SLOs, automation, observability, infrastructure as code. I bring the data and judgement about which problems matter, and I've now built the automation side (examples from this repo: auto-remediation with guardrails, ticket analytics, incident tooling).

**2. How would you design a production support model for a new product?**
Start from users and services: catalogue, owners, support hours, SLOs. Define tiers (L0 self-service/automation, L1 service desk, L2 app support/SRE, L3 engineering) with escalation criteria and hand-off content. Priority matrix and SLAs, with a business-hours clock. Work types: incident, request, problem, change, knowledge. KPIs paired for speed and quality. RACI, meeting rhythm, staffing from demand data, and a 90-day improvement plan. Then review quarterly.

**3. What's the difference between an SLA, SLO and OLA?**
SLO is an internal reliability target for a service indicator. SLA is an external promise with consequences, set looser than the SLO. OLA is an internal promise between teams that supports the SLA, e.g. L2 picks up escalations within 2 business hours.

**4. How do you prioritise tickets?**
Impact × urgency in a matrix, applied by the support team, not by who shouts loudest. P1/P2 are incidents with paging. Record the reason and allow changes. Then within a priority, SLA due time (breach prediction) decides order.

**5. How do you calculate an SLA due date with business hours?**
Add only working minutes: skip nights, weekends and holidays, start at opening time if created outside hours, and exclude on-hold time waiting for the customer. A P3 with 4 business hours opened Friday 17:30 is due Monday 12:30 with 09:00–18:00 hours.

**6. Which support KPIs do you track, and how do you avoid gaming?**
Volume by category, FCR, escalation rate, reopen rate, SLA attainment per priority, median and p90 resolution time, backlog age, handling effort, CSAT. Pair speed with quality metrics (FCR with reopen rate, TTR with CSAT), report per priority not averages, audit on-hold reasons and auto-replies, and focus on trends and user-facing SLOs.

**7. What is toil and how do you reduce it?**
Manual, repetitive, automatable, tactical work with no enduring value that grows with the service. Measure it (handling time per ticket category, pages, interrupts), rank by hours per month, then eliminate: self-service, automation with guardrails, fixes in the product. Cap it at about 50% of engineers' time so improvement work happens.

**8. What is shift-left in support?**
Moving resolution to the lowest level that can do it well: L3 code fix to L2 runbook to L1 KB plus access to L0 self-service or automation. Find candidates where L2/L3 resolved tickets that already had a KB article, then fix whatever L1 lacks: knowledge, access or a safe tool. Watch reopen rate and CSAT so quality doesn't drop.

**9. Incident vs problem vs known error?**
An incident is a current disruption to restore. A problem is the underlying cause of one or more incidents to remove. A known error is a problem with a documented cause and workaround that support uses until the permanent fix.

**10. How do you decide what to automate and how safely?**
Rank by hours saved and risk. Automate only actions that are idempotent, reversible and low blast radius, where the alert alone gives a certain diagnosis. Guardrails: opt-in, kill switch, dry-run, rate limits and cooldowns, target allowlists, least-privilege permissions, approval mode for riskier actions, and full audit. Automation that can't be stopped is a new failure mode.

**11. How do you keep runbooks from going stale?**
Store them in Git next to the alerts, one per alert, from a template. Lint them in CI: every alert has a runbook URL that exists, required sections present, no orphans. Review dates, update after every incident where the runbook was wrong, and drills that use them.

**12. How does change management work with GitOps?**
Every change is a PR: that's the record. CI checks are the policy (tests, lint, schema validation, rule tests). Reviews scale with risk (standard vs normal). Argo CD applies exactly what's in Git, so rollback is a revert. Error budget policy gates risk; emergency changes during incidents are allowed and recorded after. DORA research shows heavy CABs slow delivery without lowering failure rates.

**13. How do you size a support team?**
From demand: tickets per month × handling time ÷ productive hours per person (about 110 h at 70% utilisation), plus time for triage, comms and shift coverage, plus on-call rota minimums (5+ people). Re-size quarterly from ticket data, and reduce demand through automation and problem fixes rather than only adding people.

**14. What's in a good escalation hand-off?**
Symptom, affected users, start time, priority and why, what was tried (KB articles, automation results), evidence like trace id, logs query and dashboard link, current hypothesis, and workaround status. The user keeps one owner (L1), never repeats their story.

**15. Tell me about a time you reduced ticket volume.** (prepare your own)
STAR: the category and its volume, how you found it (Pareto, effort), the fix (automation, self-service, product fix via problem management), the result in tickets and hours per month, and how you made it stick.

**16. How would you introduce SRE practices to a traditional support organisation?**
Start where they are: measure (ticket analytics, toil), pick one service and define SLOs with product, link runbooks to alerts, make postmortems blameless, automate the top toil item with guardrails, show the hours saved, then expand. Keep ITSM strengths: clear comms, customer focus, auditability.

**17. What would you put on a support dashboard?**
Open tickets by priority with SLA risk, today's breaches at risk, backlog age, volume trend by category, FCR, escalation and reopen rates, and next to them the service view: SLO attainment and error budget, open incidents, pages this week.

**18. Your P3 SLA attainment dropped from 90% to 70%. How do you investigate?**
Break it down: response or resolution? which categories, channels, teams, times of day? Did volume rise (release, campaign), staffing drop (holidays), routing change? Check on-hold usage and tickets bouncing between tiers. Fix the cause: re-route, add breach prediction, temporary staffing, problem fix for the spike's category.
