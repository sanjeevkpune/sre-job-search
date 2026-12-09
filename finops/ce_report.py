#!/usr/bin/env python3
"""AWS bill by tag or by service, from Cost Explorer (week 9).

Answers the three questions a FinOps review starts with:
  1. Where does the money go?            cost per group, this month and last
  2. What changed?                       month-over-month delta, biggest movers first
  3. How much can we not attribute?      share of cost with no value for the tag

    python3 finops/ce_report.py --group-by tag:Component --months 3
    python3 finops/ce_report.py --group-by service
    python3 finops/ce_report.py --sample finops/samples/ce-by-component.json --group-by tag:Component

Live mode needs boto3 and `ce:GetCostAndUsage`. Each Cost Explorer API request costs
$0.01, so this makes exactly one request per run. Cost Explorer data lags by up to 24 hours.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta

UNTAGGED = "(untagged)"


def month_start(d: date, back: int = 0) -> date:
    y, m = d.year, d.month - back
    while m <= 0:
        y, m = y - 1, m + 12
    return date(y, m, 1)


def build_request(group_by: str, months: int, today: date, metric: str = "UnblendedCost") -> dict:
    """The exact GetCostAndUsage arguments. End is exclusive, so today's partial month is included."""
    if group_by.startswith("tag:"):
        group = {"Type": "TAG", "Key": group_by[4:]}
    elif group_by == "service":
        group = {"Type": "DIMENSION", "Key": "SERVICE"}
    else:
        group = {"Type": "DIMENSION", "Key": group_by.upper()}
    return {
        "TimePeriod": {"Start": month_start(today, months - 1).isoformat(), "End": (today + timedelta(days=1)).isoformat()},
        "Granularity": "MONTHLY",
        "Metrics": [metric],
        "GroupBy": [group],
        # Credits and refunds hide real usage, so leave them out of engineering reports.
        "Filter": {"Not": {"Dimensions": {"Key": "RECORD_TYPE", "Values": ["Credit", "Refund"]}}},
    }


def fetch(request: dict) -> dict:
    import boto3  # only needed live

    ce = boto3.client("ce", region_name="us-east-1")  # Cost Explorer is served from us-east-1
    pages, token = [], None
    while True:
        resp = ce.get_cost_and_usage(**request, **({"NextPageToken": token} if token else {}))
        pages.extend(resp["ResultsByTime"])
        token = resp.get("NextPageToken")
        if not token:
            return {"ResultsByTime": pages}


def label(key: str) -> str:
    # Tag groups come back as "Component$network"; an empty value means "not tagged".
    if "$" in key:
        value = key.split("$", 1)[1]
        return value or UNTAGGED
    return key


def table(response: dict, metric: str = "UnblendedCost") -> tuple[list[str], dict[str, list[float]]]:
    periods = [r["TimePeriod"]["Start"][:7] for r in response["ResultsByTime"]]
    costs: dict[str, list[float]] = {}
    for i, r in enumerate(response["ResultsByTime"]):
        for g in r.get("Groups", []):
            name = label(g["Keys"][0])
            costs.setdefault(name, [0.0] * len(periods))[i] += float(g["Metrics"][metric]["Amount"])
    return periods, costs


def render(periods: list[str], costs: dict[str, list[float]], group_by: str) -> str:
    totals = [sum(v[i] for v in costs.values()) for i in range(len(periods))]
    last, prev = len(periods) - 1, len(periods) - 2
    rows = sorted(costs.items(), key=lambda kv: -kv[1][last])
    out = [
        f"# AWS cost by {group_by}",
        "",
        "| " + " | ".join([group_by] + periods) + " | Change vs previous | Share (latest) |",
        "|---|" + "---:|" * (len(periods) + 2),
    ]
    for name, vals in rows:
        delta = vals[last] - vals[prev] if prev >= 0 else 0.0
        share = vals[last] / totals[last] if totals[last] else 0.0
        out.append(
            f"| {name} | " + " | ".join(f"${v:,.2f}" for v in vals) + f" | {delta:+,.2f} | {share:.0%} |"
        )
    out.append("| **Total** | " + " | ".join(f"**${t:,.2f}**" for t in totals) + " | | |")
    out.append("")
    if group_by.startswith("tag:"):
        untagged = costs.get(UNTAGGED, [0.0] * len(periods))[last]
        share = untagged / totals[last] if totals[last] else 0.0
        verdict = "good" if share < 0.05 else "fix the tagging gaps first" if share > 0.2 else "close the gap"
        out += [
            f"Untagged share in {periods[last]}: **{share:.0%}** (${untagged:,.2f}). Target: under 5%. Verdict: {verdict}.",
            "Some costs can never carry a tag (support plan, tax, some data transfer). Allocate those by rule, not by tag.",
            "",
        ]
    if prev >= 0:
        movers = sorted(rows, key=lambda kv: -abs(kv[1][last] - kv[1][prev]))[:3]
        out += ["## Biggest movers", ""]
        out += [f"- {n}: ${v[prev]:,.2f} -> ${v[last]:,.2f} ({v[last] - v[prev]:+,.2f})" for n, v in movers]
        out.append("")
    if len(periods) > 1:
        out.append(f"Note: {periods[last]} may be a partial month. Compare run rates, not totals, mid-month.")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--group-by", default="tag:Component", help="tag:<Key>, service, or a CE dimension (default tag:Component)")
    ap.add_argument("--months", type=int, default=3)
    ap.add_argument("--metric", default="UnblendedCost", help="UnblendedCost, AmortizedCost (with Savings Plans/RIs), NetUnblendedCost")
    ap.add_argument("--sample", help="saved GetCostAndUsage response (offline)")
    ap.add_argument("--print-request", action="store_true", help="show the API request and exit")
    args = ap.parse_args(argv)

    request = build_request(args.group_by, args.months, date.today(), args.metric)
    if args.print_request:
        print(json.dumps(request, indent=2))
        return 0
    if args.sample:
        with open(args.sample) as f:
            response = json.load(f)
    else:
        response = fetch(request)
    periods, costs = table(response, args.metric)
    print(render(periods, costs, args.group_by))
    return 0


if __name__ == "__main__":
    sys.exit(main())
