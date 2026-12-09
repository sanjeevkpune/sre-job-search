# On-call that people can sustain

## 1. Design of a rotation

- **Primary and secondary**: secondary covers a missed page and helps in big incidents.
- **Rotation size**: at least 5–8 people per rota (Google SRE suggests ≥ 8 for a single site, or 6 per
  site for two sites). Fewer people = more weeks on call = burnout and attrition.
- **Shift length**: one week is common; follow-the-sun (two or three regions, 8–12 h shifts) removes
  night pages altogether.
- **Handover**: fixed time, written note, open issues (template in `incident/oncall/oncall-handbook.md`).
- **Overrides**: swaps and holidays are normal; make them easy and visible (PR to `oncall.yaml`, or the
  paging tool's override UI).
- **Escalation policy**: primary → secondary (5 min) → manager (15 min). Test it.

## 2. What deserves a page

A page must be **urgent, actionable, and user-impacting** (or about to be). Everything else is a
ticket or a dashboard. Week 3 and 5 rules applied:

- Page on symptoms (SLO burn rate, shop down), not causes (CPU 90%).
- Every page has a runbook link and a dashboard.
- Pages should be rare: target < 2 per 12-hour shift on average.
- Review every page weekly: actionable? urgent? runbook worked? Then fix, downgrade or delete.

## 3. Toil and on-call load

Toil (Google's definition): manual, repetitive, automatable, tactical, no enduring value, scales with
service size. SRE teams cap toil (Google: 50% of time) and spend the rest on engineering that reduces
it. On-call load is a toil signal: track pages per week, out-of-hours pages, time spent on
interrupts, and make reducing them a planned goal.

## 4. Being a good on-call engineer

- Prepare before the shift (access, recent changes, open issues).
- Acknowledge fast, communicate early ("looking at it"), escalate early.
- Follow runbooks; improve them afterwards.
- Write things down as you go (the bot's `note` command).
- Hand over cleanly. Rest after bad nights.

## 5. Compensation and health

Paid on-call or time off in lieu, recovery time after night pages, no "hero culture". Measure
on-call health: pages per shift, % at night, number of escalations, survey the team each quarter.
Burned-out responders make slower, riskier decisions: sustainability is a reliability feature.

## 6. Support vs SRE on-call (your background)

Production support often owns L1/L2 triage with SRE/dev as L3. Common models:

| Model | How | Watch out |
|---|---|---|
| Ops/support first line | support triages all alerts, escalates to dev/SRE | slow for complex issues; needs great runbooks |
| You build it, you run it | dev teams on call for their services | needs tooling, training, SLOs |
| SRE shared on-call | SRE primary for platform, dev for app issues | clear ownership boundaries |

Week 8 designs the support operating model that connects these: tiers, ticket flow, SLAs, and
how support, SRE and dev teams hand work to each other.
