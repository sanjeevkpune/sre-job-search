# Communication templates

Rules: say what users experience (not what broke inside), give a time for the next update, never
guess a fix time you can't keep, never blame a vendor or a person, use the customer's time zone.

## 1. Internal update (Slack `#inc-<id>` + `#incidents`)

```
[INC-<id>][SEV<n>][Investigating|Identified|Mitigating|Monitoring|Resolved] <title>
Impact: <who, what, how much, since when (IST)>
Current: <what we know, what we are doing, expected effect>
Next update: <time IST> or sooner.   IC: <name>  Ops: <name>  Comms: <name>
```

## 2. Status page

| State | Text |
|---|---|
| Investigating | We are investigating reports of <symptom>. Some customers may <effect>. Next update within 30 minutes. |
| Identified | We have identified the cause of <symptom> and are applying a fix. Next update within 30 minutes. |
| Monitoring | A fix has been applied and <feature> is recovering. We are monitoring closely. |
| Resolved | This incident has been resolved. <Feature> has been working normally since <time>. We apologise for the inconvenience. |

## 3. Executive summary (SEV1, within 1 hour, then on resolution)

```
Subject: [SEV1] Checkout failures, <date>, <status>

What happened: Between 14:02 and 14:34 IST about 30% of checkouts failed.
Customer impact: ~1,200 failed checkout attempts; browsing was unaffected.
Business impact: estimated <revenue>; no data loss; no SLA credits due.
Current status: mitigated by rolling back the 13:55 catalog release. Monitoring.
Next steps: postmortem review on <date>; owner <name>.
```

## 4. Support team macro (for customers who contact support)

```
Thanks for reporting this. Between <start> and <end> some customers could not complete checkout.
This has been fixed. Your card was not charged for failed attempts. If you still see a problem,
reply with your order number and we will look at it right away.
```

## 5. Customer email after a major incident (SEV1, reviewed by comms/legal)

```
Subject: About the checkout problem on <date>

On <date>, between <start> and <end> (<time zone>), many customers could not complete their
purchase. This was caused by a faulty software update on our side, which we have reversed.
No personal or payment data was affected.

We are sorry. To prevent this from happening again we are <one or two concrete actions>.
```

## 6. Handover message (IC to IC)

```
Handing over INC-<id> to <name> at <time>.
State: <mitigated/investigating>, SEV<n>. Impact now: <...>
Tried: <...>  Hypothesis: <...>
Open actions: <action - owner - ETA>
Next update due: <time>. Stakeholders waiting: <...>
```
