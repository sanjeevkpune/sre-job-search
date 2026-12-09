# Week 7 interview questions with model answers

**1. Walk me through how you handle a page at 3 am.**
Acknowledge within minutes so escalation stops. Check user impact first (SLO and overview dashboards): who's affected, how badly, since when. Set severity with the matrix, err high. Name myself IC, open the incident channel, post a first update. Ask "what changed?" (deploys, config, traffic). Mitigate first: roll back, fail over, scale, disable the feature. Escalate early if stuck after 15 minutes or if it's a SEV1. Keep the timeline as I go. Once users are fine, resolve, final update, name a postmortem owner.

**2. What's the difference between mitigation and resolution?**
Mitigation stops user impact, possibly with a workaround and without knowing the cause (rollback, failover). Resolution means the cause is fixed or the risk is consciously accepted and monitoring confirms stability. Mitigate first, then resolve.

**3. What are the roles in incident command and why separate them?**
Incident commander coordinates and decides; ops lead investigates and changes things; comms lead handles status page and stakeholders; scribe keeps the timeline; experts join on request. Separating them keeps someone watching the big picture: an IC deep in debugging misses that updates are late, people make conflicting changes, or it's time to escalate.

**4. How do you define severity levels?**
By user and business impact, with concrete examples per level, and each level implying a response: who joins, how fast, status page, postmortem requirement. Simple enough to apply in seconds. When unsure, go higher. Severity can change during the incident and the change is recorded.

**5. How do you communicate during a major incident?**
Three audiences: responders in the incident channel (technical), internal stakeholders (impact, actions, next update time, every 30 minutes for SEV1/2 even if nothing changed), customers via the status page (what they experience, no internals, no blame, next update time). A dedicated comms lead in a SEV1 so responders aren't interrupted.

**6. What is a blameless postmortem? Does it mean nobody is accountable?**
A review that looks for how the system, tools and processes allowed the failure, assuming people acted reasonably with what they knew. Accountability remains: for owning action items and improving the system. Blame makes people hide information, which makes the next incident worse.

**7. What makes a good postmortem action item?**
Specific, owned, prioritised, ticketed, with a due date, and typed as prevent, detect, mitigate or process. "Improve monitoring" is bad; "Add burn-rate alert for catalog reserve latency, owner SRE, P2, due in 30 days" is good. And follow-through: P1 items reviewed weekly.

**8. Why is "human error" not a root cause?**
It describes where the failure surfaced, not why it was possible. Ask what made the error easy: an ambiguous runbook, a CLI without confirmation, missing validation, fatigue from too many pages, pressure. Those are fixable; telling people to be careful isn't.

**9. What are MTTA, MTTM and MTTR, and their limitations?**
Time to acknowledge (paging health), to mitigate (what users feel), to resolve (whole lifecycle). Limitations: skewed distributions (use medians), small samples, easy to game, definitions vary (MTTR can mean restore, repair, resolve). Use them for trends and system improvements, never to rank people.

**10. How do you reduce alert noise for on-call?**
Page only on urgent, actionable, user-impacting symptoms (SLO burn rates); everything else to tickets or dashboards. Group and inhibit in Alertmanager, deduplicate and correlate into incidents, require a runbook per alert, and review every page weekly: delete, downgrade, retune or fix the system. Track pages per shift.

**11. Grouping vs deduplication vs inhibition vs silencing?**
Grouping batches related alerts into one notification by labels. Deduplication merges identical alerts (e.g. from two Prometheus replicas). Inhibition suppresses alerts when a more important related one fires (service down suppresses its latency alerts). Silencing mutes alerts for a time window, e.g. maintenance.

**12. How do you make sure the alerting pipeline itself works?**
A dead man's switch: an always-firing Watchdog alert sent to an external service that pages when it stops arriving. Route alerts about the incident tooling around it to a separate channel. Test routing in CI with amtool. Run regular end-to-end drills and test pages.

**13. What makes on-call sustainable?**
Enough people per rotation (5–8+), primary and secondary, fair compensation and recovery time, low page volume (< 2 per shift), good runbooks, clear escalation, easy overrides, weekly alert review, and follow-the-sun if you can. Measure on-call health and treat it as a reliability concern.

**14. Tell me about an incident you handled.** (prepare your own, STAR format)
Situation: system, scale, what users saw. Task: your role (IC? ops?). Action: detection, triage, the key decision (e.g. rollback before root cause), communication, escalation. Result: duration, impact in numbers, and the postmortem actions that changed things. Mention what you'd do differently.

**15. Customers report a problem but all dashboards are green. What do you do?**
Take it seriously: declare if impact is plausible. Reproduce from the user's view (their region, account, device). Green dashboards often mean the SLI doesn't measure what users experience: wrong route, averages hiding a segment, client-side errors, third-party dependency, data correctness. Check recent changes, logs and traces for that user. Afterwards, add the missing SLI or synthetic check.

**16. How do you handle an incident spanning multiple teams?**
One IC, one channel, one timeline. Pull in the other teams' on-call with the incident link and a clear ask. Each team's lead reports to the IC. Avoid parallel uncoordinated changes. Large incidents can have sub-leads per workstream under the IC.

**17. When should an incident be escalated to management or executives?**
Per the policy: SEV1 automatically, any incident with data loss or security implications, likely SLA or regulatory impact, media attention, or when the team needs decisions or resources beyond its authority. Send impact-focused summaries, not technical details.

**18. How did you build tooling to support incident response?**
Describe the bot: Alertmanager webhook creates incidents with severity from labels, assigns the on-call IC, deduplicates by group key and correlates by service, keeps a timeline, escalates unacknowledged incidents, generates status page text and a postmortem draft, and exposes TTA/TTM metrics. Alerts about the bot route around it. In a company I'd configure PagerDuty/incident.io to do the same, but building it showed me the moving parts.

**19. ITIL incident vs problem management?**
Incident management restores service fast; problem management finds and removes underlying causes, often across several incidents, and records known errors with workarounds. SRE postmortems and action items are the problem-management side, with stronger emphasis on blamelessness and engineering fixes.

**20. What would you put on page one of a playbook?**
The first five minutes: acknowledge, assess user impact, set severity (go higher if unsure), name the IC, open the channel and post the first update, mitigate before debugging, and how to escalate. Plus "anyone can declare". Everything else comes after.
