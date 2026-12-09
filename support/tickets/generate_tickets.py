#!/usr/bin/env python3
"""Synthetic support ticket history for the sre-shop (6 months, deterministic).

Not real data: a realistic shape to practise support analytics on. Patterns built in on purpose:
  * a few repetitive categories make up most of the volume (Pareto)
  * some of them are resolved by a fixed procedure: automation candidates
  * L2/L3 resolve tickets that have a KB article: shift-left candidates
  * P3/P4 follow business hours; some tickets wait on the customer (on hold)
  * a bad release week in September (spike in "checkout failed")

    python3 support/tickets/generate_tickets.py [--n 2400] [--seed 42] [--out support/data/tickets.csv]
"""
from __future__ import annotations

import argparse
import csv
import random
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sla import IST, SLA, add_business_minutes  # noqa: E402

START = datetime(2026, 6, 1, tzinfo=IST)
DAYS = 183

# category: weight, service, priorities (weights P1..P4), tier weights (L1, L2, L3),
#           handling minutes (median), resolution codes, has KB article, summary
CATEGORIES = {
    "password-reset":        (18, "frontend", (0, 0, 2, 8), (9, 1, 0), 6,  ["standard procedure"], True,
                              "Customer cannot log in, asks for password reset"),
    "order-status-query":    (16, "orders", (0, 0, 3, 7), (8, 2, 0), 8,  ["information provided"], True,
                              "Where is my order / order status unclear"),
    "refund-request":        (11, "orders", (0, 1, 6, 3), (3, 6, 1), 25, ["standard procedure", "config fix"], True,
                              "Refund not received after cancellation"),
    "checkout-failed":       (9, "orders", (1, 4, 4, 1), (2, 4, 4), 45, ["code fix", "no fault found", "workaround"], False,
                              "Payment taken / order failed at checkout"),
    "report-export-failed":  (8, "orders", (0, 0, 5, 5), (1, 8, 1), 20, ["standard procedure"], True,
                              "Monthly sales export job failed, rerun requested"),
    "product-page-slow":     (6, "catalog", (0, 2, 6, 2), (1, 4, 5), 50, ["code fix", "config fix", "no fault found"], False,
                              "Product pages slow to load"),
    "stock-mismatch":        (6, "catalog", (0, 2, 6, 2), (1, 5, 4), 40, ["data fix", "code fix"], False,
                              "Stock shown does not match warehouse"),
    "disk-full-batch-host":  (5, "platform", (0, 3, 6, 1), (0, 9, 1), 15, ["standard procedure"], True,
                              "Batch host disk above 90%, old logs to clean"),
    "certificate-expiring":  (3, "platform", (0, 3, 5, 2), (0, 8, 2), 30, ["standard procedure"], True,
                              "TLS certificate expires in < 14 days"),
    "api-rate-limited":      (4, "frontend", (0, 2, 6, 2), (2, 5, 3), 30, ["config fix", "user error"], True,
                              "Partner API calls rejected with 429"),
    "access-request":        (8, "platform", (0, 0, 3, 7), (6, 4, 0), 10, ["standard procedure"], True,
                              "New team member needs Grafana / AWS read access"),
    "how-to-question":       (6, "frontend", (0, 0, 2, 8), (9, 1, 0), 7,  ["information provided", "user error"], True,
                              "How do I change my delivery address"),
}
CHANNELS = {"portal": 40, "email": 25, "chat": 15, "phone": 8}   # "alert" = monitoring-created
GROUPS = {"L1": "service-desk", "L2": "app-support", "L3": "shop-engineering"}


def pick(rng: random.Random, options, weights):
    return rng.choices(list(options), weights=weights, k=1)[0]


def business_time(rng: random.Random) -> datetime:
    """Most tickets arrive in working hours, some in the evening, few at night/weekends."""
    while True:
        day = START + timedelta(days=rng.randrange(DAYS))
        weekday = day.weekday() < 5
        hour = rng.choices(range(24), weights=[1, 1, 1, 1, 1, 2, 3, 5, 8, 12, 14, 14, 12, 13, 14, 13, 12, 10, 7, 5, 4, 3, 2, 1])[0]
        if weekday or rng.random() < 0.25:
            return day.replace(hour=hour, minute=rng.randrange(60))


def generate(n: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    cats = list(CATEGORIES)
    weights = [CATEGORIES[c][0] for c in cats]
    rows = []
    for i in range(n):
        cat = pick(rng, cats, weights)
        _, service, pw, tw, handle, codes, kb, summary = CATEGORIES[cat]
        opened = business_time(rng)
        # bad release week: checkout failures spike 14-20 September
        if rng.random() < 0.06:
            cat, service, pw, tw, handle, codes, kb, summary = ("checkout-failed", *CATEGORIES["checkout-failed"][1:])
            opened = datetime(2026, 9, 14, 9, tzinfo=IST) + timedelta(minutes=rng.randrange(6 * 24 * 60))
        priority = pick(rng, ("P1", "P2", "P3", "P4"), pw)
        tier = pick(rng, ("L1", "L2", "L3"), tw)
        if cat in ("disk-full-batch-host", "certificate-expiring") or (cat == "checkout-failed" and rng.random() < 0.3):
            channel = "alert"
        else:
            channel = pick(rng, CHANNELS, CHANNELS.values())
        cal, resp_target, res_target = SLA[priority]
        # first response: usually within target, sometimes late (busy days, nights)
        resp_used = resp_target * rng.choice([0.1, 0.3, 0.5, 0.8, 0.9, 1.3, 2.0])
        first_response = add_business_minutes(opened, resp_used, cal)
        # resolution effort grows with tier; L3 often needs a release
        tier_factor = {"L1": 0.3, "L2": 0.8, "L3": 1.6}[tier]
        res_used = res_target * tier_factor * rng.lognormvariate(-0.3, 0.6)
        on_hold = 0
        hold_start = hold_end = ""
        if rng.random() < 0.18:  # waiting for the customer
            on_hold = rng.choice([60, 120, 240, 480, 960])
            hs = add_business_minutes(first_response, 10, cal)
            hold_start, hold_end = hs, add_business_minutes(hs, on_hold, cal)
            res_used += on_hold
        resolved = add_business_minutes(opened, max(res_used, resp_used + 5), cal)
        still_open = resolved > START + timedelta(days=DAYS)
        rows.append({
            "id": f"SUP-{10000 + i}",
            "opened_at": opened.isoformat(timespec="minutes"),
            "first_response_at": first_response.isoformat(timespec="minutes"),
            "resolved_at": "" if still_open else resolved.isoformat(timespec="minutes"),
            "on_hold_start": hold_start.isoformat(timespec="minutes") if hold_start else "",
            "on_hold_end": hold_end.isoformat(timespec="minutes") if hold_end else "",
            "priority": priority,
            "category": cat,
            "service": service,
            "channel": channel,
            "resolved_tier": tier,
            "assignee_group": GROUPS[tier],
            "escalated": "yes" if tier != "L1" and rng.random() < 0.85 else "no",
            "reopened": "yes" if rng.random() < (0.12 if tier == "L1" and not kb else 0.04) else "no",
            "kb_article": "yes" if kb else "no",
            "resolution_code": rng.choice(codes),
            "handle_minutes": max(2, round(handle * rng.lognormvariate(0, 0.4))),
            "summary": summary,
        })
    rows.sort(key=lambda r: r["opened_at"])
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--n", type=int, default=2400)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[1] / "data" / "tickets.csv")
    a = ap.parse_args()
    rows = generate(a.n, a.seed)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} tickets to {a.out}")


if __name__ == "__main__":
    main()
