# Toil, shift-left and problem management with ticket data

## 1. Toil (Google SRE definition)

Work that is **manual, repetitive, automatable, tactical, without enduring value, and grows
linearly with the service**. Not toil: overhead (meetings, HR), and engineering work that removes
toil. Google caps toil at 50% of an SRE's time; above that, the team becomes an ops team that can
no longer improve anything.

Measure it: handling time per ticket category (`handle_minutes`), pages and interrupts per week,
time on manual deploys or restarts. The ticket report's "Handling effort" and Pareto-by-effort
are a toil inventory.

## 2. Choosing what to eliminate

Rank by **hours per month × confidence it can be automated**, then add user benefit:

| Category (sample data) | Hours/month | Approach | User benefit |
|---|---:|---|---|
| report-export-failed | 10.1 | auto-retry with backoff | export arrives without a ticket |
| password-reset | 7.4 | self-service | seconds instead of hours |
| certificate-expiring | 6.2 | auto-renewal | no outage risk |
| disk-full-batch-host | 5.3 | rotation + remediation rule | no outage risk |
| access-request | 5.1 | SSO groups + approval workflow | faster onboarding |

The checkout-failed category is the biggest by effort (290 h in 6 months) but isn't procedural:
it's a **problem** (product defect), not toil. It goes to problem management, with the error
budget policy as leverage.

## 3. Shift-left

Move resolution to the cheapest level that can do it well:

```
L3 code change ─► L2 runbook ─► L1 KB article + access ─► L0 self-service / automation
   (days)          (hours)        (minutes)                 (seconds, no ticket)
```

Signal in the data: tickets resolved at L2/L3 **with an existing KB article** (779 in the sample).
For each top category ask: what does L1 lack, knowledge (KB), access (role), or confidence
(training, a safe tool)? `support/kb/report-export-failed.md` shows the result: a rerun that used to
go to L2 every time, now an L1 procedure because the action is safe and idempotent.

Risks: pushing work down without training or tools lowers quality (watch reopen rate and CSAT);
L1 burnout if they get all the hard work without the access to do it.

## 4. Problem management from ticket data

Triggers in the operating model: top-5 Pareto two months running, reopen rate > 8%, every SEV1/2.
A problem record has: description, affected services, ticket/incident links, owner, workaround
(known error for L1/L2), root-cause analysis, actions ranked by tickets avoided.

Example from the sample data: `stock-mismatch` (138 tickets, 98 h) links to chaos finding F5
(stock in pod memory resets on restart). One engineering fix removes a whole ticket category.

## 5. Making the business case

Translate hours into money and risk for management:
- 34 h/month of automatable work ≈ 0.3 FTE; at a loaded cost of ₹1.5–2 lakh/month per engineer that is ~₹50k–60k/month,
  plus faster resolution for users and fewer night pages.
- Problem fixes for the top 2 defect categories: ~490 tickets avoided in 6 months.

Interviewers for SRE roles love this story from support people: "I measured toil from ticket
data, automated the top items with guardrails, and moved 30% of L2 work to L1."
