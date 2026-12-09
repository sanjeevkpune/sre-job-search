# Postmortems (incident reviews)

## 1. Purpose

A postmortem turns an incident into learning and improvements. It answers: what happened, what was
the impact, why did the system allow it, how did we detect and respond, and what will we change.
Google SRE: "The cost of failure is education."

When: required for SEV1/SEV2 (playbook), for any incident with data loss, on-call intervention
beyond a threshold, or a monitoring failure (we found out from customers). Optional for near misses:
often the cheapest lessons.

## 2. Blameless

"Blameless" does not mean "no accountability". It means we assume people acted reasonably given
what they knew, and we look for what in the system made the bad outcome likely. Why it matters:
if people are punished for mistakes, they hide them, and you lose the information you need.

Language:

| Instead of | Write |
|---|---|
| "Emre deployed a bad config" | "A config change with an invalid value was deployed at 13:55; validation did not catch it" |
| "Human error" (as root cause) | "The runbook step was ambiguous / the CLI accepted a destructive flag without confirmation" |
| "Should have checked the dashboard" | "The dashboard did not show X; the alert did not fire because Y" |

Counterfactuals ("if only they had…") describe a world that didn't happen. Describe what did happen
and why it made sense at the time.

## 3. Root cause or contributing factors?

Complex systems rarely fail for one reason. "Root cause" thinking stops at the first satisfying
answer. Better: list contributing factors by type:

- **Trigger**: the change or event that started it (deploy, traffic spike, expiry)
- **Latent conditions**: weaknesses that were already there (missing timeout, no bulkhead, single replica)
- **Detection gaps**: why we didn't know sooner
- **Response gaps**: what slowed mitigation (access, missing runbook, unclear ownership)

Techniques: **5 whys** (simple, but tends to a single chain: ask "why" on several branches);
**causal/fishbone diagram** (people, process, technology, environment); **timeline analysis** (where
were the gaps between events?).

## 4. Writing it

Use `incident/templates/postmortem-template.md`. The bot drafts the facts: `inc.py postmortem <id>`
fills severity, commander, timestamps, TTA/TTM/TTR, the full timeline and alerts with runbooks.
Humans write summary, impact (with the PromQL or SQL used to compute it), contributing factors,
went well / badly / lucky, actions.

Impact with numbers: failed requests (`sum(increase(http_requests_total{status=~"5.."}[<duration>]))`),
failed orders (`orders_total{result!="placed"}`), error budget burned (SLO dashboard), revenue
(failed orders × average order value), customers who contacted support.

## 5. Action items

Good action items are **specific, owned, prioritised and tracked**:

| Bad | Good |
|---|---|
| "Improve monitoring" | "Add a latency SLO burn alert for catalog `/reserve` (P2, owner SRE, JIRA-123)" |
| "Be more careful with deploys" | "Add a canary step with automatic rollback on 5xx > 1% (P1, platform)" |
| "Fix the bug" | "Release the timeout fix and add a regression test for timeouts > caller budget" |

Types: **prevent** (it can't happen again), **detect** (we'd see it sooner), **mitigate** (we'd
recover faster), **process** (runbooks, training, on-call). Balance them: you can't prevent
everything, but you can always detect and mitigate faster.

Follow-through is where most organisations fail: P1 actions get a due date (e.g. 30 days) and are
reviewed weekly; postmortems with open P1s are reported to management. Tie this to the error budget
policy (week 5): budget exhausted → reliability actions first.

## 6. The review meeting

45–60 minutes, within 5 working days. Facilitator (not the IC), the responders, owners of the
involved systems, optionally product/support. Walk the timeline, discuss contributing factors,
agree actions and owners. Keep it a learning conversation: a facilitator stops blame ("let's look at
why that seemed like the right thing at the time").

## 7. Sharing and trends

Publish postmortems widely (internal wiki, `incident/postmortems/` here). Read others'. Monthly or
quarterly: look across incidents for themes (same service, same type of change, same detection gap):
that is where the biggest reliability investments are. Public examples worth reading: the Google SRE
book's "Shakespeare" example postmortem, AWS post-event summaries, Cloudflare's blog postmortems,
GitLab's 2017 database incident.
